"""Project audit, BOM, JLC exports, and safe re-linking to KiLO parts."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from . import config, suppliers
from .fields import normalize
from .kicad.sexpr import Doc, reindent
from .kicad.symbols import SymbolLib, symbol_info
from .library import IPN_RE, get_library
from .projects import Project, find_projects, instances, read_schematic


def project_by_name(name: str, root=None) -> Project:
    for p in find_projects(root):
        if p.name == name or str(p.pro) == name:
            return p
    raise KeyError(name)


def audit(project: Project) -> dict:
    """Which instances are KiLO parts, which could be matched, which are orphans."""
    lib = get_library()
    parts = {p.ipn: p for p in lib.parts()}
    by_mpn = {p.fields.get("MPN", "").replace(" ", "").upper(): p for p in parts.values() if p.fields.get("MPN")}
    by_lcsc = {p.fields.get("LCSC"): p for p in parts.values() if p.fields.get("LCSC")}
    insts, libsyms = instances(project)
    rows = []
    for i in insts:
        libname, _, name = i.lib_id.partition(":")
        f = normalize(i.fields)
        status = "orphan"
        match = None
        if libname.startswith(config.LIB_PREFIX) and name in parts:
            status, match = "kpl", parts[name]
        elif libname.startswith(config.LIB_PREFIX) and merge.resolve(name) in parts:
            status, match = "matchable", parts[merge.resolve(name)]  # merged away: re-link to the survivor
        else:
            m = by_mpn.get((f.get("MPN") or "").replace(" ", "").upper()) or by_lcsc.get(f.get("LCSC") or "~")
            if m:
                status, match = "matchable", m
        rows.append({"ref": i.ref, "lib_id": i.lib_id, "value": i.value, "footprint": i.footprint,
                     "mpn": f.get("MPN", ""), "lcsc": f.get("LCSC", ""), "status": status, "dnp": i.dnp,
                     "ipn": match.ipn if match else None, "sheet": i.sheet})
    rows.sort(key=lambda r: _refkey(r["ref"]))
    n = len(rows) or 1
    return {"project": project.name, "dir": str(project.dir), "rows": rows,
            "kpl": sum(r["status"] == "kpl" for r in rows), "matchable": sum(r["status"] == "matchable" for r in rows),
            "orphan": sum(r["status"] == "orphan" for r in rows),
            "compliance": round(100 * sum(r["status"] == "kpl" for r in rows) / n)}


def _refkey(r: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", r)]


def bom(project: Project, qty: int = 1, live: bool = False) -> dict:
    lib = get_library()
    parts = {p.ipn: p for p in lib.parts()}
    insts, _ = instances(project)
    lines: dict[str, dict] = {}
    for i in insts:
        if i.dnp or not i.in_bom:
            continue
        name = i.lib_id.partition(":")[2]
        f = normalize(i.fields)
        if name in parts:
            p = parts[name]
            key = p.ipn
            pf = p.fields
        else:
            key = f"{i.lib_id}|{i.value}|{i.footprint}|{f.get('MPN', '')}"
            pf = f
        ln = lines.setdefault(key, {"ipn": name if name in parts else None, "refs": [], "value": i.value,
                                    "footprint": i.footprint, "mpn": pf.get("MPN", ""),
                                    "manufacturer": pf.get("Manufacturer", ""), "lcsc": pf.get("LCSC", ""),
                                    "jlc_type": pf.get("JLC_Type", ""), "digikey": pf.get("DigiKey_PN", ""),
                                    "mouser": pf.get("Mouser_PN", ""), "description": pf.get("Description", "")})
        ln["refs"].append(i.ref)
    out = []
    total = 0.0
    for ln in lines.values():
        ln["refs"].sort(key=_refkey)
        ln["qty"] = len(ln["refs"])
        ln["order_qty"] = ln["qty"] * qty
        if live:
            data = suppliers.lookup_part({"LCSC": ln["lcsc"], "DigiKey_PN": ln["digikey"], "Mouser_PN": ln["mouser"],
                                          "MPN": ln["mpn"]})
            offers = []
            for prov, sp in data["results"].items():
                pbs = sorted(sp["price_breaks"], key=lambda b: b["qty"])
                unit = None
                for b in pbs:
                    if b["qty"] <= ln["order_qty"]:
                        unit = b["price"]
                if unit is None and pbs:
                    unit = pbs[0]["price"]
                offers.append({"provider": prov, "pn": sp["pn"], "stock": sp["stock"], "unit": unit,
                               "lifecycle": sp["lifecycle"], "url": sp["url"]})
            ln["offers"] = offers
            ok = [o for o in offers if o["unit"] is not None and (o["stock"] or 0) >= ln["order_qty"]]
            best = min(ok, key=lambda o: o["unit"], default=None)
            ln["best"] = best
            if best:
                total += best["unit"] * ln["order_qty"]
        out.append(ln)
    out.sort(key=lambda l: _refkey(l["refs"][0]))
    return {"project": project.name, "lines": out, "boards": qty, "total": round(total, 2) if live else None,
            "jlc_basic": sum(1 for l in out if l["jlc_type"] == "Basic"),
            "jlc_extended": sum(1 for l in out if l["jlc_type"] in ("Extended",)),
            "unique": len(out), "placements": sum(l["qty"] for l in out)}


def jlc_bom_csv(project: Project) -> str:
    b = bom(project)
    s = io.StringIO()
    w = csv.writer(s)
    w.writerow(["Comment", "Designator", "Footprint", "JLCPCB Part #"])
    for l in b["lines"]:
        w.writerow([l["value"], ",".join(l["refs"]), l["footprint"].split(":")[-1], l["lcsc"]])
    return s.getvalue()


def jlc_cpl_csv(project: Project) -> str:
    if not project.pcb:
        raise FileNotFoundError("project has no board")
    doc = Doc.load(project.pcb)
    s = io.StringIO()
    w = csv.writer(s)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for fp in doc.top.children("footprint"):
        ref = next((p.arg(1) for p in fp.children("property") if p.arg(0) == "Reference"), None)
        attr = fp.child("attr")
        if not ref or ref.startswith("#") or (attr and ("exclude_from_pos_files" in attr.atoms() or "board_only" in attr.atoms())):
            continue
        at = fp.child("at")
        layer = fp.child("layer").arg(0, "F.Cu")
        x, y = float(at.arg(0, "0")), float(at.arg(1, "0"))
        rot = float(at.arg(2, "0")) if len(at.atoms()) > 2 else 0.0
        w.writerow([ref, f"{x:.4f}mm", f"{-y:.4f}mm", "Top" if layer.startswith("F") else "Bottom", f"{rot:g}"])
    return s.getvalue()


# ---------------------------------------------------------------------------
# Re-link: point schematic instances at KiLO parts (only when it is safe)
# ---------------------------------------------------------------------------
def _pin_map(sym_text: str) -> dict[str, tuple[float, float]]:
    d = Doc(sym_text)
    info = symbol_info(d.top)
    return {p.number: (round(p.x, 3), round(p.y, 3)) for p in info.pins}


def relink_plan(project: Project) -> dict:
    lib = get_library()
    au = audit(project)
    plan = []
    for sch in project.schematics:
        insts, libsyms = read_schematic(sch)
        for i in insts:
            row = next((r for r in au["rows"] if r["ref"] == i.ref), None)
            if not row or row["status"] != "matchable":
                continue
            part = lib.part(row["ipn"])
            new_text = SymbolLib(lib.symbol_lib_path(part.lib)).symbol_text(part.ipn)
            old_text = libsyms.get(i.lib_id)
            safe = bool(old_text) and _pin_map(old_text) == _pin_map(new_text)
            plan.append({"ref": i.ref, "sheet": sch.name, "from": i.lib_id, "to": f"{part.lib}:{part.ipn}",
                         "ipn": part.ipn, "safe": safe,
                         "reason": "pin geometry identical" if safe else "pin geometry differs - use KiCad 'Change Symbol'"})
    return {"project": project.name, "changes": plan, "safe": sum(p["safe"] for p in plan),
            "manual": sum(not p["safe"] for p in plan)}


def relink_apply(project: Project) -> dict:
    """Apply only the safe re-links: lib_id, KiLO fields and embedded lib_symbols."""
    lib = get_library()
    plan = relink_plan(project)
    by_sheet: dict[str, list[dict]] = {}
    for c in plan["changes"]:
        if c["safe"]:
            by_sheet.setdefault(c["sheet"], []).append(c)
    applied = 0
    for sheet, changes in by_sheet.items():
        path = project.dir / sheet
        doc = Doc.load(path)
        want = {c["ref"]: c for c in changes}
        ls = doc.top.child("lib_symbols")
        have = {s.arg(0) for s in ls.children("symbol")} if ls is not None else set()
        added = set()
        for s in doc.top.children("symbol"):
            props = {p.arg(0): p for p in s.children("property")}
            ref = props.get("Reference").arg(1) if props.get("Reference") else None
            if ref not in want:
                continue
            c = want[ref]
            part = lib.part(c["ipn"])
            doc.set_atom(s.child("lib_id").atom_item(0), c["to"], quoted=True)
            for k in ("MPN", "Manufacturer", "LCSC", "IPN", "DigiKey_PN", "Mouser_PN", "Datasheet", "Description"):
                v = part.fields.get(k)
                if v and k in props:
                    doc.set_atom(props[k].atom_item(1), v, quoted=True)
            if c["to"] not in have and c["to"] not in added and ls is not None:
                t = SymbolLib(lib.symbol_lib_path(part.lib)).symbol_text(part.ipn)
                t = t.replace(f'(symbol "{part.ipn}"', f'(symbol "{c["to"]}"', 1)
                doc.insert_before_close(ls, t)
                added.add(c["to"])
            applied += 1
        doc.save(path)
    return {"applied": applied, "manual": plan["manual"]}
