"""Bring every part's fields to the KiLO standard.

- every schema field present (empty slot if unknown) -> DigiKey_PN / Mouser_PN / LCSC always exist
- legacy names folded into the standard ones (LCSC Part -> LCSC, Digi-Key_PN -> DigiKey_PN...)
- vendor / simulation noise removed (Sim.*, uuid, Mouser Price/Stock, KLC notes...)
- one consistent field order
"""
from __future__ import annotations

import re

from . import config
from .fields import canonical, clean_text, is_junk
from .kicad.symbols import SymbolLib, property_node

HEAD = ["Reference", "Value", "Footprint", "Datasheet", "Description"]
TAIL = ["ki_keywords", "ki_fp_filters"]
AFTER_SCHEMA = ["Prev_MPN"]
SUPPLIER_ALIASES = {"DigiKey_PN", "Mouser_PN", "LCSC"}


def field_order(names: list[str]) -> list[str]:
    schema = [f["name"] for f in config.field_schema()]
    first = HEAD + [n for n in schema if n not in HEAD]
    # Alt2_MPN, Alt2_Manufacturer, Alt3_... right after Alt1
    alts = sorted((n for n in names if re.fullmatch(r"Alt\d+_(MPN|Manufacturer)", n) and n not in first),
                  key=lambda n: (int(re.search(r"\d+", n).group(0)), n.endswith("Manufacturer")))
    i = first.index("Alt1_Manufacturer") + 1 if "Alt1_Manufacturer" in first else len(first)
    first = first[:i] + alts + first[i:] + AFTER_SCHEMA
    rest = [n for n in names if n not in first and n not in TAIL]
    return [n for n in first if n in names] + rest + [n for n in TAIL if n in names]


def plan_symbol(props: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Return (new ordered props, notes). Pure function: easy to test."""
    notes: list[str] = []
    out: dict[str, str] = {}
    aliases: list[tuple[str, str, str]] = []
    for k, v in props.items():
        c = canonical(k)
        if c and c != k:
            aliases.append((k, c, v))
        elif is_junk(k):
            notes.append(f"drop {k}")
        else:
            out[k] = v
    # An MPN alias that disagrees with MPN is another variant: its supplier numbers can't be trusted either.
    foreign = any(c == "MPN" and out.get("MPN") and clean_text(v).upper() != out["MPN"].upper()
                  for _, c, v in aliases)
    for k, c, v in aliases:
        v = clean_text(v)
        cur = (out.get(c) or "").strip()
        if c == "Datasheet" and cur in ("~",):
            cur = ""
        if not v or v == "~":
            notes.append(f"drop empty {k}")
        elif foreign and (c == "MPN" or c in SUPPLIER_ALIASES):
            notes.append(f"drop {k}={v!r} (belongs to a different variant than MPN {out.get('MPN')})")
        elif not cur:
            out[c] = v
            notes.append(f"{k} -> {c} = {v!r}")
        elif cur.upper() == v.upper():
            notes.append(f"drop duplicate {k}")
        else:
            notes.append(f"drop {k}={v!r} (keeping {c}={cur!r})")
    for f in config.field_schema():
        if f["name"] not in out:
            out[f["name"]] = ""
    order = field_order(list(out))
    return {k: out[k] for k in order}, notes


def tidy(apply: bool = False) -> dict:
    from .library import get_library
    lib = get_library()
    parts = lib.parts()
    by_lib: dict[str, list[str]] = {}
    for p in parts:
        by_lib.setdefault(p.lib, []).append(p.ipn)
    report: dict[str, list[str]] = {}
    changed = 0
    for libname, ipns in by_lib.items():
        sl = SymbolLib(lib.symbol_lib_path(libname))
        for ipn in ipns:
            sym = sl.find(ipn)
            if sym is None:
                continue
            nodes = list(sym.children("property"))
            props = {n.arg(0): n.arg(1) or "" for n in nodes}
            new, notes = plan_symbol(props)
            added = [k for k in new if k not in props]
            if added:
                notes.append("add empty " + ", ".join(added))
            if list(new) == list(props) and all(new[k] == props[k] for k in new):
                continue
            changed += 1
            report[ipn] = notes or ["reorder"]
            if not apply:
                continue
            node_by = {n.arg(0): n for n in nodes}
            ind = sl.doc.indent_of(nodes[0])
            texts = []
            for k, v in new.items():
                n = node_by.get(k)
                if n is not None and (n.arg(1) or "") == v:
                    texts.append(sl.doc.slice(n))
                else:
                    t = property_node(k, v).split("\n")
                    texts.append("\n".join([t[0]] + [ind + ln for ln in t[1:]]))
            sl.doc.replace(nodes[0], ("\n" + ind).join(texts))
            for n in nodes[1:]:
                sl.doc.delete(n)
        if apply:
            sl.save()
    if apply:
        lib.refresh(force=True)
    return {"parts": len(parts), "changed": changed, "report": report}
