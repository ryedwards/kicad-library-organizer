"""The Specs field: a part's key ratings on one line, as the supplier lists them.

e.g. a resistor: "10kΩ 62.5mW 50V Thick Film Resistor ±100ppm/℃ ±1% -55℃~+155℃".
Built from LCSC's parameter table, in LCSC's order. It's for reading and searching ("1% 0603",
"X7R 50V"); the separate Tolerance / Voltage / Dielectric / Power fields the R/C pickers use stay as they are.
"""
from __future__ import annotations

import re

FIELD = "Specs"
# categories filled by default by `kpl specs` (ICs have long parameter tables that don't read well on one line)
DISCRETES = ("RES", "CAP", "IND", "FB", "DIO", "TVS", "LED", "BJT", "FET", "FUS", "OSC")
_SKIP_VALUES = {"-", "--", "n/a", "na", "null"}


def line(params: dict[str, str] | None) -> str:
    """One line of parameter values, in the supplier's order, each value once."""
    out: list[str] = []
    seen: set[str] = set()
    for v in (params or {}).values():
        v = re.sub(r"\s+", " ", str(v or "")).strip()
        if not v or v.lower() in _SKIP_VALUES or v.lower() in seen:
            continue
        seen.add(v.lower())
        out.append(v)
    return " ".join(out)


def from_lcsc(code: str | None) -> str:
    """Specs line for an LCSC part number ('' when LCSC doesn't know it or can't be reached)."""
    if not (code or "").strip():
        return ""
    from .suppliers.lcsc import LcscProvider
    try:
        det = LcscProvider().get(code)
    except Exception:  # noqa: BLE001 - offline or LCSC error: leave the field alone
        return ""
    return line(det.params) if det else ""


def plan(categories: tuple[str, ...] | None = DISCRETES, ipns: list[str] | None = None,
         overwrite: bool = False) -> list[dict]:
    """What `populate` would write: [{ipn, current, value, status}]."""
    from concurrent.futures import ThreadPoolExecutor
    from .library import get_library
    parts = [p for p in get_library().parts()
             if (ipns and p.ipn in ipns) or (not ipns and (categories is None or p.category in categories))]
    with ThreadPoolExecutor(6) as ex:
        values = list(ex.map(lambda p: from_lcsc(p.fields.get("LCSC")), parts))
    rows = []
    for p, v in zip(parts, values):
        cur = (p.fields.get(FIELD) or "").strip()
        if not p.fields.get("LCSC"):
            status = "no LCSC #"
        elif not v:
            status = "no data"
        elif cur == v:
            status = "same"
        elif cur and not overwrite:
            status = "kept"
        else:
            status = "update" if cur else "fill"
        rows.append({"ipn": p.ipn, "lib": p.lib, "current": cur, "value": v, "status": status})
    return rows


def _set_after(sl, ipn: str, value: str) -> None:
    """Set Specs; a new one goes right after Datasheet (where the field order puts it), not at the end."""
    from .kicad.symbols import property_node
    sym = sl.find(ipn)
    if sym is None:
        raise KeyError(ipn)
    props = list(sym.children("property"))
    if any(p.arg(0) == FIELD for p in props):
        sl.set_property(ipn, FIELD, value)
        return
    anchor = next((p for k in ("Datasheet", "Description", "Value") for p in props if p.arg(0) == k), None)
    if anchor is None:
        sl.set_property(ipn, FIELD, value)
    else:
        sl.doc.insert_after(anchor, property_node(FIELD, value, hide=True))


def populate(rows: list[dict]) -> int:
    """Write the fill/update rows, one save per symbol library file."""
    from .kicad.symbols import SymbolLib
    from .library import get_library
    lib = get_library()
    todo = [r for r in rows if r["status"] in ("fill", "update")]
    by_lib: dict[str, list[dict]] = {}
    for r in todo:
        by_lib.setdefault(r["lib"], []).append(r)
    with lib._lock:
        for name, rs in by_lib.items():
            sl = SymbolLib(lib.symbol_lib_path(name))
            for r in rs:
                _set_after(sl, r["ipn"], r["value"])
                sl.doc.commit()
            sl.save()
        lib.refresh(force=True)
    return len(todo)
