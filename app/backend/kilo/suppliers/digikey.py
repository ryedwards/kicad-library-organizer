"""DigiKey Product Information API v4 (OAuth2 client credentials)."""
from __future__ import annotations

import os
import threading
import time
from urllib.parse import quote

import httpx

from .. import config, store
from .base import PriceBreak, Provider, ProviderError, SupplierPart

API = "https://api.digikey.com"
TTL = 12 * 3600
_tok = {"token": None, "exp": 0.0}
_lock = threading.Lock()


class DigiKeyProvider(Provider):
    name = "digikey"

    def __init__(self):
        self.cid = config.secret("DIGIKEY_CLIENT_ID")
        self.secret = config.secret("DIGIKEY_CLIENT_SECRET")

    def available(self) -> bool:
        return bool(self.cid and self.secret)

    def _token(self) -> str:
        with _lock:
            if _tok["token"] and time.time() < _tok["exp"] - 60:
                return _tok["token"]
            r = httpx.post(f"{API}/v1/oauth2/token", data={
                "client_id": self.cid, "client_secret": self.secret, "grant_type": "client_credentials"}, timeout=30)
            if r.status_code != 200:
                raise ProviderError(f"DigiKey auth failed: HTTP {r.status_code} {r.text[:200]}")
            d = r.json()
            _tok["token"] = d["access_token"]
            _tok["exp"] = time.time() + int(d.get("expires_in", 600))
            return _tok["token"]

    def check(self) -> str:
        """Live test (fresh token, no cache). Returns a short success note or raises ProviderError."""
        with _lock:
            _tok["token"], _tok["exp"] = None, 0.0
        self._token()
        d = self._req("POST", "/products/v4/search/keyword", json={"Keywords": "1N4148", "Limit": 1})
        if d is None:
            raise ProviderError("DigiKey answered, but the product search endpoint was not found")
        return "Product Information API v4 working"

    def _headers(self):
        return {"Authorization": f"Bearer {self._token()}", "X-DIGIKEY-Client-Id": self.cid,
                "X-DIGIKEY-Locale-Site": "US", "X-DIGIKEY-Locale-Language": "en",
                "X-DIGIKEY-Locale-Currency": "USD", "Accept": "application/json"}

    def _req(self, method, path, **kw):
        if not self.available():
            raise ProviderError("DigiKey credentials not configured (DIGIKEY_CLIENT_ID/SECRET)")
        r = httpx.request(method, f"{API}{path}", headers=self._headers(), timeout=30, **kw)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ProviderError(f"DigiKey HTTP {r.status_code}: {r.text[:200]}")
        return r.json()

    @staticmethod
    def _parse(p: dict) -> SupplierPart:
        var = (p.get("ProductVariations") or [{}])
        # prefer cut tape / tape&reel variation with pricing starting at qty 1
        v = sorted(var, key=lambda x: min([b.get("BreakQuantity", 1e9) for b in x.get("StandardPricing") or []] or [1e9]))[0] if var else {}
        params = {x.get("ParameterText", ""): x.get("ValueText", "") for x in p.get("Parameters") or []
                  if x.get("ValueText") not in (None, "", "-")}
        pkg = params.get("Supplier Device Package") or params.get("Package / Case", "")
        return SupplierPart(
            provider="digikey", pn=v.get("DigiKeyProductNumber", ""),
            mpn=p.get("ManufacturerProductNumber", ""), manufacturer=(p.get("Manufacturer") or {}).get("Name", ""),
            description=(p.get("Description") or {}).get("DetailedDescription") or (p.get("Description") or {}).get("ProductDescription", ""),
            datasheet=p.get("DatasheetUrl") or "", image=p.get("PhotoUrl") or "", url=p.get("ProductUrl") or "",
            stock=p.get("QuantityAvailable"),
            price_breaks=[PriceBreak(int(b["BreakQuantity"]), float(b["UnitPrice"])) for b in v.get("StandardPricing") or []],
            lifecycle=(p.get("ProductStatus") or {}).get("Status", ""), package=pkg,
            category=(p.get("Category") or {}).get("Name", ""), params=params,
            rohs=(p.get("Classifications") or {}).get("RohsStatus", ""), moq=v.get("MinimumOrderQuantity"),
            extra={"variations": [x.get("DigiKeyProductNumber") for x in var]},
        )

    def get(self, pn: str) -> SupplierPart | None:
        key = f"get:{pn}"
        d = store.get("digikey", key, TTL)
        if d is None:
            d = self._req("GET", f"/products/v4/search/{quote(pn, safe='')}/productdetails")
            if d is None:
                return None
            store.put("digikey", key, d)
        prod = d.get("Product") if isinstance(d, dict) else None
        return self._parse(prod) if prod else None

    def search(self, q: str, limit: int = 10) -> list[SupplierPart]:
        key = f"search:{q.lower()}:{limit}"
        d = store.get("digikey", key, TTL)
        if d is None:
            d = self._req("POST", "/products/v4/search/keyword", json={"Keywords": q, "Limit": limit, "Offset": 0}) or {}
            store.put("digikey", key, d)
        prods = list(d.get("ExactMatches") or []) + list(d.get("Products") or [])
        seen, out = set(), []
        for p in prods:
            sp = self._parse(p)
            if (sp.mpn, sp.manufacturer) in seen:
                continue
            seen.add((sp.mpn, sp.manufacturer))
            out.append(sp)
        return out[:limit]
