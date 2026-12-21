"""Browse KiCad's own (stock) symbol/footprint libraries and suggest the best stock
match for a part - KiLO's "KiCad first" policy: a stock symbol/footprint is used
whenever a good one exists; vendor/EDA CAD is the fallback.

Stock content is always *copied* into KiLO (see cad_sources.stock), never referenced.
"""
from __future__ import annotations

import fnmatch
import re
from functools import lru_cache
from pathlib import Path

from . import config
from .cad_sources import stock
from .kicad.footprints import footprint_info
from .kicad.sexpr import Doc
from .kicad.symbols import SymbolLib, symbol_info


# ---------------------------------------------------------------------------
# Library listing
# ---------------------------------------------------------------------------
def symbol_libs() -> list[dict]:
    counts: dict[str, int] = {}
    for lib, _, _ in stock.symbol_index():
        counts[lib] = counts.get(lib, 0) + 1
    return [{"lib": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: kv[0].lower())]


def footprint_libs() -> list[dict]:
    counts: dict[str, int] = {}
    for lib, _ in stock.footprint_index():
        counts[lib] = counts.get(lib, 0) + 1
    return [{"lib": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: kv[0].lower())]


def _terms(q: str) -> list[str]:
    return [t for t in re.split(r"\s+", (q or "").lower().strip()) if t]


def list_symbols(lib: str | None = None, q: str = "", limit: int = 400) -> list[dict]:
    terms = _terms(q)
    out = []
    for l, name, descr in stock.symbol_index():
        if lib and l != lib:
            continue
        if terms:
            hay = f"{l}:{name} {descr}".lower()
            if not all(t in hay for t in terms):
                continue
        out.append({"lib": l, "name": name, "ref": f"{l}:{name}", "description": descr})
        if len(out) >= limit:
            break
    return out


def list_footprints(lib: str | None = None, q: str = "", limit: int = 400) -> list[dict]:
    terms = _terms(q)
    out = []
    for l, name in stock.footprint_index():
        if lib and l != lib:
            continue
        if terms:
            hay = f"{l}:{name}".lower()
            if not all(t in hay for t in terms):
                continue
        out.append({"lib": l, "name": name, "ref": f"{l}:{name}"})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Details
# ---------------------------------------------------------------------------
@lru_cache(maxsize=64)
def _symlib(lib: str) -> SymbolLib:
    return SymbolLib(stock.share() / "symbols" / f"{lib}.kicad_sym")


@lru_cache(maxsize=4096)
def symbol_details(lib: str, name: str) -> dict:
    text = stock.symbol_text(lib, name)
    info = symbol_info(Doc(text).top)
    p = info.properties
    pins = [{"number": x.number, "name": x.name, "etype": x.etype, "unit": x.unit, "hidden": x.hidden} for x in info.pins]
    return {
        "lib": lib, "name": name, "ref": f"{lib}:{name}",
        "description": p.get("Description", ""), "keywords": p.get("ki_keywords", ""),
        "datasheet": p.get("Datasheet", "") if p.get("Datasheet", "") not in ("~", "") else "",
        "reference": p.get("Reference", ""), "footprint": p.get("Footprint", ""),
        "fp_filters": p.get("ki_fp_filters", "").split(), "units": info.units,
        "pins": pins, "pin_numbers": sorted({x["number"] for x in pins}, key=_natkey),
    }


@lru_cache(maxsize=4096)
def footprint_details(lib: str, name: str) -> dict:
    fi = footprint_info(Doc(stock.footprint_text(lib, name)).top)
    models = []
    for m in fi.models:
        src = Path(config.expand_vars(m.path))
        models.append({"path": m.path, "exists": src.with_suffix(".step").exists() or src.exists()})
    return {
        "lib": lib, "name": name, "ref": f"{lib}:{name}", "description": fi.descr, "tags": fi.tags,
        "pad_numbers": sorted(fi.pad_numbers, key=_natkey), "pads": len(fi.pads),
        "smd": "smd" in fi.attr, "models": models, "has_3d": any(m["exists"] for m in models),
    }


