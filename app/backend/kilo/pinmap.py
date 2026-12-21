"""Symbol pin <-> footprint pad map: show what connects, suggest fixes, renumber symbol pins.

KiCad connects a symbol pin to every pad with the same *number*. A pin whose number has no
pad is a net that never reaches copper; a pad with no pin is left floating. KiLO parts are
atomic (one symbol per IPN), so the safe fix is renumbering the symbol pin: the footprint
may be shared by other parts.
"""
from __future__ import annotations

import re
from collections import Counter

from .kicad.symbols import SymbolLib

# Pin names that mean "the metal case / shield / exposed pad" and the pad numbers they usually get.
_SHIELD = re.compile(r"^(SH|SHIELD|SHELL|S|MH|MP|CASE|GND_?SHIELD|CHASSIS)\d*$", re.I)
_EPAD = re.compile(r"^(EP|EPAD|PAD|TAB|THERMAL|PGND_?PAD|GND_?PAD|E?PAD_?GND)\d*$", re.I)


def _norm(s: str) -> str:
    """'01' -> '1', 'a1' -> 'A1'."""
    s = s.strip().upper()
    return re.sub(r"(?<![0-9])0+(?=\d)", "", s)


def _alpha(s: str) -> str:
    return re.sub(r"[^A-Z]", "", s.upper())


def _guess(pin: dict, pads: list[str], pin_count: int) -> tuple[str | None, str]:
    """Best pad for an unmatched pin, with a reason."""
    num, name = pin["number"], pin["name"]
    by_norm = {_norm(p): p for p in pads}
    if _norm(num) in by_norm:
        return by_norm[_norm(num)], "same number, different spelling"
    if name and _norm(name) in by_norm:
        return by_norm[_norm(name)], f"pad named like the pin ({name})"
    if _SHIELD.match(name or "") or _SHIELD.match(num):
        for p in pads:
            if _SHIELD.match(p):
                return p, "shield pin -> shield pad"
    if _EPAD.match(name or "") or _EPAD.match(num):
        for p in pads:
            if _EPAD.match(p) or p == str(pin_count + 1) or p == "0":
                return p, "exposed-pad pin -> exposed pad"
    letters = _alpha(num)
    if letters:
        same = [p for p in pads if _alpha(p) and (_alpha(p)[0] == letters[0])]
        if len(same) == 1:
            return same[0], f"only unmatched pad starting with {letters[0]}"
    if len(pads) == 1:
        return pads[0], "only unmatched pad"
    return None, ""


def pinmap(part) -> dict:
    pins = [p for p in part.pins if p["number"]]
    fp = part.footprint
    pad_counts: Counter = Counter()
    if fp:
        from .library import get_library
        info = get_library().footprints().get(part.footprint_ref)
        if info:
            pad_counts = Counter(p.number for p in info.pads if p.number and p.kind != "np_thru_hole")
    pin_nums = {p["number"] for p in pins}
    rows = []
    for p in sorted(pins, key=lambda x: _key(x["number"])):
        rows.append({"pin": p["number"], "name": p["name"], "type": p["etype"],
                     "pads": pad_counts.get(p["number"], 0)})
    loose_pads = sorted((n for n in pad_counts if n not in pin_nums), key=_key)
    unmatched = [r for r in rows if not r["pads"]]
    suggestions = []
    left = list(loose_pads)
    for r in unmatched:
        pad, why = _guess({"number": r["pin"], "name": r["name"]}, left, len(pin_nums))
        if pad:
            suggestions.append({"pin": r["pin"], "name": r["name"], "pad": pad, "pad_count": pad_counts[pad],
                                "reason": why})
            left.remove(pad)
    return {
        "footprint": part.footprint_ref,
        "rows": rows,
        "loose_pads": [{"pad": n, "count": pad_counts[n]} for n in loose_pads],
        "suggestions": suggestions,
        "shared_with": _shared(part),
    }


def _shared(part) -> list[str]:
    from .library import get_library
    return [i for i in get_library().where_footprint_used(part.footprint_ref) if i != part.ipn] if part.footprint_ref else []


def _key(s: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def renumber(ipn: str, renames: dict[str, str]) -> int:
    """Renumber symbol pins in place {old: new}. Returns pins changed."""
    from .library import get_library
    lib = get_library()
    part = lib.part(ipn)
    if not part:
        raise KeyError(ipn)
    renames = {k: v.strip() for k, v in renames.items() if v and v.strip() and v.strip() != k}
    if not renames:
        return 0
    existing = {p["number"] for p in part.pins}
    clash = [v for k, v in renames.items() if v in existing and v not in renames]
    if clash:
        raise ValueError(f"Pin number(s) already used on the symbol: {', '.join(clash)}")
    with lib._lock:
        slib = SymbolLib(lib.symbol_lib_path(part.lib))
        sym = slib.find(ipn)
        if sym is None:
            raise KeyError(ipn)
        if sym.child("extends") is not None:
            raise ValueError("Symbol extends another symbol; flatten it first")
        n = 0
        for sub in sym.children("symbol"):
            for pin in sub.children("pin"):
                num = pin.child("number")
                old = num.arg(0, "") if num else ""
                if old in renames:
                    slib.doc.set_atom(num.atom_item(0), renames[old], quoted=True)
                    n += 1
        slib.doc.commit()
        slib.save()
        lib.refresh(force=True)
    return n
