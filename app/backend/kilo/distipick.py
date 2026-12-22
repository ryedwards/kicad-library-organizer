"""DigiKey / Mouser part numbers for generic resistors and capacitors.

The rule is the one you'd use by hand: search the value + size, keep the parts that really match the spec,
take the one with the **most stock** (it's almost always the cheapest).

- spec: value (exact), chip size, plus any Voltage (min) / Dielectric / Tolerance (max) / Power (min) / tempco (max)
  already on the part
- only parts you can actually buy in small quantities count: DigiKey Cut Tape from qty 1 (marketplace and
  reel-only listings are skipped), Mouser minimum order <= 10
- the distributor part's MPN is recorded as an approved alternate (Alt2_MPN, Alt3_MPN...) when it isn't
  already the MPN or an alternate, so every supplier number says which manufacturer part it is
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from . import parts
from .autopick import requirements
from .health import chip_size

MAX_MOQ = 10


@dataclass
class Cand:
    provider: str
    pn: str
    mpn: str
    manufacturer: str
    stock: int
    value: float | None
    size: str | None
    volts: float | None = None
    dielectric: str = ""
    tol: float | None = None
    mw: float | None = None
    tempco: float | None = None      # ppm/°C, resistors
    price: float | None = None
    url: str = ""
    description: str = ""


# ---- value text <-> numbers -----------------------------------------------------------------
_SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


def _num(s: str, unit: str) -> float | None:
    """'0.022 µF' '4700 pF' '49.9 Ohms' '10 kOhms' '22nF' '4.7k Ohm' -> float."""
    m = re.search(rf"(\d+(?:\.\d+)?)\s*([pnuµμmkKMG]?)\s*{unit}", s, re.I if unit != "F" else 0)
    return float(m.group(1)) * _SI[m.group(2)] if m else None


def _tol(s: str) -> float | None:
    m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*%", s or "")
    return float(m.group(1)) / 100 if m else None


def _mw(s: str) -> float | None:
    m = re.search(r"(?<![\d/])(\d+(?:\.\d+)?)\s*(m?)W\b", s or "")
    if m:
        return float(m.group(1)) * (1 if m.group(2) else 1000)
    m = re.search(r"\b1/(\d+)\s*W", s or "")
    return 1000 / float(m.group(1)) if m else None


def _ppm(s: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*ppm", s or "")
    return float(m.group(1)) if m else None


def _diel(s: str) -> str:
    m = re.search(r"\b(X[5-8][RSTPU]|C0G|NP0|COG|Y5V|Z5U|X7T|X6S)\b", s or "", re.I)
    return {"NP0": "C0G", "COG": "C0G"}.get(m.group(1).upper(), m.group(1).upper()) if m else ""


def _size(s: str) -> str | None:
    m = re.search(r"(?<!\d)(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![\d.])", s or "")
    return m.group(1) if m else None


def fits(kind: str, c: Cand, value: float, size: str, need: dict) -> bool:
    if c.value is None or abs(c.value - value) > value * 1e-3 + 1e-15 or c.size != size or c.stock <= 0:
        return False
    if need.get("tol") and (c.tol is None or c.tol > need["tol"] + 1e-9):
        return False
    if kind == "CAP":
        if c.dielectric in ("Y5V", "Z5U"):
            return False
        if need.get("dielectric") and c.dielectric not in (need["dielectric"], "C0G"):
            return False
        if need.get("volts") and (c.volts or 0) < need["volts"]:
            return False
    else:
        if need.get("mw") and (c.mw or 0) < need["mw"] - 1e-6:
            return False
        if need.get("tempco") and (c.tempco is None or c.tempco > need["tempco"] + 1e-9):
            return False
    return True


# ---- DigiKey --------------------------------------------------------------------------------
# Parametric search: category + exact value + package + Cut Tape + in stock, sorted by stock.
# Filter ids come from DigiKey's own option lists (it spells the same value several ways: "22 nF", "0.022 µF").
DK_CATEGORY = {"CAP": ("60", 2049, "Capacitance", "F"), "RES": ("52", 2085, "Resistance", "Ohm")}
DK_PACKAGE_PARAM = 16
DK_CUT_TAPE = "2"


def _dk_search(dk, cat: str, pfs: list, limit: int) -> dict:
    return dk._req("POST", "/products/v4/search/keyword", json={
        "Keywords": "", "Limit": limit, "Offset": 0,
        "FilterOptionsRequest": {"SearchOptions": ["InStock"], "PackagingFilter": [{"Id": DK_CUT_TAPE}],
                                 "ParameterFilterRequest": {"CategoryFilter": {"Id": cat}, "ParameterFilters": pfs}},
        "SortOptions": {"Field": "QuantityAvailable", "SortOrder": "Descending"}}) or {}


def _dk_options(dk, kind: str) -> dict[int, list[tuple[str, str]]]:
    from . import store
    cat = DK_CATEGORY[kind][0]
    key = f"options:{cat}"
    d = store.get("digikey", key, 7 * 86400)
    if d is None:
        r = _dk_search(dk, cat, [], 1)
        d = {str(pf["ParameterId"]): [(v["ValueId"], v["ValueName"]) for v in pf.get("FilterValues") or []]
             for pf in (r.get("FilterOptions") or {}).get("ParametricFilters") or []}
        store.put("digikey", key, d)
    return {int(k): [tuple(x) for x in v] for k, v in d.items()}


def _dk_cand(p: dict) -> Cand | None:
    prm = {x.get("ParameterText", ""): x.get("ValueText", "") for x in p.get("Parameters") or []}
    ct = [v for v in p.get("ProductVariations") or []
          if "Cut Tape" in ((v.get("PackageType") or {}).get("Name") or "") and (v.get("MinimumOrderQuantity") or 1) <= MAX_MOQ]
    if not ct:
        return None
    v = max(ct, key=lambda x: x.get("QuantityAvailableforPackageType") or 0)
    pricing = v.get("StandardPricing") or []
    val = _num(prm.get("Capacitance", ""), "F") if prm.get("Capacitance") else _num(prm.get("Resistance", ""), "Ohm")
    return Cand(provider="digikey", pn=v.get("DigiKeyProductNumber", ""), mpn=p.get("ManufacturerProductNumber", ""),
                manufacturer=(p.get("Manufacturer") or {}).get("Name", ""),
                stock=int(v.get("QuantityAvailableforPackageType") or 0), value=val, size=_size(prm.get("Package / Case", "")),
                volts=_num(prm.get("Voltage - Rated", ""), "V"), dielectric=_diel(prm.get("Temperature Coefficient", "")),
                tol=_tol(prm.get("Tolerance", "")), mw=_mw(prm.get("Power (Watts)", "")),
                tempco=_ppm(prm.get("Temperature Coefficient", "")),
                price=float(pricing[0]["UnitPrice"]) if pricing else None, url=p.get("ProductUrl") or "",
                description=(p.get("Description") or {}).get("ProductDescription", ""))


def digikey_candidates(kind: str, value: float, size: str) -> list[Cand]:
    from . import store
    from .suppliers.digikey import DigiKeyProvider
    dk = DigiKeyProvider()
    cat, vparam, _vname, unit = DK_CATEGORY[kind]
    opts = _dk_options(dk, kind)
    pkg = [vid for vid, name in opts.get(DK_PACKAGE_PARAM, []) if name.startswith(f"{size} (")]
    vals = [vid for vid, name in opts.get(vparam, []) if (x := _num(name, unit)) is not None
            and abs(x - value) <= value * 1e-3 + 1e-15 and (value > 0 or x == 0)]
    if kind == "RES" and value == 0:
        vals = [vid for vid, name in opts.get(vparam, []) if re.match(r"0\s*Ohms?$", name)]
    if not pkg or not vals:
        return []
    key = f"param:{cat}:{','.join(vals)}:{','.join(pkg)}"
    d = store.get("digikey", key, 86400)
    if d is None:
        d = _dk_search(dk, cat, [{"ParameterId": DK_PACKAGE_PARAM, "FilterValues": [{"Id": x} for x in pkg]},
                                 {"ParameterId": vparam, "FilterValues": [{"Id": x} for x in vals]}], 50)
        store.put("digikey", key, d)
    out = [c for p in d.get("Products") or [] if (c := _dk_cand(p))]
    return out


# ---- Mouser ---------------------------------------------------------------------------------
# Mouser's API has no parametric search and its keyword search is fuzzy, so Mouser is asked about the
# equivalents already verified against DigiKey's parametric data (plus the part's MPN / alternates),
# by exact part number, 10 per request. The one Mouser has the most of wins.
def _mouser_stock(p: dict) -> int:
    stock = p.get("AvailabilityInStock")
    if stock in (None, ""):
        m = re.search(r"([\d,]+)\s+In Stock", p.get("Availability") or "")
        stock = m.group(1).replace(",", "") if m else 0
    try:
        return int(str(stock).replace(",", ""))
    except ValueError:
        return 0


def _mouser_cand(p: dict, spec: Cand) -> Cand | None:
    from .fields import norm_pn
    if norm_pn(p.get("ManufacturerPartNumber", "")) != norm_pn(spec.mpn):
        return None
    try:
        moq = int(p.get("Min") or 1)
    except ValueError:
        moq = 1
    if moq > MAX_MOQ or not p.get("MouserPartNumber") or p.get("MouserPartNumber", "").upper() == "N/A":
        return None
    breaks = p.get("PriceBreaks") or []
    price = None
    if breaks and (m := re.search(r"[\d.]+", (breaks[0].get("Price") or "").replace(",", "."))):
        price = float(m.group(0))
    return Cand(**(asdict(spec) | {"provider": "mouser", "pn": p["MouserPartNumber"], "stock": _mouser_stock(p),
                                   "price": price, "url": p.get("ProductDetailUrl") or "",
                                   "manufacturer": p.get("Manufacturer") or spec.manufacturer,
                                   "description": p.get("Description") or spec.description}))


def mouser_candidates(specs: list[Cand]) -> list[Cand]:
    from . import store
    from .suppliers.mouser import MouserProvider
    m = MouserProvider()
    out: dict[str, Cand] = {}
    for i in range(0, len(specs), 10):
        chunk = specs[i:i + 10]
        q = "|".join(c.mpn for c in chunk)
        key = f"multi:{q}"
        d = store.get("mouser", key, 86400)
        if d is None:
            d = m._post("/search/partnumber", {"SearchByPartRequest": {"mouserPartNumber": q, "partSearchOptions": "Exact"}})
            store.put("mouser", key, d)
        for p in (d.get("SearchResults") or {}).get("Parts") or []:
            for spec in chunk:
                c = _mouser_cand(p, spec)
                if c and c.pn not in out:
                    out[c.pn] = c
    return list(out.values())


FIELD = {"digikey": "DigiKey_PN", "mouser": "Mouser_PN"}


def primary_spec(fields: dict, kind: str, value: float | None) -> dict:
    """What an alternate must meet: the part's own fields, else its primary (LCSC) part's datasheet values.
    A 1% resistor only gets 1% alternates, a 50V X7R capacitor only >=50V X7R (or C0G) ones."""
    need = requirements(fields)
    if fields.get("LCSC"):
        try:
            from .suppliers.lcsc import LcscProvider
            det = LcscProvider().get(fields["LCSC"])
        except Exception:  # noqa: BLE001
            det = None
        prm = det.params if det else {}
        if "tol" not in need and (t := _tol(prm.get("Tolerance", ""))):
            need["tol"] = t
        if kind == "CAP":
            if "volts" not in need and (v := _num(prm.get("Voltage Rating", ""), "V")):
                need["volts"] = v
            if "dielectric" not in need and (d := _diel(prm.get("Temperature Coefficient", ""))):
                need["dielectric"] = d
        else:
            if "mw" not in need and (w := _mw(prm.get("Power(Watts)", ""))):
                need["mw"] = w
            if "tempco" not in need and (t := _ppm(prm.get("Temperature Coefficient", ""))) and t <= 300:
                need["tempco"] = t   # 0R jumpers list ±800 ppm: no real requirement
    if kind == "RES" and not value:
        need.pop("tol", None)          # 0R jumpers: tolerance is meaningless
    return need


def verify_existing(prov: str, pn: str, kind: str, value: float, size: str) -> str | None:
    """None if an existing supplier number really is this value + size, else what's wrong with it.
    (Numbers copied from old designs are often for another value, size, or even another supplier.)"""
    if prov == "digikey":
        from .suppliers.digikey import DigiKeyProvider
        try:
            sp = DigiKeyProvider().get(pn)
        except Exception:  # noqa: BLE001
            return None                         # can't check right now: leave it alone
        if sp is None:
            return "not a DigiKey part number"
        prm = sp.params
        v = _num(prm.get("Capacitance", ""), "F") if kind == "CAP" else _num(prm.get("Resistance", ""), "Ohm")
        sz = _size(prm.get("Package / Case", ""))
    else:
        from .suppliers.mouser import MouserProvider
        try:
            sp = MouserProvider().get(pn)
        except Exception:  # noqa: BLE001
            return None
        if sp is None:
            return "not a Mouser part number"
        v = _num(sp.description, "F") if kind == "CAP" else _num(sp.description.replace("Ω", "Ohm"), "Ohm")
        sz = _size(sp.params.get("Package / Case", "") or sp.description)
    unit = "F" if kind == "CAP" else "Ω"
    if v is not None and abs(v - value) > value * 1e-3 + 1e-15:
        return f"is a {parts.fmt_value(v, unit)} part ({sp.mpn})"
    if sz and sz != size:
        return f"is a {sz} part ({sp.mpn})"
    return None


# ---- planning / applying --------------------------------------------------------------------
def _alts(fields: dict) -> list[tuple[int, str]]:
    out = []
    for k, v in fields.items():
        if (m := re.fullmatch(r"Alt(\d+)_MPN", k)) and v:
            out.append((int(m.group(1)), v))
    return sorted(out)


def plan(ipn: str, providers: tuple[str, ...] = ("digikey", "mouser"), pick: dict | None = None,
         force: bool = False) -> dict:
    """`pick` = {"digikey": "<DigiKey PN>"} to choose a specific candidate instead of the top one."""
    from .fields import norm_pn
    from .library import get_library
    p = get_library().part(ipn)
    if not p:
        raise KeyError(ipn)
    out: dict = {"ipn": ipn, "providers": {}, "fields": {}}
    if p.category not in ("RES", "CAP"):
        return out | {"status": "skip", "reason": "distributor auto-pick is for resistors and capacitors"}
    size = chip_size(p.footprint_ref or "") or chip_size(p.fields.get("Package", ""))
    value = parts.parse_value((p.fields.get("Value") or "").split()[0] if p.fields.get("Value") else "")
    if not size or value is None:
        return out | {"status": "skip", "reason": "not a chip part (needs a value and an 0402/0603/... footprint)"}
    need = primary_spec(p.fields, p.category, value)
    out |= {"value": p.fields.get("Value"), "package": size, "need": need}
    fields = dict(p.fields)
    known = {norm_pn(p.fields.get("MPN", ""))} | {norm_pn(v) for _, v in _alts(p.fields)}
    dk_cands: list[Cand] | None = None
    dk_error = None
    for prov in providers:
        res: dict = {"candidates": []}
        out["providers"][prov] = res
        if p.fields.get(FIELD[prov]) and not force and not (pick and prov in pick):
            bad = verify_existing(prov, p.fields[FIELD[prov]], p.category, value, size)
            if bad is None:
                res["reason"] = f"already has {FIELD[prov]} {p.fields[FIELD[prov]]}"
                continue
            res["replaced"] = f"{p.fields[FIELD[prov]]}: {bad}"
        try:
            if dk_cands is None and dk_error is None:
                try:
                    dk_cands = [c for c in digikey_candidates(p.category, value, size) if fits(p.category, c, value, size, need)]
                    dk_cands.sort(key=lambda c: (-c.stock, c.price or 9e9))
                except Exception as e:  # noqa: BLE001
                    dk_error = str(e)
            if prov == "digikey":
                if dk_error:
                    raise RuntimeError(dk_error)
                cands = list(dk_cands)
            else:
                specs = list(dk_cands or [])[:20]
                own = [Cand("spec", "", mpn, "", 1, value, size) for mpn in
                       [p.fields.get("MPN", "")] + [v for _, v in _alts(p.fields)] if mpn]
                seen = {norm_pn(c.mpn) for c in specs}
                specs = [c for c in own if norm_pn(c.mpn) not in seen] + specs
                cands = [c for c in mouser_candidates(specs) if c.stock > 0]
                cands.sort(key=lambda c: (-c.stock, c.price or 9e9))
        except Exception as e:  # noqa: BLE001
            res["error"] = str(e)
            continue
        res["candidates"] = [asdict(c) for c in cands[:8]]
        want = (pick or {}).get(prov)
        choice = next((c for c in cands if c.pn == want), None) if want else (cands[0] if cands else None)
        if not choice:
            res["reason"] = f"no in-stock {p.fields.get('Value')} {size} part" + (f" meeting {need}" if need else "")
            continue
        res["choice"] = asdict(choice)
        res["reason"] = f"most stock: {choice.stock:,}" + (f" (replaces {res['replaced']})" if res.get("replaced") else "")
        out["fields"][FIELD[prov]] = choice.pn
        if norm_pn(choice.mpn) not in known:
            n = 1
            while fields.get(f"Alt{n}_MPN") or out["fields"].get(f"Alt{n}_MPN"):
                n += 1
            out["fields"][f"Alt{n}_MPN"] = choice.mpn
            out["fields"][f"Alt{n}_Manufacturer"] = choice.manufacturer
            known.add(norm_pn(choice.mpn))
    out["status"] = "ok" if out["fields"] else "none"
    return out


def apply(ipn: str, providers=("digikey", "mouser"), pick: dict | None = None, force: bool = False) -> dict:
    from .library import get_library
    from . import tidy
    r = plan(ipn, tuple(providers), pick, force)
    if r["fields"]:
        get_library().update_fields(ipn, r["fields"])
        tidy.tidy(apply=True)
        r["applied"] = True
    return r


def run_all(ipns: list[str] | None = None, do_apply: bool = False, providers=("digikey", "mouser"),
            force: bool = False) -> list[dict]:
    from .library import get_library
    from . import tidy
    lib = get_library()
    todo = ipns or [p.ipn for p in lib.parts() if p.category in ("RES", "CAP")]   # existing numbers get verified
    out = []
    for ipn in sorted(todo):
        try:
            r = plan(ipn, tuple(providers), None, force)
        except Exception as e:  # noqa: BLE001
            r = {"ipn": ipn, "status": "error", "reason": str(e), "providers": {}, "fields": {}}
        if do_apply and r["fields"]:
            lib.update_fields(ipn, r["fields"])
            r["applied"] = True
        out.append(r)
    if do_apply:
        tidy.tidy(apply=True)
    return out