def _natkey(s: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s or "")]


# ---------------------------------------------------------------------------
# Pin <-> pad compatibility
# ---------------------------------------------------------------------------
def pin_check(pin_numbers: set[str] | list[str], pad_numbers: set[str] | list[str]) -> dict:
    pins, pads = set(pin_numbers), set(pad_numbers)
    missing = sorted(pins - pads, key=_natkey)          # symbol pins with no pad -> broken part
    unconnected = sorted(pads - pins, key=_natkey)      # pads with no pin -> usually EP/tab/mounting
    return {"ok": not missing, "missing_pads": missing, "unconnected_pads": unconnected,
            "exact": not missing and not unconnected}


def symbol_pin_numbers(symbol_text: str) -> set[str]:
    return {p.number for p in symbol_info(Doc(symbol_text).top).pins}


# ---------------------------------------------------------------------------
# Category defaults (kpl.yaml: categories[].symbol)
# ---------------------------------------------------------------------------
def category_default_symbol(prefix: str) -> tuple[str, str] | None:
    c = config.category_by_prefix(prefix) or {}
    ref = c.get("symbol")
    if not ref or ":" not in ref:
        return None
    lib, name = ref.split(":", 1)
    return lib, name


def set_category_default_symbol(prefix: str, ref: str | None) -> None:
    """Edit kpl.yaml in place (keeps comments/formatting): set or clear `symbol:` for a category."""
    path = config.LIB_DIR / "kpl.yaml"
    text = path.read_text(encoding="utf-8")
    rx = re.compile(r"^(\s*- \{prefix: " + re.escape(prefix) + r",[^\n]*?)(,\s*symbol: [^,}]+)?(\s*\})", re.M)
    m = rx.search(text)
    if not m:
        raise KeyError(prefix)
    new = m.group(1) + (f", symbol: {ref}" if ref else "") + m.group(3)
    path.write_text(text[:m.start()] + new + text[m.end():], encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# Symbol suggestions
# ---------------------------------------------------------------------------
def _norm_pn(s: str) -> str:
    return re.sub(r"[\s/_]+", "-", (s or "").upper().strip())


@lru_cache
def _mpn_patterns() -> list[tuple[re.Pattern, str, str, int]]:
    """Regexes for stock symbol names that look like part numbers ('x' = wildcard, as KiCad uses)."""
    out = []
    for lib, name, _ in stock.symbol_index():
        if len(name) < 4 or not re.search(r"\d", name) or lib in ("Device", "power", "Connector", "Connector_Generic"):
            continue
        rx = ""
        for ch in name:
            if ch == "x":
                rx += "."
            elif ch in "-_/":
                rx += "[-]?"
            else:
                rx += re.escape(ch.upper())
        out.append((re.compile(rx), lib, name, len(name)))
    return out


def mpn_symbol_matches(mpn: str, limit: int = 6) -> list[dict]:
    """Stock symbols named after this MPN (longest/most specific first)."""
    n = _norm_pn(mpn)
    if len(n) < 4:
        return []
    hits = []
    for rx, lib, name, ln in _mpn_patterns():
        if rx.match(n):
            hits.append((ln, lib, name))
    hits.sort(key=lambda h: -h[0])
    return [{"lib": l, "name": nm, "ref": f"{l}:{nm}"} for _, l, nm in hits[:limit]]


def is_stock_symbol(lib_id: str) -> bool:
    if ":" not in (lib_id or ""):
        return False
    lib, name = lib_id.split(":", 1)
    return any(l == lib and n == name for l, n, _ in stock.symbol_index())


def suggest_symbols(category: str | None, mpn: str = "", value: str = "", lib_id: str = "",
                    pad_numbers: set[str] | None = None, limit: int = 10) -> list[dict]:
    """Ranked stock symbol suggestions with reasons and pin/pad checks."""
    out: list[dict] = []
    seen = set()

    def add(lib: str, name: str, why: str):
        ref = f"{lib}:{name}"
        if ref in seen:
            return
        try:
            d = symbol_details(lib, name)
        except Exception:  # noqa: BLE001
            return
        seen.add(ref)
        item = {"lib": lib, "name": name, "ref": ref, "why": why, "description": d["description"],
                "pins": len(d["pin_numbers"])}
        if pad_numbers:
            item["check"] = pin_check(d["pin_numbers"], pad_numbers)
        out.append(item)

    if lib_id and is_stock_symbol(lib_id):
        add(*lib_id.split(":", 1), "used in your design")
    for key in (mpn, value):
        for m in mpn_symbol_matches(key or ""):
            add(m["lib"], m["name"], f"named for {key}")
    d = category_default_symbol(category) if category else None
    if d:
        add(d[0], d[1], f"{category} default")
    # rank: pin-compatible first, keep reason order otherwise
    out.sort(key=lambda x: 0 if x.get("check", {"ok": True})["ok"] else 1)
    return out[:limit]


# ---------------------------------------------------------------------------
# Footprint suggestions
# ---------------------------------------------------------------------------
def _filter_matches(filters: list[str], limit: int = 40) -> list[tuple[str, str]]:
    if not filters:
        return []
    out = []
    for lib, name in stock.footprint_index():
        if any(fnmatch.fnmatchcase(name, f) or fnmatch.fnmatchcase(f"{lib}:{name}", f) for f in filters):
            out.append((lib, name))
            if len(out) >= limit:
                break
    return out


def suggest_footprints(category: str | None, package: str = "", pin_numbers: set[str] | None = None,
                       fp_filters: list[str] | None = None, current_text: str | None = None,
                       current_ref: str = "", limit: int = 12) -> list[dict]:
    """Ranked stock footprints: same name as current, package recognition, symbol fp-filters.
    Each candidate is checked against the symbol pins and (if given) the current footprint's land pattern."""
    cands: list[tuple[str, str, str]] = []
    if current_ref and ":" in current_ref:
        cl, cn = current_ref.split(":", 1)
        if (cl, cn) in set(stock.footprint_index()):
            cands.append((cl, cn, "same as current"))
        else:
            for l, n in stock.footprint_index():
                if n == cn:
                    cands.append((l, n, "same name as current"))
    n_pins = len(pin_numbers) if pin_numbers else None
    pkgs = [x for x in (package or "").split("|") if x]
    if current_ref:
        pkgs.append(current_ref.split(":")[-1])
    for pkg in pkgs:
        for s in stock.suggest_footprints(pkg, category, n_pins):
            cands.append((s["lib"], s["name"], s.get("why") or f"package {pkg}"))
    for l, n in _filter_matches(fp_filters or []):
        cands.append((l, n, "symbol footprint filter"))
    votes: dict[str, list[str]] = {}
    for lib, name, why in cands:
        votes.setdefault(f"{lib}:{name}", []).append(why)
    out, seen = [], set()
    for lib, name, why in cands:
        ref = f"{lib}:{name}"
        if ref in seen:
            continue
        seen.add(ref)
        why = " + ".join(dict.fromkeys(votes[ref]))
        try:
            d = footprint_details(lib, name)
        except Exception:  # noqa: BLE001
            continue
        item = {"lib": lib, "name": name, "ref": ref, "why": why, "pads": len(d["pad_numbers"]), "has_3d": d["has_3d"]}
        if pin_numbers:
            item["check"] = pin_check(pin_numbers, d["pad_numbers"])
            if not item["check"]["ok"]:
                continue
        if current_text:
            try:
                item["compare"] = stock.compare_layouts(current_text, stock.footprint_text(lib, name))
            except Exception:  # noqa: BLE001
                pass
        out.append(item)

    def rank(x):
        cmp = x.get("compare") or {}
        return (0 if x["why"].startswith("same") else 1, 0 if cmp.get("match") else 1,
                0 if x.get("check", {}).get("exact", True) else 1, -len(votes[x["ref"]]),
                cmp.get("max_pos_err") if cmp.get("max_pos_err") is not None else 99)
    out.sort(key=rank)
    return out[:limit]
