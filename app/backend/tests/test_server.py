"""The web API (FastAPI): JSON in and out, errors as {"detail": ...}, and the guard on app-control calls."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kilo import config, server


@pytest.fixture
def client():
    return TestClient(server.app)


def test_ping(client):
    r = client.get("/api/ping")
    assert r.status_code == 200
    assert r.json() == {"app": "kilo", "lib_dir": str(config.LIB_DIR)}


def test_lists_are_json(client):
    for url in ("/api/parts", "/api/footprints", "/api/generic", "/api/settings/category-symbols"):
        r = client.get(url)
        assert r.status_code == 200, url
        assert isinstance(r.json(), list), url


def test_unknown_part_is_404_with_detail(client):
    r = client.get("/api/parts/NOPE-99999")
    assert r.status_code == 404
    assert r.json() == {"detail": "NOPE-99999"}


def test_missing_query_parameter_is_422(client):
    r = client.get("/api/render/footprint.svg")
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["query", "ref"]


def test_bad_int_parameter_is_422(client):
    r = client.get("/api/stock/footprints?q=0402&limit=lots")
    assert r.status_code == 422


def test_wrong_method_is_json(client):
    r = client.delete("/api/ping")
    assert r.status_code == 405
    assert r.json() == {"detail": "Method Not Allowed"}


@pytest.mark.parametrize("url", ["/api/app/quit", "/api/library/switch", "/api/library/clone",
                                 "/api/library/browse", "/api/app/shortcuts"])
def test_app_control_needs_kilo_header(client, url):
    # without the custom header a browser would send this cross-site without a preflight
    r = client.post(url, json={"path": "x", "url": "x"})
    assert r.status_code == 403
    assert r.json() == {"detail": "missing X-KiLO header"}


def test_switch_rejects_non_library(client, tmp_path):
    r = client.post("/api/library/switch", json={"path": str(tmp_path)}, headers={"X-KiLO": "1"})
    assert r.status_code == 400
    assert "symbols/" in r.json()["detail"]


def test_library_check(client, tmp_path):
    (tmp_path / "symbols").mkdir()
    (tmp_path / "symbols" / "KPL_Resistors.kicad_sym").write_text(
        '(kicad_symbol_lib\n\t(version 20241209)\n\t(symbol "RES-00001"\n\t)\n\t(symbol "GND"\n\t)\n)\n', encoding="utf-8")
    r = client.post("/api/library/check", json={"path": str(tmp_path)})
    assert r.json()["valid"] is True
    assert r.json()["parts"] == 1  # power/generic symbols aren't parts


def test_clone_rejects_option_like_url(client):
    r = client.post("/api/library/clone", json={"url": "--upload-pack=evil"}, headers={"X-KiLO": "1"})
    assert r.status_code == 400


def test_spa_fallback(client):
    r = client.get("/parts/RES-00001")
    if (config.FRONTEND_DIST / "index.html").exists():
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    else:
        assert r.status_code == 404
