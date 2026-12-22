"""Supplier aggregation."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .. import config
from .base import ProviderError, SupplierPart
from .digikey import DigiKeyProvider
from .lcsc import LcscProvider
from .mouser import MouserProvider

_PROVIDERS = None


def providers():
    global _PROVIDERS
    if _PROVIDERS is None:
        _PROVIDERS = {p.name: p for p in (LcscProvider(), DigiKeyProvider(), MouserProvider())}
    return _PROVIDERS


def status() -> dict:
    return {n: p.available() for n, p in providers().items()}


KEYS = {"digikey": ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"), "mouser": ("MOUSER_API_KEY",)}


def check() -> dict:
    """Actually call every supplier: {name: {configured, ok, detail, source}}.
    Re-reads the credentials first, so a key saved or changed works without a restart."""
    global _PROVIDERS
    _PROVIDERS = None
    def one(item):
        n, p = item
        names = KEYS.get(n, ())
        srcs = sorted({config.secret_with_source(k)[1] for k in names} - {""})
        res = {"configured": p.available() if names else True, "ok": False, "detail": "",
               "source": ", ".join(srcs), "keys": list(names),
               "saved": any(config.secret_with_source(k)[1].startswith("saved in KiLO") for k in names),
               "movable": any(config.secret_with_source(k)[1] == config.USER_ENV for k in names)}
        if not res["configured"]:
            res["detail"] = "Not set up: paste your key below."
            return n, res
        try:
            res["detail"], res["ok"] = p.check(), True
        except Exception as e:  # noqa: BLE001
            res["detail"] = str(e)
        return n, res

    with ThreadPoolExecutor(3) as ex:
        return dict(ex.map(one, providers().items()))


def search_all(q: str, limit: int = 8) -> dict:
    out: dict = {"results": {}, "errors": {}}

    def run(item):
        n, p = item
        if not p.available():
            return n, None, "not configured"
        try:
            return n, [r.to_dict() for r in p.search(q, limit)], None
        except ProviderError as e:
            return n, None, str(e)
        except Exception as e:  # noqa: BLE001
            return n, None, f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(3) as ex:
        for n, res, err in ex.map(run, providers().items()):
            if res is not None:
                out["results"][n] = res
            if err:
                out["errors"][n] = err
    return out


def lookup_part(fields: dict) -> dict:
    """Fetch live data for a part from every supplier it has a PN for (or by MPN)."""
    jobs = []
    p = providers()
    if fields.get("LCSC"):
        jobs.append(("lcsc", fields["LCSC"]))
    if p["digikey"].available() and (fields.get("DigiKey_PN") or fields.get("MPN")):
        jobs.append(("digikey", fields.get("DigiKey_PN") or fields["MPN"]))
    if p["mouser"].available() and (fields.get("Mouser_PN") or fields.get("MPN")):
        jobs.append(("mouser", fields.get("Mouser_PN") or fields["MPN"]))
    out: dict = {"results": {}, "errors": {}}

    def run(job):
        n, pn = job
        try:
            r = p[n].get(pn)
            return n, r.to_dict() if r else None, None if r else f"{pn} not found"
        except Exception as e:  # noqa: BLE001
            return n, None, str(e)

    with ThreadPoolExecutor(3) as ex:
        for n, res, err in ex.map(run, jobs):
            if res:
                out["results"][n] = res
            if err:
                out["errors"][n] = err
    return out
