"""Pick a real orderable part for a generic resistor / capacitor, the way you'd do it by hand on LCSC:
search "<value> <package>", take the JLC **Basic** part; if there is none, the one with the **most stock**.

- candidates: jlcsearch (structured JLC catalog: exact value + package, Basic/Preferred flags)
- stock: jlcsearch's stock numbers are stale (Basic parts often show "out of stock"), so the
  finalists are checked against LCSC's live product page, which also gives the current JLC class
- sanity filters: same value (±0.1%) and package; capacitors must be ceramic, not Y5V/Z5U, and meet
  any Voltage / Dielectric / Tolerance already on the part; resistors meet Tolerance / Power
- tiers: Basic, then Preferred (also no JLC loading fee), then Extended; highest live stock wins in a tier
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from . import parts, store
from .health import chip_size

BAD_DIELECTRIC = {"Y5V", "Z5U", "Y5U", "Y5P", "Z5V"}
TIER = {"Basic": 0, "Preferred": 1, "Extended": 2}
EXTENDED_LIVE_CHECKS = 20


def _jlcsearch(kind: str, value: float, package: str) -> list[dict]:
    import httpx
    ep, arg = {"RES": ("resistors", "resistance"), "CAP": ("capacitors", "capacitance")}[kind]
    key = f"{ep}:{value:g}:{package}"
    rows = store.get("jlcsearch", key, 86400)
    if rows is None:
        r = httpx.get(f"https://jlcsearch.tscircuit.com/{ep}/list.json", params={arg: f"{value:g}", "package": package},
                      timeout=30, headers={"User-Agent": "kilo/0.1"})
        rows = r.json().get(ep, []) if r.status_code == 200 else []
        store.put("jlcsearch", key, rows)
    return rows


def requirements(fields: dict) -> dict:
    """Constraints already stated on the part (Voltage / Dielectric / Tolerance / Power fields or in Value)."""
    val = fields.get("Value", "")
    need: dict = {}
    v = fields.get("Voltage") or (m.group(0) if (m := re.search(r"(?<![\w.])\d+(?:\.\d+)?\s*V\b", val)) else "")
    if m := re.search(r"\d+(?:\.\d+)?", v or ""):
        need["volts"] = float(m.group(0))
    d = fields.get("Dielectric") or (m.group(0) if (m := re.search(r"\b(X[5-8][RSTP]|C0G|NP0|COG)\b", val, re.I)) else "")
    if d:
        need["dielectric"] = {"COG": "C0G", "NP0": "C0G"}.get(d.upper(), d.upper())
    t = fields.get("Tolerance") or (m.group(0) if (m := re.search(r"\d+(?:\.\d+)?\s*%", val)) else "")
    if m := re.search(r"\d+(?:\.\d+)?", t or ""):
        need["tol"] = float(m.group(0)) / 100
    p = fields.get("Power", "")
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(m?)W", p):
        need["mw"] = float(m.group(1)) * (1 if m.group(2) else 1000)
    return need


def _fits(kind: str, x: dict, value: float, package: str, need: dict) -> bool:
    vk = "resistance" if kind == "RES" else "capacitance_farads"
    if x.get(vk) is None or abs(float(x[vk]) - value) > value * 1e-3 + 1e-15 or x.get("package") != package:
        return False
    tol = x.get("tolerance_fraction")
    if need.get("tol") and tol and tol > need["tol"] + 1e-9:
        return False
    if kind == "CAP":
        tc = (x.get("temperature_coefficient") or "").upper().replace("NP0", "C0G").replace("COG", "C0G")
        if x.get("is_polarized") or (x.get("capacitor_type") not in (None, "ceramic")) or tc in BAD_DIELECTRIC:
            return False
        if need.get("dielectric") and tc != need["dielectric"]:
            return False
        if need.get("volts") and (x.get("voltage_rating") or 0) < need["volts"]:
            return False
    else:
        if x.get("is_potentiometer") or x.get("is_multi_resistor_chip"):
            return False
        if need.get("mw") and (x.get("power_watts") or 0) < need["mw"]:
            return False
    return True


def _live(code: str):
    from .suppliers.lcsc import LcscProvider
    try:
        return LcscProvider().get(code)
    except Exception:  # noqa: BLE001
        return None


def rank(kind: str, value: float, package: str, need: dict | None = None, limit: int = 8) -> list[dict]:
    """Candidates best-first. Each row is a jlcsearch row plus code, jlc_type, live_stock, live (SupplierPart)."""
    need = need or {}
    rows = [dict(x) for x in _jlcsearch(kind, value, package) if _fits(kind, x, value, package, need)]
    for x in rows:
        x["code"] = f"C{x['lcsc']}"
        x["jlc_type"] = "Basic" if x.get("is_basic") else ("Preferred" if x.get("is_preferred") else "Extended")
    # live-check every Basic/Preferred part plus the most-stocked Extended ones (jlcsearch order as a hint)
    rows.sort(key=lambda x: (TIER[x["jlc_type"]], -(x.get("stock") or 0), x.get("price1") or 9))
    check = [x for x in rows if x["jlc_type"] != "Extended"] + \
            [x for x in rows if x["jlc_type"] == "Extended"][:EXTENDED_LIVE_CHECKS]
    with ThreadPoolExecutor(8) as ex:
        for x, det in zip(check, ex.map(lambda r: _live(r["code"]), check)):
            x["live"] = det
            if det:
                x["live_stock"] = det.stock or 0
                x["jlc_type"] = det.extra.get("jlc_type") or x["jlc_type"]
    checked = [x for x in rows if x.get("live")]
    checked.sort(key=lambda x: (x["live_stock"] <= 0, TIER.get(x["jlc_type"], 2), -x["live_stock"]))
    return checked[:limit]


def _fields_for(kind: str, x: dict, package: str) -> dict:
    det = x["live"]
    f = {"MPN": det.mpn or x.get("mfr", ""), "Manufacturer": det.manufacturer, "LCSC": x["code"],
         "JLC_Type": x["jlc_type"], "Package": package, "Lifecycle": det.lifecycle, "RoHS": det.rohs}
    if det.datasheet:
        f["Datasheet"] = det.datasheet
    tol = f"±{x['tolerance_fraction'] * 100:g}%" if x.get("tolerance_fraction") else ""
    if kind == "CAP":
        val = parts.fmt_value(float(x["capacitance_farads"]), "F")
        volt = f"{x['voltage_rating']:g}V" if x.get("voltage_rating") else ""
        tc = x.get("temperature_coefficient") or ""
        f |= {"Voltage": volt, "Dielectric": tc, "Tolerance": tol}
        f["Description"] = " ".join(s for s in ("Capacitor", val, volt, tc, tol, package) if s)
    else:
        val = parts.fmt_value(float(x["resistance"]), "Ω")
        pw = f"{x['power_watts']:g}mW" if x.get("power_watts") else ""
        f |= {"Tolerance": tol, "Power": pw}
        f["Description"] = " ".join(s for s in ("Resistor", val, tol, pw, package) if s)
    return {k: v for k, v in f.items() if v}


def _summary(x: dict) -> dict:
    return {"lcsc": x["code"], "mpn": x["live"].mpn or x.get("mfr"), "manufacturer": x["live"].manufacturer,
            "jlc_type": x["jlc_type"], "stock": x.get("live_stock"), "price": x.get("price1"),
            "description": x.get("description", "")}


def _duplicate(lib, ipn: str, lcsc: str, mpn: str, footprint: str) -> str | None:
    from .fields import norm_pn
    for q in lib.parts():
        if q.ipn == ipn:
            continue
        if (lcsc and q.fields.get("LCSC") == lcsc) or (mpn and norm_pn(q.fields.get("MPN", "")) == norm_pn(mpn)):
            if (q.footprint_ref or "").split(":")[-1] == (footprint or "").split(":")[-1]:
                return q.ipn
    return None


def plan(ipn: str, lcsc: str | None = None, force: bool = False) -> dict:
    """What auto-pick would do for one part. `lcsc` forces a particular candidate."""
    from .library import get_library
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise KeyError(ipn)
    kind = p.category
    out: dict = {"ipn": ipn, "status": "skip", "candidates": []}
    if kind not in ("RES", "CAP"):
        return out | {"reason": "auto-pick is for resistors and capacitors"}
    if p.fields.get("MPN") and not force and not lcsc:
        return out | {"reason": f"already has MPN {p.fields['MPN']}"}
    package = chip_size(p.footprint_ref or "") or chip_size(p.fields.get("Package", ""))
    if not package:
        return out | {"reason": "no chip size (0402/0603/...) in the footprint or Package"}
    if not lcsc and p.fields.get("LCSC") and not force:
        lcsc = p.fields["LCSC"]          # an LCSC number from the design: complete the part from it
    value = parts.parse_value(p.fields.get("Value", "").split()[0] if p.fields.get("Value") else "")
    need = requirements(p.fields)
    rows = rank(kind, value, package, need) if value else []
    out["candidates"] = [_summary(x) for x in rows]
    out |= {"value": p.fields.get("Value"), "package": package, "need": need}
    choice = next((x for x in rows if x["code"] == lcsc), None) if lcsc else (rows[0] if rows else None)
    if lcsc and choice is None:
        det = _live(lcsc)
        if det is None:
            return out | {"reason": f"LCSC {lcsc} not found"}
        if kind == "CAP" and det.params.get("Capacitance") is None and value is None:
            return out | {"reason": "can't read the value"}
        row = {"code": lcsc, "live": det, "live_stock": det.stock or 0, "jlc_type": det.extra.get("jlc_type") or "",
               "lcsc": lcsc[1:], "mfr": det.mpn}
        # parametrics from LCSC's own table when jlcsearch doesn't list it
        prm = det.params
        if kind == "CAP":
            row |= {"capacitance_farads": value or parts.parse_value(prm.get("Capacitance", "")) or 0,
                    "voltage_rating": float(re.sub(r"[^\d.]", "", prm.get("Voltage Rating", "")) or 0) or None,
                    "temperature_coefficient": prm.get("Temperature Coefficient", ""),
                    "tolerance_fraction": (float(re.sub(r"[^\d.]", "", prm.get("Tolerance", "")) or 0) / 100) or None}
        else:
            row |= {"resistance": value or parts.parse_value(prm.get("Resistance", "")) or 0,
                    "tolerance_fraction": (float(re.sub(r"[^\d.]", "", prm.get("Tolerance", "")) or 0) / 100) or None,
                    "power_watts": (float(m.group(1)) * (1 if m.group(2) else 1000))
                    if (m := re.search(r"(\d+(?:\.\d+)?)\s*(m?)W", prm.get("Power(Watts)", ""))) else None}
        choice = row
        out["candidates"] = [_summary(row)] + [c for c in out["candidates"] if c["lcsc"] != lcsc]
    if choice is None:
        why = "can't read the value" if not value else f"no in-stock JLC part for {p.fields.get('Value')} {package}"
        return out | {"reason": why + (f" with {need}" if need else "")}
    fields = _fields_for(kind, choice, package)
    if p.fields.get("MPN") and p.fields["MPN"] != fields["MPN"]:
        fields["Prev_MPN"] = p.fields["MPN"]
    out |= {"status": "ok", "choice": _summary(choice), "fields": fields,
            "reason": (f"JLC {choice['jlc_type']}, {choice.get('live_stock', 0):,} in stock")}
    dup = _duplicate(lib, ipn, fields["LCSC"], fields["MPN"], p.footprint_ref or "")
    if dup:
        out |= {"status": "duplicate", "duplicate_of": dup, "reason": f"same part as {dup}"}
    return out


def apply(ipn: str, lcsc: str | None = None, force: bool = False) -> dict:
    from .library import get_library
    r = plan(ipn, lcsc, force)
    if r["status"] == "ok":
        get_library().update_fields(ipn, r["fields"])
        r["applied"] = True
        _tidy()
    return r


def _tidy() -> None:
    from . import tidy
    tidy.tidy(apply=True)   # new fields (Voltage, Dielectric...) into the standard order


def merge(dup: str, keep: str) -> None:
    """Retire `dup` in favor of `keep` (same orderable part), keeping keep's data and adding dup's MPN as an alternate."""
    from . import merge as m
    m.apply([keep, dup], keep, choices={}, symbol=keep, footprint=None)


def run_all(ipns: list[str] | None = None, do_apply: bool = False, merge_duplicates: bool = False) -> list[dict]:
    from .library import get_library
    lib = get_library()
    todo = ipns or [p.ipn for p in lib.parts() if p.category in ("RES", "CAP") and not p.fields.get("MPN")]
    out = []
    for ipn in sorted(todo):
        try:
            r = plan(ipn)
        except Exception as e:  # noqa: BLE001
            r = {"ipn": ipn, "status": "error", "reason": str(e)}
        if do_apply and r["status"] == "ok":
            lib.update_fields(ipn, r["fields"])
            r["applied"] = True
        elif do_apply and merge_duplicates and r["status"] == "duplicate":
            merge(ipn, r["duplicate_of"])
            r["merged_into"] = r["duplicate_of"]
        out.append(r)
    if do_apply:
        _tidy()
    return out
