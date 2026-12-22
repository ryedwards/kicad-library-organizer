"""Duplicate detection and merge resolution.

Two IPNs are duplicates when they are the same orderable part: they share an LCSC, MPN, DigiKey
or Mouser number (strong), or have no MPN but the same category, Value and footprint (possible).

A merge keeps one IPN and builds it from the best pieces of all of them: each field, the symbol
and the footprint are chosen independently. The other IPNs are deleted and *retired* in
merges.yaml (in the library repo) so they are never reused, and where-used / re-link still resolve them.
Pairs the user says are different parts are recorded there too and never flagged again.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import yaml

from . import config, store

STRONG = ("LCSC", "MPN", "DigiKey_PN", "Mouser_PN")
SKIP_FIELDS = {"IPN", "Reference", "Footprint"}


# ------------------------------------------------------------------ merges.yaml
def _path() -> Path:
    return config.LIB_DIR / "merges.yaml"


def load() -> dict:
    p = _path()
    d = (yaml.safe_load(p.read_text(encoding="utf-8", newline="")) if p.exists() else None) or {}
    d.setdefault("retired", {})
    d.setdefault("distinct", [])
    return d


def _save(d: dict) -> None:
    head = ("# KiLO merge log, maintained by the app.\n"
            "# retired: IPNs merged into another part, or moved to another category (reason: recategorized).\n"
            "#   Never reused; old designs resolve to the part they became.\n"
            "# distinct: groups of IPNs confirmed to be different parts (not flagged as duplicates).\n")
    _path().write_text(head + yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")


def retired() -> dict[str, dict]:
    return load()["retired"]


def resolve(ipn: str) -> str:
    """Follow merges: a retired IPN -> the part that replaced it."""
    r, seen = retired(), set()
    while ipn in r and ipn not in seen:
        seen.add(ipn)
        ipn = r[ipn]["merged_into"]
    return ipn


def mark_distinct(ipns: list[str]) -> None:
    d = load()
    s = sorted(set(ipns))
    if s not in d["distinct"]:
        d["distinct"].append(s)
    _save(d)


# ------------------------------------------------------------------ detection
def _norm(v: str | None) -> str:
    v = (v or "").strip().upper()
    return "" if v in ("", "~", "-", "N/A", "NA") else re.sub(r"\s+", " ", v)


def duplicates(parts) -> list[dict]:
    """Groups of IPNs that look like the same part: {ipns, reasons, strength}."""
    parts = [p for p in parts if p.in_bom and p.category]
    distinct = [set(g) for g in load()["distinct"]]
    parent = {p.ipn: p.ipn for p in parts}
    reasons: dict[frozenset, set[str]] = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def link(a, b, why):
        if a == b or any({a, b} <= g for g in distinct):
            return
        parent[find(a)] = find(b)
        reasons.setdefault(frozenset((a, b)), set()).add(why)

    strong: set[frozenset] = set()
    for key in STRONG:
        seen: dict[str, str] = {}
        for p in parts:
            v = _norm(p.fields.get(key))
            if not v:
                continue
            if v in seen:
                link(p.ipn, seen[v], f"same {key} {p.fields[key].strip()}")
                strong.add(frozenset((p.ipn, seen[v])))
            else:
                seen[v] = p.ipn
    seen = {}
    for p in parts:
        if _norm(p.fields.get("MPN")) and _norm(p.fields.get("LCSC")):
            continue  # fully identified parts only match on numbers
        k = (p.category, _norm(p.fields.get("Value")), p.footprint_ref)
        if not k[1]:
            continue
        if k in seen:
            link(p.ipn, seen[k], "same Value and footprint")
        else:
            seen[k] = p.ipn
    groups: dict[str, list[str]] = {}
    for p in parts:
        groups.setdefault(find(p.ipn), []).append(p.ipn)
    out = []
    for ipns in groups.values():
        if len(ipns) < 2:
            continue
        ipns.sort()
        why = sorted({r for pair, rs in reasons.items() if pair <= set(ipns) for r in rs})
        is_strong = any(pair <= set(ipns) for pair in strong)
        out.append({"ipns": ipns, "reasons": why, "strength": "strong" if is_strong else "possible"})
    return sorted(out, key=lambda g: (g["strength"] != "strong", g["ipns"]))


# ------------------------------------------------------------------ planning
def _pin_check(pins: list[dict], pads: set[str]) -> dict:
    nums = {p["number"] for p in pins if p["number"]}
    return {"pins_without_pad": sorted(nums - pads), "pads_without_pin": sorted(pads - nums),
            "ok": not (nums - pads)}


def _fp_quality(lib, ref: str) -> dict:
    info = lib.footprints().get(ref)
    if not info:
        return {"ref": ref, "exists": False, "has_3d": False, "courtyard": False, "fab": False, "pads": []}
    has_3d = any(Path(config.expand_vars(m.path)).exists() for m in info.models)
    return {"ref": ref, "exists": True, "has_3d": has_3d, "courtyard": info.has_courtyard, "fab": info.has_fab,
            "pads": sorted(info.pad_numbers)}


def plan(ipns: list[str], keep: str | None = None) -> dict:
    from .library import get_library
    from .server import where_used
    lib = get_library()
    parts = [lib.part(i) for i in ipns]
    if any(p is None for p in parts) or len(parts) < 2:
        raise KeyError(", ".join(i for i, p in zip(ipns, parts) if p is None) or "need two parts")
    uses = {p.ipn: where_used(p.ipn) for p in parts}

    def rank(p):  # survivor: most used in designs, then healthiest, then oldest IPN
        return (-sum(len(u["refs"]) for u in uses[p.ipn]), -p.score, p.ipn)
    keep = keep if keep in ipns else min(parts, key=rank).ipn
    kp = next(p for p in parts if p.ipn == keep)
    order = [kp] + [p for p in parts if p.ipn != keep]

    # footprints: distinct refs, best first (pins match the keeper's symbol, 3D, courtyard, fab)
    fps = []
    for ref in dict.fromkeys(p.footprint_ref for p in order if p.footprint_ref):
        q = _fp_quality(lib, ref)
        q["used_by"] = [p.ipn for p in parts if p.footprint_ref == ref]
        q["also_used_by"] = [i for i in lib.where_footprint_used(ref) if i not in ipns]
        q["checks"] = {p.ipn: _pin_check(p.pins, set(q["pads"])) for p in parts}
        info = lib.footprints().get(ref)
        q["courtyard_ok"] = bool(info and info.courtyard_ok)
        fps.append(q)
    for q in fps:  # how the survivor's footprint gets a proper courtyard if it lacks one
        if not q["exists"] or (q["courtyard"] and q["courtyard_ok"]):
            q["courtyard_fix"] = None
            continue
        donor = _courtyard_donor(lib, q["ref"], [d["ref"] for d in fps if d["ref"] != q["ref"]])
        q["courtyard_fix"] = f"copy from {donor.split(':')[1]}" if donor else "generate"

    def fp_score(q, sym_ipn):
        return (q["exists"] * 16 + q["checks"][sym_ipn]["ok"] * 8 + q["has_3d"] * 4 + q["courtyard"] * 2 + q["fab"])

    # symbol + footprint together: the best pair, preferring the keeper's own pieces on ties
    best = max(((s.ipn, q["ref"]) for s in order for q in fps),
               key=lambda t: (fp_score(next(q for q in fps if q["ref"] == t[1]), t[0]),
                              t[0] == keep, t[1] == kp.footprint_ref), default=(keep, kp.footprint_ref))

    names = list(dict.fromkeys(k for p in order for k in p.fields if k not in SKIP_FIELDS))
    fields = []
    for n in names:
        vals = {p.ipn: p.fields.get(n, "") for p in parts}
        distinct_vals = {v.strip() for v in vals.values() if v.strip() and v.strip() != "~"}
        choice = next((p.ipn for p in order if p.fields.get(n, "").strip() not in ("", "~")), keep)
        fields.append({"name": n, "values": vals, "conflict": len(distinct_vals) > 1, "choice": choice})

    _supplier_evidence(fields, keep)
    # fields that describe the MPN follow whichever part's MPN wins
    by = {f["name"]: f for f in fields}
    src = by.get("MPN", {}).get("choice")
    if src and by["MPN"]["conflict"]:
        for n in ("Manufacturer", "Description", "Datasheet", "ki_keywords", "Package", "Lifecycle", "RoHS"):
            f = by.get(n)
            if f and f["conflict"] and "evidence" not in f and f["values"].get(src, "").strip():
                f["choice"] = src
                f["follows"] = "MPN"
    return {
        "ipns": [p.ipn for p in order],
        "keep": keep,
        "parts": [{"ipn": p.ipn, "lib": p.lib, "score": p.score, "pins": len([x for x in p.pins if x["number"]]),
                   "footprint_ref": p.footprint_ref, "where_used": uses[p.ipn],
                   "issues": [i["message"] for i in p.issues if i["severity"] == "error"]} for p in order],
        "fields": fields,
        "symbol": best[0],
        "footprint": best[1],
        "footprints": fps,
        "reasons": next((g["reasons"] for g in duplicates(lib.parts()) if set(ipns) <= set(g["ipns"])), []),
    }


def _supplier_evidence(fields: list[dict], keep: str) -> None:
    """When MPN/Manufacturer conflict but the parts share an LCSC number, ask LCSC what that part really is
    and default to the value that agrees with it."""
    by = {f["name"]: f for f in fields}
    lcsc = {v.strip() for v in by.get("LCSC", {}).get("values", {}).values() if v.strip()}
    if len(lcsc) != 1 or not any(by.get(n, {}).get("conflict") for n in ("MPN", "Manufacturer")):
        return
    from .autopick import _live
    live = _live(lcsc.pop())
    if not live:
        return
    truth = {"MPN": live.mpn, "Manufacturer": live.manufacturer}
    for n, t in truth.items():
        f = by.get(n)
        if not f or not f["conflict"] or not t:
            continue
        f["evidence"] = f"LCSC {live.pn} is {t}"
        f["truth"] = t
        match = [i for i, v in f["values"].items() if _norm(v) == _norm(t)]
        if match:
            f["choice"] = keep if keep in match else match[0]


def _courtyard_donor(lib, ref: str, others: list[str]) -> str | None:
    """Another candidate footprint with identical pad positions and a good courtyard to copy."""
    from . import courtyard
    from .kicad.sexpr import Doc
    path = lib.footprint_path(ref)
    if not path:
        return None
    me = Doc(path.read_text(encoding="utf-8", newline="")).top
    for o in others:
        op, oi = lib.footprint_path(o), lib.footprints().get(o)
        if op and oi and oi.has_courtyard and oi.courtyard_ok and courtyard.same_pads(me, Doc(op.read_text(encoding="utf-8", newline="")).top):
            return o
    return None


def _fix_courtyard(lib, ref: str, others: list[str]) -> str | None:
    from . import courtyard
    path = lib.footprint_path(ref)
    info = lib.footprints().get(ref)
    if not path or not info or (info.has_courtyard and info.courtyard_ok):
        return None
    donor = _courtyard_donor(lib, ref, others)
    text = path.read_text(encoding="utf-8", newline="")
    if donor and not info.has_courtyard:
        out, ok = courtyard.copy_from(text, lib.footprint_path(donor).read_text(encoding="utf-8", newline=""))
        if ok:
            path.write_text(out, encoding="utf-8", newline="")
            return f"courtyard copied from {donor}"
    out, what, _ = courtyard.fix(text)
    if what:
        path.write_text(out, encoding="utf-8", newline="")
        return f"courtyard {what}"
    return None


# ------------------------------------------------------------------ apply
def _alts(fields: dict, mpns: list[tuple[str, str]]) -> dict:
    """Record other MPNs as approved alternates in the next free AltN slots, and drop Alts that repeat the MPN."""
    alt = re.compile(r"Alt(\d+)_MPN")
    for k in [k for k in fields if alt.fullmatch(k)]:
        if _norm(fields[k]) and _norm(fields[k]) == _norm(fields.get("MPN")):
            n = alt.fullmatch(k).group(1)
            fields[k] = fields[f"Alt{n}_Manufacturer"] = ""
    have = {_norm(fields.get("MPN"))} | {_norm(v) for k, v in fields.items() if re.fullmatch(r"Alt\d+_MPN", k)}
    n = 1
    for mpn, mfr in mpns:
        if not _norm(mpn) or _norm(mpn) in have:
            continue
        while fields.get(f"Alt{n}_MPN", "").strip():
            n += 1
        fields[f"Alt{n}_MPN"], fields[f"Alt{n}_Manufacturer"] = mpn, mfr
        have.add(_norm(mpn))
    return fields


def apply(ipns: list[str], keep: str, choices: dict[str, str] | None = None, values: dict[str, str] | None = None,
          symbol: str | None = None, footprint: str | None = None, add_alts: bool = True,
          remove_orphans: bool = True) -> dict:
    """Merge `ipns` into `keep`.

    choices: field -> IPN whose value wins (default: plan's choice); values: field -> literal override.
    symbol: IPN whose symbol graphic/pins to use; footprint: footprint ref to use.
    """
    from .kicad.symbols import SymbolLib
    from .library import get_library
    lib = get_library()
    pl = plan(ipns, keep)
    parts = {i: lib.part(i) for i in ipns}
    drop = [i for i in ipns if i != keep]
    symbol = symbol or pl["symbol"]
    footprint = footprint if footprint is not None else pl["footprint"]

    final: dict[str, str] = {}
    for f in pl["fields"]:
        src = (choices or {}).get(f["name"], f["choice"])
        final[f["name"]] = f["values"].get(src, "")
    final.update(values or {})
    final["Footprint"] = footprint
    mpn_f = next((f for f in pl["fields"] if f["name"] == "MPN"), {})
    losers = [(parts[i].fields.get("MPN", ""), parts[i].fields.get("Manufacturer", "")) for i in ipns]
    if mpn_f.get("truth"):  # the supplier said what this part is: an MPN that contradicts it is a mistake, not an alternate
        losers = [m for m in losers if _norm(m[0]) == _norm(mpn_f["truth"])]
    final = _alts(final, losers if add_alts else [])
    old_fps = {p.footprint_ref for p in parts.values() if p.footprint_ref}

    with lib._lock:
        if symbol != keep:
            text = SymbolLib(lib.symbol_lib_path(parts[symbol].lib)).symbol_text(symbol)
            lib.replace_symbol(keep, text, symbol, keep_fields=False)
            sl = SymbolLib(lib.symbol_lib_path(parts[keep].lib))
            sl.set_properties(keep, {"IPN": keep})
            sl.save()
        # drop props the survivor no longer has, then write the chosen values
        cur = lib.part(keep).fields
        lib.update_fields(keep, {k: None for k in cur if k not in final and k not in SKIP_FIELDS and k != "Value"} | final)
        for d in drop:
            lib.delete_part(d)
        _move_inbox(drop, keep)
        log = load()
        today = dt.date.today().isoformat()
        for d in drop:
            log["retired"][d] = {"merged_into": keep, "date": today,
                                 "mpn": parts[d].fields.get("MPN", ""), "footprint": parts[d].footprint_ref}
        for k, v in log["retired"].items():  # chains: anything merged into a dropped IPN now points at keep
            if v["merged_into"] in drop:
                v["merged_into"] = keep
        _save(log)
        cy_note = _fix_courtyard(lib, footprint, sorted(old_fps - {footprint}))
        removed = _remove_orphans(lib, old_fps - {footprint}) if remove_orphans else []
    from . import tidy
    tidy.tidy(apply=True)
    lib.refresh(force=True)
    return {"keep": keep, "retired": drop, "symbol_from": symbol, "footprint": footprint, "removed": removed,
            "courtyard": cy_note}


def _move_inbox(drop: list[str], keep: str) -> None:
    for g in store.inbox_list():
        if g.get("accepted_ipn") in drop or g.get("existing_ipn") in drop:
            status = g.pop("status")
            g.pop("accepted_ipn", None)
            g["existing_ipn"] = keep
            store.inbox_put(g.pop("id"), g, "in_library" if status in ("accepted", "in_library") else status)


def _remove_orphans(lib, refs: set[str]) -> list[str]:
    """Delete footprints no part uses any more, and 3D models no remaining footprint uses."""
    lib.refresh(force=True)
    removed = []
    used_refs = {p.footprint_ref for p in lib.parts()}
    models_before = {}
    for ref in refs:
        if ref in used_refs:
            continue
        path = lib.footprint_path(ref)
        info = lib.footprints().get(ref)
        if not path or not path.exists():
            continue
        models_before[ref] = [config.expand_vars(m.path) for m in (info.models if info else [])]
        path.unlink()
        removed.append(path.relative_to(config.LIB_DIR).as_posix())
    lib.refresh(force=True)
    still = {Path(config.expand_vars(m.path)).resolve() for i in lib.footprints().values() for m in i.models}
    for paths in models_before.values():
        for mp in paths:
            p = Path(mp)
            if p.exists() and p.resolve() not in still and config.LIB_DIR in p.resolve().parents:
                p.unlink()
                removed.append(p.resolve().relative_to(config.LIB_DIR.resolve()).as_posix())
    return removed
