"""Mouser Search API v1."""
from __future__ import annotations

import os
import re

import httpx

from .. import config, store
from .base import PriceBreak, Provider, ProviderError, SupplierPart, money

API = "https://api.mouser.com/api/v1"
TTL = 12 * 3600


class MouserProvider(Provider):
    name = "mouser"

    def __init__(self):
        self.key = config.secret("MOUSER_API_KEY")

    def available(self) -> bool:
        return bool(self.key)

    def _post(self, path, body):
        if not self.available():
            raise ProviderError("Mouser API key not configured (MOUSER_API_KEY)")
        r = httpx.post(f"{API}{path}", params={"apiKey": self.key}, json=body, timeout=30,
                       headers={"Accept": "application/json"})
        if r.status_code != 200:
            raise ProviderError(f"Mouser HTTP {r.status_code}: {r.text[:200]}")
        d = r.json()
        errs = d.get("Errors") or []
        if errs:
            msg = "; ".join(e.get("Message", "") for e in errs)
            if re.search(r"invalid unique identifier|api key", msg, re.I):
                raise ProviderError("Mouser rejected the API key. Mouser gives out separate keys for the Search API "
                                    "and the Order/Cart API; MOUSER_API_KEY must be the Search API key "
                                    "(mouser.com > My Mouser > APIs). It may also be mistyped or expired.")
            raise ProviderError("Mouser: " + msg)
        return d

    def check(self) -> str:
        """Live test (no cache). Returns a short success note or raises ProviderError."""
        d = self._post("/search/keyword", {"SearchByKeywordRequest": {"keyword": "1N4148", "records": 1}})
        n = (d.get("SearchResults") or {}).get("NumberOfResult")
        return f"Search API working ({n:,} results for a test search)" if isinstance(n, int) else "Search API working"

    @staticmethod
    def _parse(p: dict) -> SupplierPart:
        stock = p.get("AvailabilityInStock")
        if stock is None:
            m = re.search(r"([\d,]+)\s+In Stock", p.get("Availability") or "")
            stock = int(m.group(1).replace(",", "")) if m else 0
        params = {a.get("AttributeName", ""): a.get("AttributeValue", "") for a in p.get("ProductAttributes") or []}
        return SupplierPart(
            provider="mouser", pn=p.get("MouserPartNumber", ""), mpn=p.get("ManufacturerPartNumber", ""),
            manufacturer=p.get("Manufacturer", ""), description=p.get("Description", ""),
            datasheet=p.get("DataSheetUrl") or "", image=p.get("ImagePath") or "", url=p.get("ProductDetailUrl") or "",
            stock=int(stock) if str(stock).isdigit() else 0,
            price_breaks=[PriceBreak(int(b.get("Quantity", 1)), money(b.get("Price")), b.get("Currency", "USD"))
                          for b in p.get("PriceBreaks") or []],
            lifecycle=p.get("LifecycleStatus") or "", category=p.get("Category", ""), params=params,
            rohs=p.get("ROHSStatus", ""), moq=int(p["Min"]) if str(p.get("Min", "")).isdigit() else None,
            package=params.get("Package / Case", ""),
        )

    def get(self, pn: str) -> SupplierPart | None:
        key = f"get:{pn}"
        d = store.get("mouser", key, TTL)
        if d is None:
            d = self._post("/search/partnumber", {"SearchByPartRequest": {"mouserPartNumber": pn, "partSearchOptions": "Exact"}})
            store.put("mouser", key, d)
        parts = (d.get("SearchResults") or {}).get("Parts") or []
        if not parts:
            return None
        exact = [p for p in parts if pn.lower() in (p.get("MouserPartNumber", "").lower(), p.get("ManufacturerPartNumber", "").lower())]
        return self._parse((exact or parts)[0])

    def search(self, q: str, limit: int = 10) -> list[SupplierPart]:
        key = f"search:{q.lower()}:{limit}"
        d = store.get("mouser", key, TTL)
        if d is None:
            d = self._post("/search/keyword", {"SearchByKeywordRequest": {"keyword": q, "records": limit, "startingRecord": 0}})
            store.put("mouser", key, d)
        return [self._parse(p) for p in ((d.get("SearchResults") or {}).get("Parts") or [])][:limit]
