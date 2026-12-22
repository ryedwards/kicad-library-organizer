"""Cross-check a part's supplier listings: do LCSC, DigiKey and Mouser all sell a part that meets its spec?

A part's LCSC, DigiKey and Mouser numbers are often different manufacturer parts (the distributor picker
takes the in-stock part that meets the spec; numbers typed in by hand can drift). For a resistor that
says "10k" everywhere, the tolerance, power rating or voltage can still differ, and the board gets
whichever one the buyer orders.

The reference spec is the part's own LCSC listing (the JLC-assembled part), with any Tolerance /
Voltage / Power / Dielectric fields on the part filling in. Each other listing is compared with it:
- error: a different value or chip size, or a worse rating (looser tolerance, lower voltage or power,
  a weaker dielectric such as X5R for X7R, a lower current rating);
- warn: a different manufacturer part that isn't recorded as the MPN or an AltN_MPN.
Better ratings are fine (a 0.1 W part where 62.5 mW is asked).

Health checks are offline, so this only reads KiLO's supplier cache; `refresh()` (the "Re-check
suppliers" button, `kilo crosscheck`) fetches fresh listings.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CATEGORIES = ("RES", "CAP", "IND", "FB")
SUPPLIER_FIELD = {"lcsc": "LCSC", "digikey": "DigiKey_PN", "mouser": "Mouser_PN"}
NAME = {"lcsc": "LCSC", "digikey": "DigiKey", "mouser": "Mouser"}

_SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
# dielectric classes, best first (a better one meets a worse spec)
_DIEL_RANK = {"C0G": 0, "X8R": 1, "X7R": 2, "X7S": 3, "X6S": 4, "X5R": 5, "X7T": 6, "Y5V": 8, "Z5U": 8}


@dataclass
class Spec:
    value: float | None = None       # Ω, F or H
    size: str | None = None          # imperial chip size
    tol: float | None = None         # fraction (0.01 = ±1%)
    volts: float | None = None
    watts: float | None = None
    dielectric: str = ""
    tempco: float | None = None      # ppm/°C (resistors)
    amps: float | None = None        # current rating (inductors, beads)
    mpn: str = ""
    src: dict = field(default_factory=dict)  # which parameter each value came from (for messages)


def _num(s: str, units: str) -> float | None:
    """'10 kOhms' '10kΩ' '0.1 µF' '100nF' '15uH' -> float, in base units."""
    m = re.search(rf"(\d+(?:\.\d+)?)\s*([pnuµμmkKMG]?)\s*(?:{units})", s or "")
    return float(m.group(1)) * _SI[m.group(2)] if m else None


def _first(params: dict, *patterns: str) -> tuple[str, str]:
    for pat in patterns:
        for k, v in params.items():
            if re.fullmatch(pat, k, re.I) and v not in (None, "", "-"):
                return k, str(v)
    return "", ""


def _tol(s: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s or "")
    return float(m.group(1)) / 100 if m else None


def _watts(s: str) -> float | None:
    vals = []
    for num, milli in re.findall(r"(?<![\d/.])(\d+(?:\.\d+)?)\s*(m?)W\b", s or ""):
        vals.append(float(num) / (1000 if milli else 1))
    for den in re.findall(r"\b1/(\d+)\s*W\b", s or ""):
        vals.append(1 / float(den))
    return max(vals) if vals else None


def _diel(s: str) -> str:
    m = re.search(r"\b(X[5-8][RSTPU]|C0G|NP0|COG|Y5V|Z5U)\b", s or "", re.I)
    return {"NP0": "C0G", "COG": "C0G"}.get(m.group(1).upper(), m.group(1).upper()) if m else ""


def _size(s: str) -> str | None:
    m = re.search(r"(?<![\d.])(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![\d.])", s or "")
    return m.group(1) if m else None


def spec_of(category: str, sp) -> Spec:
    """Normalize one supplier listing (SupplierPart) into comparable numbers."""
    prm = sp.params or {}
    out = Spec(mpn=sp.mpn or "")
    unit = {"RES": "Ω|Ohm|ohm|R\\b", "CAP": "F", "IND": "H", "FB": "Ω|Ohm|ohm"}[category]
    k, v = _first(prm, {"RES": r"Resistance", "CAP": r"Capacitance", "IND": r"Inductance",
                        "FB": r"Impedance.*"}[category])
    out.value = _num(v, unit)
    out.src["value"] = k
    out.size = _size(sp.package or "") or _size(_first(prm, r"Package.*", r"Case.*", r"Supplier Device Package")[1])
    k, v = _first(prm, r"Tolerance")
    out.tol, out.src["tol"] = _tol(v), k
    k, v = _first(prm, r"Voltage.*Rated", r"Voltage Rating.*", r"Rated Voltage.*")
    out.volts, out.src["volts"] = _num(v, "V"), k
    k, v = _first(prm, r"Power.*", r"Power Rating")
    out.watts, out.src["watts"] = _watts(v), k
    if category == "CAP":
        k, v = _first(prm, r"Temperature Coefficient", r"Dielectric", r"Temperature Characteristic.*")
        out.dielectric = _diel(v)
    elif category == "RES":
        k, v = _first(prm, r"Temperature Coefficient")
        m = re.search(r"(\d+(?:\.\d+)?)\s*ppm", v)
        out.tempco = float(m.group(1)) if m else None
    if category in ("IND", "FB"):
        k, v = _first(prm, r"Current Rating.*", r"Current - Rated", r"Rated Current.*", r"Maximum DC Current", r"Current - Max")
        out.amps, out.src["amps"] = _num(v, "A"), k
    return out


def _part_spec(category: str, fields: dict) -> Spec:
    """What the part's own fields promise (fills gaps in the LCSC listing)."""
    s = Spec(mpn=fields.get("MPN", ""))
    s.tol = _tol(fields.get("Tolerance", ""))
    s.volts = _num(fields.get("Voltage", ""), "V")
    s.watts = _watts(fields.get("Power", ""))
    s.dielectric = _diel(fields.get("Dielectric", ""))
    s.size = _size(fields.get("Package", ""))
    return s


