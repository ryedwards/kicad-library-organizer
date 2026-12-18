"""EasyEDA / LCSC CAD data endpoints - cached, rate-limited, with backoff."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import httpx

from .. import config

COMPONENT_URL = "https://easyeda.com/api/products/{code}/components"
STEP_URL = "https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{uuid}"
OBJ_URL = "https://modules.easyeda.com/3dmodel/{uuid}"
UA = {"User-Agent": "kpl-library-manager/0.1"}
TTL = 30 * 86400

_lock = threading.Lock()
_last = [0.0]
MIN_INTERVAL = 1.5


class LcscError(RuntimeError):
    pass


def _cache() -> Path:
    d = config.CACHE_DIR / "lcsc"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get(url: str, params=None) -> httpx.Response:
    for attempt in range(4):
        with _lock:
            wait = _last[0] + MIN_INTERVAL - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        r = httpx.get(url, params=params, headers=UA, timeout=45, follow_redirects=True)
        if r.status_code == 200:
            return r
        if r.status_code in (403, 429, 502, 503):
            time.sleep(5 * (attempt + 1))
            continue
        break
    raise LcscError(f"{url} -> HTTP {r.status_code}")


def normalize_code(code: str) -> str:
    m = re.search(r"C\d{3,}", code.strip().upper())
    if not m:
        raise LcscError(f"'{code}' is not an LCSC part number (e.g. C25744)")
    return m.group(0)


def component(code: str, refresh: bool = False) -> dict:
    code = normalize_code(code)
    f = _cache() / f"{code}.json"
    if f.exists() and not refresh and time.time() - f.stat().st_mtime < TTL:
        return json.loads(f.read_text(encoding="utf-8"))["result"]
    r = _get(COMPONENT_URL.format(code=code), params={"version": "6.4.19.5"})
    try:
        d = r.json()
    except ValueError as e:
        raise LcscError("EasyEDA returned non-JSON (rate limited?)") from e
    if not d.get("success") or not d.get("result"):
        raise LcscError(f"No EasyEDA CAD data for {code}: {d.get('message', 'not found')}")
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d["result"]


def step_model(uuid: str) -> bytes:
    f = _cache() / "3d" / f"{uuid}.step"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and f.stat().st_size > 100:
        return f.read_bytes()
    r = _get(STEP_URL.format(uuid=uuid))
    data = r.content
    if not data.lstrip().startswith(b"ISO-10303"):
        raise LcscError("3D model is not a STEP file")
    f.write_bytes(data)
    return data
