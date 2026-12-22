"""Move a part to another category: MSC-00001 (Miscellaneous) -> MCU-00006 (Microcontrollers).

The category is the IPN prefix, so moving a part means a new IPN in the new category's symbol library.
The old IPN is retired in merges.yaml ("recategorized"), like a merge: it's never handed out again, and
designs that use it resolve to the new IPN (Projects -> Re-link updates their schematics).
"""
from __future__ import annotations

import datetime as dt

from . import config


def suggest(part) -> str | None:
    """A better category for the part, judged from its description/value (None if no clear guess)."""
    from .suppliers.lcsc import catalog_to_prefix
    g = catalog_to_prefix(part.fields.get("Description", ""), part.fields.get("Value", ""))
    known = {c["prefix"] for c in config.categories()}
    return g if g in known and g != part.category else None


def apply(ipn: str, prefix: str) -> str:
    """Move `ipn` to category `prefix`. Returns the new IPN."""
    from . import kicad_setup, merge
    from .kicad.symbols import SymbolLib
    from .library import get_library
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise KeyError(ipn)
    cat = config.category_by_prefix(prefix)
    if not cat:
        raise ValueError(f"unknown category {prefix}")
    if prefix == p.category:
        raise ValueError(f"{ipn} is already in {cat['name']}")
    with lib._lock:
        text = SymbolLib(lib.symbol_lib_path(p.lib)).symbol_text(ipn)
        fields = {k: v for k, v in p.fields.items() if k not in ("Reference", "IPN")}
        new = lib.create_part(prefix, text, ipn, fields)
        lib.delete_part(ipn)
        log = merge.load()
        log["retired"][ipn] = {"merged_into": new, "date": dt.date.today().isoformat(), "reason": "recategorized",
                               "mpn": p.fields.get("MPN", ""), "footprint": p.footprint_ref}
        for v in log["retired"].values():  # anything that pointed at the old IPN follows it
            if v["merged_into"] == ipn:
                v["merged_into"] = new
        merge._save(log)
        merge._move_inbox([ipn], new)
    try:
        kicad_setup.sync()  # a new category library file shows up in KiCad
    except Exception:  # noqa: BLE001 - KiCad not connected: nothing to update
        pass
    lib.refresh(force=True)
    return new