def _fmt(kind: str, v) -> str:
    if v is None:
        return "?"
    if kind == "tol":
        return f"±{v * 100:g}%"
    if kind == "volts":
        return f"{v:g} V"
    if kind == "watts":
        return f"{v * 1000:g} mW" if v < 1 else f"{v:g} W"
    if kind == "amps":
        return f"{v:g} A"
    if kind == "tempco":
        return f"±{v:g} ppm/°C"
    if kind == "value":
        for div, u in ((1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
            if abs(v) >= div * 0.999:
                return f"{v / div:g}{u}"
        return f"{v:g}"
    return str(v)


def compare(category: str, ref: Spec, other: Spec) -> list[str]:
    """Ways `other` fails to meet `ref` (empty: it meets it)."""
    bad = []
    if ref.value and other.value and abs(other.value - ref.value) > ref.value * 1e-3:
        bad.append(f"value {_fmt('value', other.value)} instead of {_fmt('value', ref.value)}")
    if ref.size and other.size and ref.size != other.size:
        bad.append(f"size {other.size} instead of {ref.size}")
    if ref.tol and other.tol and other.tol > ref.tol + 1e-9:
        bad.append(f"tolerance {_fmt('tol', other.tol)} (needs {_fmt('tol', ref.tol)})")
    if ref.volts and other.volts and other.volts < ref.volts - 1e-9:
        bad.append(f"rated {_fmt('volts', other.volts)} (needs {_fmt('volts', ref.volts)})")
    if ref.watts and other.watts and other.watts < ref.watts * 0.999:
        bad.append(f"power {_fmt('watts', other.watts)} (needs {_fmt('watts', ref.watts)})")
    if ref.dielectric and other.dielectric and \
            _DIEL_RANK.get(other.dielectric, 7) > _DIEL_RANK.get(ref.dielectric, 7):
        bad.append(f"dielectric {other.dielectric} (needs {ref.dielectric})")
    if ref.tempco and other.tempco and other.tempco > ref.tempco + 1e-9:
        bad.append(f"tempco {_fmt('tempco', other.tempco)} (needs {_fmt('tempco', ref.tempco)})")
    if ref.amps and other.amps and other.amps < ref.amps * 0.999:
        bad.append(f"current {_fmt('amps', other.amps)} (needs {_fmt('amps', ref.amps)})")
    return bad


def _norm(m: str) -> str:
    m = re.sub(r"\([^)]*\)\s*$", "", m or "")  # "SN74LVC1G66DBVR(UMW)": a maker tag, not part of the MPN
    return re.sub(r"[^A-Z0-9]", "", m.upper())


def same_mpn(a: str, b: str) -> bool:
    """Same orderable part, allowing a short packaging / ordering suffix ("PESD1LIN,135", "1N4448WX-TP")."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    return long_.startswith(short) and len(long_) - len(short) <= 3 and len(short) >= 5


def _cached(provider: str, pn: str):
    """The cached listing for a supplier number, however old (None if never fetched). No network."""
    from . import store
    from .suppliers.digikey import DigiKeyProvider
    from .suppliers.lcsc import _from_detail
    from .suppliers.mouser import MouserProvider
    try:
        if provider == "lcsc":
            m = re.search(r"C\d{3,}", pn.upper())
            d = store.get("lcsc", m.group(0)) if m else None
            return _from_detail(d) if d else None
        d = store.get(provider, f"get:{pn}")
        if not d:
            return None
        if provider == "digikey":
            prod = d.get("Product") if isinstance(d, dict) else None
            return DigiKeyProvider._parse(prod) if prod else None
        parts = (d.get("SearchResults") or {}).get("Parts") or []
        exact = [p for p in parts if pn.lower() in (p.get("MouserPartNumber", "").lower(), p.get("ManufacturerPartNumber", "").lower())]
        return MouserProvider._parse((exact or parts)[0]) if parts else None
    except Exception:  # noqa: BLE001 - a bad cache entry must never break the health scan
        return None


def check(category: str | None, fields: dict, fetch=None) -> dict:
    """{listings: {provider: {pn, mpn, ok, problems}}, issues: [(code, severity, message, extra)]}.
    fetch(provider, pn) -> SupplierPart: defaults to the offline cache."""
    out: dict = {"listings": {}, "issues": []}
    fetch = fetch or _cached
    numbers = {p: (fields.get(f) or "").strip() for p, f in SUPPLIER_FIELD.items()}
    listings = {p: fetch(p, pn) for p, pn in numbers.items() if pn}
    listings = {p: sp for p, sp in listings.items() if sp}
    known = [m for m in [fields.get("MPN", "")] + [v for k, v in fields.items() if re.fullmatch(r"Alt\d+_MPN", k) and v] if _norm(m)]
    for p, sp in listings.items():
        out["listings"][p] = {"pn": numbers[p], "mpn": sp.mpn, "manufacturer": sp.manufacturer, "problems": [], "ok": True}
        if sp.mpn and known and not any(same_mpn(sp.mpn, m) for m in known):
            out["listings"][p]["other_mpn"] = True
            out["issues"].append(("supplier_other_mpn", "warn",
                                  f"{NAME[p]} {numbers[p]} is {sp.manufacturer} {sp.mpn}, which isn't the MPN or an approved "
                                  f"alternate (AltN_MPN)", {"mpn": sp.mpn, "manufacturer": sp.manufacturer, "supplier": p}))
    if category not in CATEGORIES:
        return out
    ref_from = "lcsc" if "lcsc" in listings else next(iter(listings), None)
    if not ref_from:
        return out
    ref = spec_of(category, listings[ref_from])
    own = _part_spec(category, fields)
    for k in ("tol", "volts", "watts", "dielectric", "size"):
        if not getattr(ref, k) and getattr(own, k):
            setattr(ref, k, getattr(own, k))
    for p, sp in listings.items():
        if p == ref_from:
            continue
        bad = compare(category, ref, spec_of(category, sp))
        if bad:
            out["listings"][p].update(problems=bad, ok=False)
            out["issues"].append(("supplier_spec_mismatch", "error",
                                  f"{NAME[p]} {numbers[p]} ({sp.mpn}) doesn't meet the {NAME[ref_from]} part's spec: " + "; ".join(bad),
                                  {"supplier": p}))
    out["reference"] = ref_from
    return out


def refresh(category: str | None, fields: dict) -> dict:
    """Fetch fresh listings from the suppliers (network), then check."""
    from .suppliers import providers
    from . import store
    P = providers()

    def live(provider: str, pn: str):
        if provider != "lcsc":
            store.db().execute("DELETE FROM kv WHERE ns=? AND k=?", (provider, f"get:{pn}"))
            store.db().commit()
        if not P[provider].available():
            return _cached(provider, pn)
        try:
            return P[provider].get(pn)
        except Exception:  # noqa: BLE001 - one supplier down: use what we have
            return _cached(provider, pn)
    return check(category, fields, live)
