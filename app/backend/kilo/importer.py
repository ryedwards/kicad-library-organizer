"""Import Inbox: harvest parts used in existing KiCad designs, group them,
and turn accepted candidates into atomic KiLO parts."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import config, parts, store
from .cad_sources import stock
from .fields import normalize
from .library import get_library
from .projects import Project, board_footprints, find_projects, instance_key, instances, project_fp_libs

LIBID_CATEGORY = [
    (r"^Device:LED|LED", "LED"), (r"^Device:FerriteBead|Ferrite", "FB"), (r"^Device:Crystal|Crystal", "OSC"),
    (r"^Device:R", "RES"), (r"^Device:C", "CAP"), (r"^Device:L", "IND"), (r"^Device:D_TVS|TVS|ESD|Power_Protection", "TVS"), (r"^Device:D|^Diode", "DIO"),
    (r"^Device:Q_.MOS|Transistor_FET", "FET"), (r"^Device:Q_(NPN|PNP)|Transistor_BJT", "BJT"),
    (r"Crystal|Oscillator|Resonator", "OSC"), (r"^Device:Fuse|Polyfuse", "FUS"), (r"^Connector|USB_C|Conn", "CON"),
    (r"^Switch", "SW"), (r"^Relay", "RLY"), (r"^MCU_|RF_Module", "MCU"), (r"^Regulator|Power_Management|Battery_Management", "PWR"),
    (r"^Interface", "IFC"), (r"^Memory", "MEM"), (r"^Amplifier|^Analog|Comparator", "ANA"), (r"^74|^4xxx|Logic", "LOG"),
    (r"^Sensor", "SEN"), (r"^Mechanical", "MEC"),
]
REF_CATEGORY = {"R": "RES", "C": "CAP", "L": "IND", "FB": "FB", "D": "DIO", "LED": "LED", "Q": "FET", "Y": "OSC",
                "X": "OSC", "J": "CON", "P": "CON", "SW": "SW", "K": "RLY", "F": "FUS", "H": "MEC", "MH": "MEC",
                "TP": "MEC", "FID": "MEC", "U": "MSC", "IC": "MSC"}


def guess_category(lib_id: str, ref: str) -> str:
    for rx, cat in LIBID_CATEGORY:
        if re.search(rx, lib_id, re.I):
            return cat
    m = re.match(r"([A-Z]+)", ref)
    return REF_CATEGORY.get(m.group(1) if m else "", "MSC")


def _chip_package(fp: str) -> str | None:
    m = re.search(r"_(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)_", fp + "_")
    return m.group(1) if m else None


def scan(root: Path | None = None) -> dict:
    """Harvest all projects under root into the inbox (replaces 'new' items)."""
    lib = get_library()
    groups: dict[str, dict] = {}
    projects = find_projects(root)
    for pr in projects:
        insts, libsyms = instances(pr)
        fplibs = project_fp_libs(pr)
        board = board_footprints(pr)
        for i in insts:
            if not i.in_bom and not i.on_board:
                continue
            kind, key = instance_key(i)
            gid = hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:12]
            g = groups.get(gid)
            f = normalize(i.fields)
            if g is None:
                g = groups[gid] = {
                    "key_kind": kind, "key": key, "lib_id": i.lib_id, "value": i.value, "footprint": i.footprint,
                    "fields": {}, "refs": {}, "count": 0, "symbol_text": libsyms.get(i.lib_id),
                    "footprint_text": None, "footprint_source": "missing", "category": guess_category(i.lib_id, i.ref),
                    "package": _chip_package(i.footprint), "lib_ids": [], "project_dir": str(pr.dir),
                }
            for k, v in f.items():
                if v and not g["fields"].get(k) and k not in ("Reference", "Footprint"):
                    g["fields"][k] = v
            g["refs"].setdefault(pr.name, []).append(i.ref)
            g["count"] += 1
            if i.lib_id not in g["lib_ids"]:
                g["lib_ids"].append(i.lib_id)
            if g["symbol_text"] is None:
                g["symbol_text"] = libsyms.get(i.lib_id)
            # footprint: project/stock lib file first, else extract from board
            if g["footprint_text"] is None and i.footprint and ":" in i.footprint:
                fl, fn = i.footprint.split(":", 1)
                p = fplibs.get(fl, Path("/nonexistent")) / f"{fn}.kicad_mod"
                if p.exists():
                    g["footprint_text"] = p.read_text(encoding="utf-8")
                    g["footprint_source"] = "stock" if fl in {d for d, _ in stock.footprint_index()} and \
                        str(config.kicad_share()) in str(p) else f"project:{pr.name}"
                elif i.ref in board:
                    g["footprint_text"] = board[i.ref][1]
                    g["footprint_source"] = f"board:{pr.name}"
    # match against existing library + store
    existing_new = {x["id"] for x in store.inbox_list("new")}
    for gid in existing_new - set(groups):
        store.inbox_set_status(gid, "stale")
    by_mpn = {p.fields.get("MPN", "").replace(" ", "").upper(): p.ipn for p in lib.parts() if p.fields.get("MPN")}
    by_lcsc = {p.fields.get("LCSC", ""): p.ipn for p in lib.parts() if p.fields.get("LCSC")}
    for gid, g in groups.items():
        f = g["fields"]
        g["existing_ipn"] = by_mpn.get((f.get("MPN") or "").replace(" ", "").upper()) or by_lcsc.get(f.get("LCSC", ""))
        g["has_symbol"] = bool(g["symbol_text"])
        g["has_footprint"] = bool(g["footprint_text"])
        g["title"] = f.get("MPN") or (f"{g['value']} {g['package'] or ''}".strip() if g["key_kind"] == "generic" else g["value"])
        prev = store.inbox_get(gid)
        status = prev["status"] if prev and prev["status"] in ("accepted", "rejected") else "new"
        if g["existing_ipn"] and status == "new":
            status = "in_library"
        store.inbox_put(gid, g, status)
    return {"projects": [p.name for p in projects], "candidates": len(groups)}


def list_inbox(status: str | None = None) -> list[dict]:
    out = []
    for x in store.inbox_list(status):
        x = dict(x)
        x.pop("symbol_text", None)
        x.pop("footprint_text", None)
        out.append(x)
    out.sort(key=lambda x: (x["status"] != "new", -x["count"]))
    return out


def options(id_: str) -> dict:
    """Possible ways to build this candidate."""
    g = store.inbox_get(id_)
    if not g:
        raise KeyError(id_)
    f = g["fields"]
    opts = [{"mode": "auto", "label": "KiCad first: stock KiCad symbol/footprint when one fits, else the design's, else LCSC"}]
    if f.get("LCSC"):
        opts.append({"mode": "lcsc", "label": f"LCSC CAD for {f['LCSC']} (symbol, footprint, 3D)"})
    if g["category"] in ("RES", "CAP") and g.get("package") and g["key_kind"] == "generic":
        val = parts.parse_value(g["value"])
        if val is not None:
            try:
                rows = parts.find_passive(g["category"], val, g["package"])
            except Exception:  # noqa: BLE001
                rows = []
            for r in rows[:4]:
                opts.append({"mode": "passive", "lcsc": f"C{r['lcsc']}", "mpn": r.get("mfr"),
                             "label": f"{r.get('mfr')} (C{r['lcsc']}, {'Basic' if r.get('is_basic') else 'Ext'}, "
                                      f"stock {r.get('stock')}) - {r.get('description', '')[:70]}"})
    if g.get("symbol_text") and g.get("footprint_text"):
        opts.append({"mode": "design", "label": f"Use symbol + footprint from the design ({g['footprint_source']})"})
    return {"candidate": {k: v for k, v in g.items() if k not in ("symbol_text", "footprint_text")}, "options": opts}


def accept(id_: str, mode: str, category: str | None = None, lcsc: str | None = None,
           fields: dict | None = None) -> str:
    g = store.inbox_get(id_)
    if not g:
        raise KeyError(id_)
    cat = category or g["category"]
    f = {k: v for k, v in g["fields"].items() if k not in ("Value", "Datasheet") or v}
    f.update(fields or {})
    if mode == "auto":
        if g["category"] in ("RES", "CAP") and cat == g["category"] and g.get("package") and g["key_kind"] == "generic" \
                and parts.parse_value(g["value"]) is not None:
            try:
                return accept(id_, "passive", cat, lcsc, fields)
            except parts.PartError:
                pass  # no JLC match -> build from the design below
        spec = _auto_spec(g, cat, f)
    elif mode == "passive":
        if parts.parse_value(g["value"]) is None:
            raise parts.PartError(f"can't read a value from '{g['value']}'")
        rows = parts.find_passive(cat, parts.parse_value(g["value"]), g["package"], limit=10)
        row = next((r for r in rows if f"C{r['lcsc']}" == lcsc), rows[0] if rows else None)
        if row is None:
            raise parts.PartError("no matching JLC passive found")
        spec = parts.passive_spec(cat, row, g["package"])
    elif mode == "lcsc":
        code = lcsc or f.get("LCSC")
        from .lcsc_cad.convert import convert
        conv = convert(code, category=cat, fetch_3d=False)
        merged = {k: v for k, v in conv.fields.items() if not k.startswith("_") and v}
        merged.update({k: v for k, v in f.items() if v and k not in ("Description",)})
        if not merged.get("Description"):
            merged["Description"] = conv.fields.get("Description") or f.get("Description", "")
        spec = {"category": cat, "fields": merged,
                "symbol": {"source": "lcsc", "lcsc": code, "category": cat},
                "footprint": {"source": "lcsc", "lcsc": code, "category": cat}}
    elif mode == "design":
        sym_name = g["lib_id"].split(":")[-1]
        sym_text = g["symbol_text"].replace(f'(symbol "{g["lib_id"]}"', f'(symbol "{sym_name}"', 1)
        fp_name = (g["footprint"].split(":")[-1] if g["footprint"] else sym_name) or sym_name
        spec = {"category": cat, "fields": f,
                "symbol": {"source": "text", "text": sym_text, "name": sym_name},
                "footprint": {"source": "text", "text": g["footprint_text"], "name": fp_name,
                              "project_dir": g.get("project_dir")}}
        # a stock footprint is better copied with its 3D model
        if g["footprint_source"] == "stock":
            fl, fn = g["footprint"].split(":", 1)
            spec["footprint"] = {"source": "stock", "lib": fl, "name": fn}
    else:
        raise parts.PartError(f"unknown mode {mode}")
    try:
        ipn = parts.create(spec)
    except parts.PartError as e:
        dup = re.search(r"already in library as ([A-Z]+-\d+)", str(e))
        if not dup:
            raise
        ipn = dup.group(1)  # same MPN already in KiLO -> link this candidate to it
        g["existing_ipn"] = ipn
        store.inbox_put(id_, g, "in_library")
        return ipn
    store.inbox_set_status(id_, "accepted")
    g["accepted_ipn"] = ipn
    store.inbox_put(id_, g, "accepted")
    return ipn


def reconcile_lcsc(f: dict, det, cat: str, footprint_size: str | None) -> list[str]:
    """Design MPN vs the LCSC part JLC will actually place.
    - commodity passive whose MPN size contradicts the footprint while the LCSC part matches it:
      the MPN is wrong -> LCSC part becomes the MPN (old one kept as Prev_MPN)
    - otherwise a different LCSC part is a JLC substitute -> recorded as Alt1_MPN."""
    from .fields import norm_pn
    from .health import _MPN_CHIP, chip_size, value_conflict
    notes = []
    if not det or not det.mpn or not f.get("MPN"):
        return notes
    a, b = norm_pn(f["MPN"]), norm_pn(det.mpn)
    if a == b or a.startswith(b) or b.startswith(a):
        return notes
    m = _MPN_CHIP.match(f["MPN"].upper())
    mpn_size = m.group(2) if m else None
    lcsc_size = chip_size(det.package)
    size_wrong = bool(mpn_size and footprint_size and mpn_size != footprint_size and lcsc_size == footprint_size)
    value_wrong = bool(value_conflict(f)) and (not footprint_size or lcsc_size == footprint_size)
    if cat in ("RES", "CAP") and (size_wrong or value_wrong):
        f["Prev_MPN"] = f["MPN"]
        f["MPN"], f["Manufacturer"] = det.mpn, det.manufacturer or f.get("Manufacturer", "")
        f["Description"] = det.description or f.get("Description", "")
        why = f"{mpn_size} vs {footprint_size} footprint" if size_wrong else f"value differs from {f.get('Value')}"
        notes.append(f"MPN {f['Prev_MPN']} is wrong ({why}); using LCSC part {det.mpn}")
    elif not f.get("Alt1_MPN"):
        f["Alt1_MPN"], f["Alt1_Manufacturer"] = det.mpn, det.manufacturer or ""
        notes.append(f"LCSC {f['LCSC']} is a substitute ({det.mpn}); recorded as Alt1")
    return notes


def _enrich_lcsc(f: dict, cat: str, footprint_size: str | None = None) -> str:
    """Fill missing fields from the LCSC catalog (design fields win). Returns a possibly better category."""
    code = f.get("LCSC")
    if not code:
        return cat
    try:
        from .suppliers.lcsc import LcscProvider
        det = LcscProvider().get(code)
    except Exception:  # noqa: BLE001
        return cat
    if not det:
        return cat
    f.setdefault("_notes", []).extend(reconcile_lcsc(f, det, cat, footprint_size))
    fill = {"MPN": det.mpn, "Manufacturer": det.manufacturer, "Description": det.description,
            "Datasheet": det.datasheet, "Package": det.package, "JLC_Type": det.extra.get("jlc_type", ""),
            "Lifecycle": det.lifecycle, "RoHS": det.rohs}
    from .specs import line
    fill["Specs"] = line(det.params)
    for k, v in fill.items():
        if v and not (f.get(k) or "").strip() or (k == "Datasheet" and v and not str(f.get(k, "")).startswith("http")):
            f[k] = v
    better = det.extra.get("kpl_category")
    # trust the LCSC catalog over a weak guess (unknown U*, or plain diode that is really a TVS)
    if better and (cat == "MSC" or (cat, better) in {("DIO", "TVS"), ("DIO", "LED"), ("IND", "FB")}):
        return better
    return cat


def standard_2pin_footprint(cat: str, package: str, current_ref: str, pins: set[str] | None) -> dict | None:
    """KiCad IPC footprint for a 2-terminal discrete in a standard package (chip sizes, SMA/SMB/SOD...).
    For these the KiCad footprint is always preferred over vendor/design variants."""
    from . import kicad_lib as kl
    if cat not in stock.CHIP_LIB or (pins is not None and len(pins) != 2):
        return None
    for src in (package, current_ref.split(":")[-1].replace("_", " ")):
        for s_ in stock.suggest_footprints(src or "", cat, 2) if src else []:
            d = kl.footprint_details(s_["lib"], s_["name"])
            if len(d["pad_numbers"]) == 2 and (pins is None or kl.pin_check(pins, d["pad_numbers"])["exact"]):
                return {"lib": s_["lib"], "name": s_["name"], "ref": s_["ref"]}
    return None


def _auto_spec(g: dict, cat: str, f: dict) -> dict:
    """KiCad-first build: stock KiCad symbol/footprint when one fits, else the design's own, else LCSC."""
    from . import kicad_lib as kl
    from .kicad.footprints import footprint_info
    from .kicad.sexpr import Doc
    cat = _enrich_lcsc(f, cat, g.get("package"))
    notes = f.pop("_notes", [])
    design_fp = g.get("footprint_text")
    design_pads = footprint_info(Doc(design_fp).top).pad_numbers if design_fp else None
    design_pins = kl.symbol_pin_numbers(g["symbol_text"]) if g.get("symbol_text") else None
    package = f.get("Package") or g.get("package") or ""

    # ---- footprint
    fp_pads = None
    if g.get("footprint_source") == "stock" and g.get("footprint"):
        fl, fn = g["footprint"].split(":", 1)
        fp_spec = {"source": "stock", "lib": fl, "name": fn}
        fp_pads = design_pads
        notes.append(f"footprint: KiCad {g['footprint']} (as in design)")
    elif design_fp:
        sug = kl.suggest_footprints(cat, package, design_pins, None, design_fp, g.get("footprint", ""))
        best = next((x for x in sug if (x.get("compare") or {}).get("match") and x.get("check", {}).get("ok", True)), None)
        std = standard_2pin_footprint(cat, package, g.get("footprint", ""), design_pins)
        if std and not best:
            fp_spec = {"source": "stock", "lib": std["lib"], "name": std["name"]}
            fp_pads = set(kl.footprint_details(std["lib"], std["name"])["pad_numbers"])
            notes.append(f"footprint: KiCad {std['ref']} (standard package; replaces the design's {g.get('footprint')})")
        elif best:
            fp_spec = {"source": "stock", "lib": best["lib"], "name": best["name"]}
            fp_pads = set(kl.footprint_details(best["lib"], best["name"])["pad_numbers"])
            notes.append(f"footprint: KiCad {best['ref']} (same land pattern as design)")
        else:
            fp_name = g["footprint"].split(":")[-1] if g.get("footprint") else g["lib_id"].split(":")[-1]
            fp_spec = {"source": "text", "text": design_fp, "name": fp_name or "footprint",
                       "project_dir": g.get("project_dir")}
            fp_pads = design_pads
            notes.append(f"footprint: from design ({g.get('footprint_source')})")
    elif f.get("LCSC"):
        fp_spec = {"source": "lcsc", "lcsc": f["LCSC"], "category": cat}
        try:
            from .lcsc_cad.convert import convert
            fp_pads = footprint_info(Doc(convert(f["LCSC"], category=cat, fetch_3d=False, enrich=False)
                                         .footprint["text"]).top).pad_numbers
        except Exception:  # noqa: BLE001
            fp_pads = None
        notes.append("footprint: LCSC (none in design)")
    else:
        sug = kl.suggest_footprints(cat, package, design_pins)
        if sug and package:
            fp_spec = {"source": "stock", "lib": sug[0]["lib"], "name": sug[0]["name"]}
            fp_pads = set(kl.footprint_details(sug[0]["lib"], sug[0]["name"])["pad_numbers"])
        else:
            fp_spec = {"source": "none"}
            notes.append("footprint: none found - pick one in the part page")

    # ---- symbol
    value = g.get("value", "") if g.get("key_kind") != "generic" else ""
    sym_spec = None
    sugg = kl.suggest_symbols(cat, f.get("MPN", ""), value, g.get("lib_id", ""), fp_pads)
    fp_name = fp_spec.get("name") or (g.get("footprint") or "")
    if cat == "CAP" and re.search(r"(^|:)CP_|Tantalum|Elec", fp_name):
        # polarized footprint -> polarized symbol ahead of the plain C default
        pol = {"lib": "Device", "name": "C_Polarized", "ref": "Device:C_Polarized", "why": "polarized footprint"}
        sugg = [x for x in sugg if x["why"] == "used in your design" and "Polarized" in x["name"]] + [pol] + \
               [x for x in sugg if not (x["why"] == "used in your design" and "Polarized" in x["name"])]
    for s_ in sugg:
        if s_["why"] == "used in your design":
            sym_spec = s_
            d = kl.category_default_symbol(cat)
            # R_US / R_Small / C_Small ... -> the category default (plain R / C)
            if d and s_["lib"] == d[0] and re.fullmatch(re.escape(d[1]) + r"(_Small)?(_US|_EU)?", s_["name"]):
                sym_spec = {**s_, "lib": d[0], "name": d[1], "ref": f"{d[0]}:{d[1]}", "why": f"{cat} default"}
            break
        pins = set(kl.symbol_details(s_["lib"], s_["name"])["pin_numbers"])
        if design_pins is not None:
            if pins != design_pins:
                continue          # different pin set than the symbol that worked in the design
        elif fp_pads is not None:
            if not kl.pin_check(pins, fp_pads)["exact"]:
                continue
        else:
            continue
        sym_spec = s_
        break
    if sym_spec:
        sym = {"source": "stock", "lib": sym_spec["lib"], "name": sym_spec["name"]}
        notes.append(f"symbol: KiCad {sym_spec['ref']} ({sym_spec['why']})")
    elif g.get("symbol_text"):
        name = g["lib_id"].split(":")[-1]
        sym = {"source": "text", "name": name,
               "text": g["symbol_text"].replace(f'(symbol "{g["lib_id"]}"', f'(symbol "{name}"', 1)}
        notes.append("symbol: from design")
    elif f.get("LCSC"):
        sym = {"source": "lcsc", "lcsc": f["LCSC"], "category": cat}
        notes.append("symbol: LCSC")
    else:
        raise parts.PartError("no symbol source")
    g["auto_notes"] = notes
    return {"category": cat, "fields": f, "symbol": sym, "footprint": fp_spec}


