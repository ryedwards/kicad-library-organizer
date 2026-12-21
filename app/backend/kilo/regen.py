"""Regenerate EasyEDA-converted footprints with KiLO's own LCSC converter.

Footprints that came in from old designs were made by easyeda2kicad / the lceda plugin: no
courtyard, no fab outline, odd origins, sometimes no 3D model. KiLO's converter rebuilds them from
the same LCSC source with proper layers. The file keeps its name so every part (and the
footprint references in designs) keeps pointing at it.
"""
from __future__ import annotations

import re

from . import config
from .library import get_library

# EasyEDA's package naming: SOT-23-3_L2.9-W1.3-P1.90-LS2.4-BR, IND-SMD_L7.2-W6.6_..., CONN-TH_..., USB-C-SMD_...
EASYEDA_NAME = re.compile(r"(_L\d+(\.\d+)?-W\d|^(CONN|IND|SW|LED|USB-C|DB\d+|RJ45|SMD|KEY|CRYSTAL|OSC)-?\w*-(TH|SMD)[_-])", re.I)


def is_easyeda(ref: str, text: str = "") -> bool:
    name = ref.split(":")[-1]
    return bool(EASYEDA_NAME.search(name)) or "easyeda" in text[:2000].lower() or "lceda" in text[:2000].lower()


def candidates() -> list[dict]:
    lib = get_library()
    out = []
    for ref in sorted(lib.footprints()):
        path = lib.footprint_path(ref)
        text = path.read_text(encoding="utf-8", newline="") if path else ""
        if "(generator \"kpl\")" in text and "from LCSC" in text:
            continue  # already ours
        if not is_easyeda(ref, text):
            continue
        users = [lib.part(i) for i in lib.where_footprint_used(ref)]
        codes = sorted({u.fields.get("LCSC", "").strip() for u in users if u and u.fields.get("LCSC", "").strip()})
        out.append({"ref": ref, "users": [u.ipn for u in users if u], "lcsc": codes})
    return out


def plan(ref: str, lcsc: str | None = None) -> dict:
    """Convert from LCSC and compare with the current footprint. Nothing is written."""
    from .cad_sources import stock
    from .kicad.footprints import footprint_info
    from .kicad.sexpr import Doc
    from .lcsc_cad.convert import convert
    lib = get_library()
    c = next((x for x in candidates() if x["ref"] == ref), None) or {"ref": ref, "users": lib.where_footprint_used(ref), "lcsc": []}
    code = lcsc or (c["lcsc"][0] if c["lcsc"] else None)
    if not code:
        return {**c, "status": "skip", "reason": "no LCSC number on the parts that use it"}
    conv = convert(code, fetch_3d=True, enrich=False)
    name = ref.split(":")[1]
    text = re.sub(r'^\(footprint "[^"]*"', f'(footprint "{name}"', conv.footprint["text"].lstrip(), count=1)
    old = lib.footprint_path(ref).read_text(encoding="utf-8", newline="")
    new_i, old_i = footprint_info(Doc(text).top), footprint_info(Doc(old).top)
    try:
        cmp = stock.compare_layouts(old, text)
    except Exception:  # noqa: BLE001
        cmp = {}
    checks = {}
    for ipn in c["users"]:
        p = lib.part(ipn)
        pins = {x["number"] for x in p.pins if x["number"]}
        checks[ipn] = {"pins_without_pad": sorted(pins - new_i.pad_numbers),
                       "was_ok": not (pins - old_i.pad_numbers)}
    ok = all(not v["pins_without_pad"] or not v["was_ok"] for v in checks.values())
    return {
        **c, "code": code, "status": "ok" if ok else "pin_mismatch",
        "reason": "" if ok else "the new pads don't match the symbol pins the old footprint matched",
        "text": text, "model": conv.model,
        "old": {"pads": len(old_i.pads), "courtyard": old_i.has_courtyard, "fab": old_i.has_fab, "3d": bool(old_i.models)},
        "new": {"pads": len(new_i.pads), "courtyard": new_i.has_courtyard, "fab": new_i.has_fab, "3d": bool(new_i.models)},
        "same_layout": bool(cmp.get("match")), "max_pad_shift": cmp.get("max_pos_err"),
        "checks": checks,
        "notes": [v["message"] for v in conv.validation if v["level"] in ("warn", "error")],
    }


def apply(ref: str, lcsc: str | None = None, force: bool = False) -> dict:
    from .lcsc_cad import api as lcsc_api
    lib = get_library()
    pl = plan(ref, lcsc)
    if pl["status"] == "skip" or (pl["status"] != "ok" and not force):
        return {k: v for k, v in pl.items() if k != "text"}
    if pl["model"]:
        lib.add_model(pl["model"]["filename"], lcsc_api.step_model(pl["model"]["uuid"]), overwrite=True)
    lib_name, name = ref.split(":")
    lib.add_footprint(lib_name, name, pl["text"], overwrite=True)
    return {**{k: v for k, v in pl.items() if k != "text"}, "applied": True}


def model_dir():
    return config.LIB_DIR / "3dmodels" / "KPL.3dshapes"
