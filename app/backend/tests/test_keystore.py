"""Supplier API keys saved from the app (OS credential store). Uses an in-memory store, never the real one."""
from __future__ import annotations

import keyring
import pytest
from fastapi.testclient import TestClient
from keyring.backend import KeyringBackend

from kilo import config, keystore, server


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.d = {}

    def get_password(self, service, username):
        return self.d.get((service, username))

    def set_password(self, service, username, password):
        self.d[(service, username)] = password

    def delete_password(self, service, username):
        self.d.pop((service, username), None)


@pytest.fixture
def userenv(monkeypatch):
    """Stand-in for the Windows user environment (the real registry is never touched)."""
    d: dict[str, str] = {}
    monkeypatch.setattr(config, "user_env_get", lambda n: d.get(n, ""))

    def delete(n):
        d.pop(n)
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(config, "user_env_delete", delete)
    return d


@pytest.fixture
def mem(monkeypatch, userenv):
    old = keyring.get_keyring()
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    for k in keystore.ALLOWED:
        monkeypatch.delenv(k, raising=False)
    yield kr
    keyring.set_keyring(old)


def test_saved_key_is_found_and_labelled(mem):
    keystore.put("MOUSER_API_KEY", "abc123")
    v, src = config.secret_with_source("MOUSER_API_KEY")
    assert v == "abc123" and src.startswith("saved in KiLO")


def test_environment_wins_over_saved(mem, monkeypatch):
    keystore.put("MOUSER_API_KEY", "saved")
    monkeypatch.setenv("MOUSER_API_KEY", "fromenv")
    assert config.secret_with_source("MOUSER_API_KEY") == ("fromenv", "environment variable")


def test_remove(mem):
    keystore.put("MOUSER_API_KEY", "x")
    keystore.put("MOUSER_API_KEY", None)
    assert keystore.get("MOUSER_API_KEY") == ""


def test_only_supplier_keys(mem):
    with pytest.raises(keystore.KeystoreError):
        keystore.put("PATH", "x")


def test_api_needs_header_and_never_returns_values(mem, monkeypatch):
    monkeypatch.setattr(server.suppliers, "check", lambda: {"mouser": {"ok": False}})
    c = TestClient(server.app)
    assert c.put("/api/suppliers/keys", json={"MOUSER_API_KEY": "secret-value"}).status_code == 403
    r = c.put("/api/suppliers/keys", json={"MOUSER_API_KEY": "secret-value"}, headers={"X-KiLO": "1"})
    assert r.status_code == 200 and "secret-value" not in r.text
    assert keystore.get("MOUSER_API_KEY") == "secret-value"
    assert c.put("/api/suppliers/keys", json={"OTHER": "x"}, headers={"X-KiLO": "1"}).status_code == 400


def test_env_file_is_not_read(mem, tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("MOUSER_API_KEY=fromfile\n", encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    assert config.secret_with_source("MOUSER_API_KEY") == ("", "")


def test_windows_user_variable_is_labelled(mem, userenv, monkeypatch):
    userenv["MOUSER_API_KEY"] = "uservar"
    monkeypatch.setenv("MOUSER_API_KEY", "uservar")  # inherited by the process
    assert config.secret_with_source("MOUSER_API_KEY") == ("uservar", config.USER_ENV)


def test_move_to_kilo(mem, userenv, monkeypatch):
    for k, v in (("DIGIKEY_CLIENT_ID", "id1"), ("DIGIKEY_CLIENT_SECRET", "sec1")):
        userenv[k] = v
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(server.suppliers, "check", lambda: {})
    c = TestClient(server.app)
    assert c.post("/api/suppliers/keys/move", json={"supplier": "digikey"}).status_code == 403
    r = c.post("/api/suppliers/keys/move", json={"supplier": "digikey"}, headers={"X-KiLO": "1"})
    assert r.status_code == 200 and r.json()["moved"] == ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"]
    assert "id1" not in r.text and "sec1" not in r.text
    assert userenv == {}
    assert config.secret_with_source("DIGIKEY_CLIENT_SECRET")[0] == "sec1"
    assert config.secret_with_source("DIGIKEY_CLIENT_SECRET")[1].startswith("saved in KiLO")


def test_move_keeps_variable_if_saving_fails(mem, userenv, monkeypatch):
    userenv["MOUSER_API_KEY"] = "v"
    monkeypatch.setenv("MOUSER_API_KEY", "v")
    monkeypatch.setattr(keystore, "get", lambda n: "")  # store "loses" it
    r = TestClient(server.app).post("/api/suppliers/keys/move", json={"supplier": "mouser"}, headers={"X-KiLO": "1"})
    assert r.status_code == 500 and userenv == {"MOUSER_API_KEY": "v"}
