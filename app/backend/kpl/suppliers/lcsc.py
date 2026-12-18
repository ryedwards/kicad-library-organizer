"""LCSC / JLCPCB: product detail + search via LCSC's public storefront JSON."""
from __future__ import annotations

import re

import httpx

from .. import store
from .base import PriceBreak, Provider, ProviderError, SupplierPart

DETAIL = "https://wmsc.lcsc.com/ftps/wm/product/detail"
SEARCH = "https://wmsc.lcsc.com/ftps/wm/search/global"
JLCSEARCH = "https://jlcsearch.tscircuit.com/api/search"
UA = {"User-Agent": "kpl-library-manager/0.1", "Accept": "application/json"}
TTL = 12 * 3600

# LCSC catalog (parent / leaf) -> KPL category prefix
CATALOG_RULES = [
    (r"tvs|esd", "TVS"), (r"ferrite", "FB"), (r"\bled|light emitting", "LED"), (r"mosfet", "FET"),
    (r"bipolar|bjt|transistors? \(", "BJT"), (r"crystal|oscillator|resonator", "OSC"), (r"fuse|ptc", "FUS"),
    (r"relay", "RLY"), (r"connector|header|socket|terminal", "CON"), (r"switch", "SW"),
    (r"resistor", "RES"), (r"capacitor", "CAP"), (r"inductor|choke", "IND"), (r"diode|rectifier", "DIO"),
    (r"microcontroller|embedded processor|mcu", "MCU"), (r"power management|pmic|regulator|dc-dc|ldo", "PWR"),
    (r"interface|transceiver|isolator|optocoupler", "IFC"), (r"memory|flash|eeprom", "MEM"),
    (r"amplifier|comparator|data acquisition|adc|dac|analog", "ANA"), (r"logic", "LOG"), (r"sensor", "SEN"),
    (r"rf|wireless|module", "MOD"), (r"mechanical|hardware", "MEC"),
]


def catalog_to_prefix(*names: str) -> str | None:
    # leaf catalog first (most specific)
    for n in names:
        n = (n or "").lower()
        if not n:
            continue
        for rx, p in CATALOG_RULES:
            if re.search(rx, n):
                return p
    return None


def _get(url, params):
    try:
        r = httpx.get(url, params=params, headers=UA, timeout=30, follow_redirects=True)
    except httpx.HTTPError as e:
        raise ProviderError(f"LCSC: {e}") from e
    if r.status_code != 200:
        raise ProviderError(f"LCSC HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise ProviderError("LCSC returned non-JSON") from e


def _from_detail(d: dict) -> SupplierPart:
    params = {}
    for p in d.get("paramVOList") or []:
        if p.get("paramNameEn") and p.get("paramValueEn") not in (None, "", "-"):
            params[p["paramNameEn"]] = p["paramValueEn"]
    pb = [PriceBreak(int(x["ladder"]), float(x.get("usdPrice") or x.get("productPrice") or 0))
          for x in d.get("productPriceList") or []]
    parents = [c.get("catalogNameEn", "") for c in d.get("parentCatalogList") or []]
    smt = (d.get("smtLabel") or "").upper()
    jlc = {"BASE": "Basic", "BASIC": "Basic", "EXPAND": "Extended", "PREFERRED": "Preferred"}.get(smt, "")
    imgs = d.get("productImages") or []
    return SupplierPart(
        provider="lcsc", pn=d.get("productCode", ""), mpn=d.get("productModel", ""),
        manufacturer=d.get("brandNameEn", ""), description=d.get("productIntroEn") or d.get("productNameEn") or "",
        datasheet=d.get("pdfUrl") or "", image=imgs[0] if imgs else "",
        url=f"https://www.lcsc.com/product-detail/{d.get('productCode', '')}.html",
        stock=d.get("stockNumber"), price_breaks=pb, package=d.get("encapStandard") or "",
        category=" / ".join([*parents, d.get("catalogName") or ""]).strip(" /"), params=params,
        rohs="RoHS" if d.get("isEnvironment") else "", moq=d.get("minBuyNumber"),
        lifecycle="Active" if (d.get("productCycle") or "normal") == "normal" else d.get("productCycle", ""),
        extra={"jlc_type": jlc, "kpl_category": catalog_to_prefix(d.get("catalogName", ""), *reversed(parents)),
               "alternates": [a.get("productCode") for a in (d.get("alternatePartList") or [])][:5]},
    )


class LcscProvider(Provider):
    name = "lcsc"

    def check(self) -> str:
        d = _get(DETAIL, {"productCode": "C25744"})
        if not (d or {}).get("result"):
            raise ProviderError("LCSC answered but returned no product data")
        return "LCSC/JLC catalog reachable (no key needed)"

    def get(self, pn: str) -> SupplierPart | None:
        m = re.search(r"C\d{3,}", pn.upper())
        if not m:
            return None
        code = m.group(0)
        cached = store.get("lcsc", code, TTL)
        if cached is None:
            d = _get(DETAIL, {"productCode": code})
            cached = d.get("result")
            if not cached:
                return None
            store.put("lcsc", code, cached)
        return _from_detail(cached)

    def search(self, q: str, limit: int = 10) -> list[SupplierPart]:
        if re.fullmatch(r"\s*C\d{3,}\s*", q.upper()):
            p = self.get(q)
            return [p] if p else []
        key = f"search:{q.lower()}:{limit}"
        cached = store.get("lcsc", key, TTL)
        if cached is None:
            # jlcsearch gives a clean JSON list of JLC-stocked parts (lcsc id, mfr, package, stock, price)
            d = _get(JLCSEARCH, {"q": q, "limit": limit, "full": "true"})
            cached = d.get("components", [])
            store.put("lcsc", key, cached)
        out = []
        for c in cached[:limit]:
            lcsc = f"C{c.get('lcsc')}" if str(c.get("lcsc", "")).isdigit() else str(c.get("lcsc", ""))
            out.append(SupplierPart(
                provider="lcsc", pn=lcsc, mpn=c.get("mfr", ""), manufacturer=c.get("manufacturer", "") or "",
                description=c.get("description", ""), package=c.get("package", ""), stock=c.get("stock"),
                price_breaks=[PriceBreak(1, float(c["price"]))] if c.get("price") else [],
                url=f"https://www.lcsc.com/product-detail/{lcsc}.html",
                extra={"jlc_type": "Basic" if c.get("is_basic") else ("Preferred" if c.get("is_preferred") else "Extended")},
            ))
        return out
