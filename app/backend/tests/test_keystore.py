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
def mem(monkeypatch):
    old = keyring.get_keyring()
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    for k in keystore.ALLOWED:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(config, "REPO_ROOT", config.REPO_ROOT / "__no_such_dir__")  # no .env
    yield kr
    keyring.set_keyring(old)


def test_saved_key_is_found_and_labelled(mem):
    keystore.put("MOUSER_API_KEY", "abc123")
    v, src = config.secret_with_source("MOUSER_API_KEY")
    assert v == "abc123" and src.startswith("saved in KiLO")


def test_environment_wins_over_saved(mem, monkeypatch):
    keystore.put("MOUSER_API_KEY", "saved")
    monkeypatch.setenv("MOUSER_API_KEY", "fromenv")
    assert config.secret_with_source("MOUSER_API_KEY") == ("fromenv", "process environment")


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