# ---------------------------------------------------------------------------
# Accept all (background job)
# ---------------------------------------------------------------------------
_job: dict = {"running": False}


def accept_all_status() -> dict:
    return {k: v for k, v in _job.items()}


def accept_all(mode: str = "auto") -> dict:
    import threading
    if _job.get("running"):
        return accept_all_status()
    todo = [x["id"] for x in sorted(store.inbox_list("new"), key=lambda x: -x["count"])]
    _job.clear()
    _job.update({"running": True, "total": len(todo), "done": 0, "created": [], "linked": [], "failed": [], "current": ""})

    def run():
        try:
            for id_ in todo:
                g = store.inbox_get(id_) or {}
                _job["current"] = g.get("title", id_)
                try:
                    ipn = accept(id_, mode)
                    st = (store.inbox_get(id_) or {}).get("accepted_ipn")
                    (_job["created"] if st == ipn else _job["linked"]).append({"id": id_, "ipn": ipn, "title": g.get("title")})
                except Exception as e:  # noqa: BLE001
                    _job["failed"].append({"id": id_, "title": g.get("title"), "error": str(e)[:300]})
                _job["done"] += 1
        finally:
            _job["running"] = False
            _job["current"] = ""
            try:
                from . import kicad_setup
                kicad_setup.sync()
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=run, daemon=True).start()
    return accept_all_status()


def reject(id_: str) -> None:
    store.inbox_set_status(id_, "rejected")
