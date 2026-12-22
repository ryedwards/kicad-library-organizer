"""Part creation: combine symbol/footprint/3D sources into an atomic KiLO part."""
from __future__ import annotations

import re

from . import config
from .cad_sources import stock
from .kicad.sexpr import Doc
from .library import Library, get_library
from .lcsc_cad import api as lcsc_api
from .lcsc_cad.convert import convert as lcsc_convert


class PartError(ValueError):
    pass


def _symbol_from_source(src: dict, ref: str) -> tuple[str, str]:
    kind = src.get("source")
    if kind == "lcsc":
        conv = lcsc_convert(src["lcsc"], category=src.get("category"), fetch_3d=False)
        mode = src.get("mode") or conv.recommended_symbol
        s = conv.symbols.get(mode) or conv.symbols[conv.recommended_symbol]
        return s["text"], s["name"]
    if kind == "stock":
        return stock.symbol_text(src["lib"], src["name"]), src["name"]
    if kind == "default":
        from .kicad_lib import category_default_symbol
        d = category_default_symbol(src.get("category", ""))
        if not d:
            raise PartError(f"category {src.get('category')} has no default KiCad symbol")
        return stock.symbol_text(*d), d[1]
    if kind == "text":
        return src["text"], src["name"]
    raise PartError(f"unknown symbol source {kind}")


def _footprint_from_source(src: dict, lib: Library, target_lib: str) -> str:
    kind = src.get("source")
    if kind == "none":
        return ""  # health flags it; pick one later in the UI
    if kind == "kpl":
        if not lib.footprint_path(src["ref"]):
            raise PartError(f"KiLO footprint {src['ref']} not found")
        return src["ref"]
    if kind == "stock":
        existing = f"{target_lib}:{src['name']}"
        for r in lib.footprints():
            if r.split(":")[1] == src["name"]:
                return r  # already in KiLO (any lib)
        return stock.import_footprint(src["lib"], src["name"], target_lib, lib)
    if kind == "lcsc":
        conv = lcsc_convert(src["lcsc"], category=src.get("category"), fetch_3d=True)
        name = conv.footprint["name"]
        text = conv.footprint["text"]
        if conv.model:
            lib.add_model(conv.model["filename"], lcsc_api.step_model(conv.model["uuid"]))
        # reuse identical land pattern if a footprint of that name exists
        for r, info in lib.footprints().items():
            if r.split(":")[1] == name:
                cmp = stock.compare_layouts(lib.footprint_path(r).read_text(encoding="utf-8"), text)
                if cmp.get("match"):
                    return r
                name = f"{name}_{conv.lcsc}"
                text = text.replace(f'(footprint "{conv.footprint["name"]}"', f'(footprint "{name}"', 1)
                break
        return lib.add_footprint(target_lib, name, text)
    if kind == "text":
        text = adopt_models(src["text"], src.get("project_dir"), lib)
        name = re.sub(r"[^\w.\-+]", "_", src["name"])
        if name != src["name"]:
            text = text.replace(f'(footprint "{src["name"]}"', f'(footprint "{name}"', 1)
        existing = next((r for r in lib.footprints() if r.split(":")[1] == name), None)
        if existing:
            if stock.compare_layouts(lib.footprint_path(existing).read_text(encoding="utf-8"), text).get("match"):
                return existing
            name = f"{name}_alt"
            text = re.sub(r'^\(footprint "[^"]*"', f'(footprint "{name}"', text.lstrip(), count=1)
        return lib.add_footprint(target_lib, name, text)
    raise PartError(f"unknown footprint source {kind}")


def adopt_models(text: str, project_dir: str | None, lib: Library) -> str:
    """Copy a footprint's 3D models into KiLO and point the paths at ${KPL_LIB_DIR}."""
    from pathlib import Path
    from .kicad.footprints import Footprint, Model
    fp = Footprint(Path("x.kicad_mod"), Doc(text))
    models = []
    changed = False
    extra = {"KIPRJMOD": str(project_dir).replace("\\", "/")} if project_dir else {}
    for m in fp.info().models:
        if m.path.startswith("${" + config.ENV_VAR + "}"):
            models.append(m)
            continue
        src = Path(config.expand_vars(m.path, extra))
        if not src.is_absolute() and project_dir:
            src = Path(project_dir) / src
        cands = [src.with_suffix(".step"), src.with_suffix(".stp"), src]
        use = next((c for c in cands if c.exists()), None)
        if use is None:
            continue  # unresolvable model is dropped -> health flags "no 3D"
        new = lib.add_model(use.name, use.read_bytes())
        models.append(Model(new, m.offset, m.rotate, m.scale, m.hidden))
        changed = True
    if changed or len(models) != len(fp.info().models):
        fp.set_models(models)
    return fp.doc.text


def create(spec: dict) -> str:
    """spec: {category, fields, symbol:{...}, footprint:{...}, ipn?}"""
    lib = get_library()
    cat = spec["category"]
    c = config.category_by_prefix(cat)
    if not c:
        raise PartError(f"unknown category {cat}")
    fields = {k: v for k, v in (spec.get("fields") or {}).items() if not k.startswith("_") and v is not None}
    mpn = fields.get("MPN", "").strip()
    if mpn:
        dup = [p.ipn for p in lib.find_by("MPN", mpn)]
        if dup and not spec.get("allow_duplicate"):
            raise PartError(f"MPN {mpn} already in library as {', '.join(dup)}")
    sym_text, sym_name = _symbol_from_source(spec["symbol"], c["ref"])
    fp_ref = _footprint_from_source(spec["footprint"], lib, c["lib"])
    fields["Footprint"] = fp_ref
    fields.setdefault("Value", mpn or sym_name)
    kw = " ".join(x for x in (mpn, fields.get("Manufacturer", ""), fields.get("Package", ""),
                               fields.get("Value", "")) if x)
    fields["ki_keywords"] = kw
    return lib.create_part(cat, sym_text, sym_name, fields, ipn=spec.get("ipn"))


# ---------------------------------------------------------------------------
# Passive generator
# ---------------------------------------------------------------------------
SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "R": 1, "r": 1}

E_SERIES = {
    "E6": [1.0, 1.5, 2.2, 3.3, 4.7, 6.8],
    "E12": [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2],
    "E24": [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1],
}


def parse_value(s: str) -> float | None:
    """'10k' '4k7' '100nF' '0R' '1u' '2.2uF' '100' -> float (ohms / farads / henries)."""
    s = (s or "").strip().replace(" ", "").replace("Ω", "").replace("ohm", "").replace("Ohm", "")
    s = re.sub(r"[FfHh]$", "", s)
    m = re.fullmatch(r"(\d+)([pnuµμmkKMGRr])(\d+)", s)
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * SI[m.group(2)]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([pnuµμmkKMGRr]?)", s)
    if m:
        return float(m.group(1)) * (SI[m.group(2)] if m.group(2) else 1)
    return None


def fmt_value(v: float, unit: str) -> str:
    for p, mult in (("G", 1e9), ("M", 1e6), ("k", 1e3), ("", 1), ("m", 1e-3), ("u", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if v >= mult * 0.999:
            x = v / mult
            s = f"{x:.3g}"
            return f"{s}{p}{unit}" if unit != "Ω" else (f"{s}{p}" if p else f"{s}")
    return f"{v:g}{unit}"


def find_passive(kind: str, value: float, package: str, prefer_basic: bool = True, limit: int = 5,
                 need: dict | None = None) -> list[dict]:
    """JLC parts for a value + package, best first: Basic, then Preferred, then most live stock (see autopick)."""
    from . import autopick
    rows = autopick.rank(kind, value, package, need, limit=limit)
    if not prefer_basic:
        rows.sort(key=lambda x: -(x.get("live_stock") or 0))
    out = []
    for x in rows:
        r = {k: v for k, v in x.items() if k != "live"}
        r |= {"stock": x.get("live_stock"), "is_basic": x["jlc_type"] == "Basic", "is_preferred": x["jlc_type"] == "Preferred"}
        out.append(r)
    return out


def generate_passives(kind: str, package: str, values: list[float | None], prefer_basic: bool = True) -> dict:
    """Make one atomic part per value: the best JLC part (Basic first) with KiCad's symbol and IPC footprint."""
    from .library import get_library
    lib = get_library()
    created, skipped, failed = [], [], []
    for v in values:
        if v is None:
            continue
        try:
            rows = find_passive(kind, v, package, prefer_basic, limit=3)
            if not rows:
                failed.append({"value": v, "error": "no JLC part found"})
                continue
            row = rows[0]
            if lib.find_by("LCSC", f"C{row['lcsc']}"):
                skipped.append({"value": v, "lcsc": f"C{row['lcsc']}"})
                continue
            ipn = create(passive_spec(kind, row, package))
            created.append({"value": v, "ipn": ipn, "mpn": row.get("mfr")})
        except Exception as e:  # noqa: BLE001
            failed.append({"value": v, "error": str(e)})
    return {"created": created, "skipped": skipped, "failed": failed}


def _specs_line(params):
    from .specs import line
    return line(params)


def passive_spec(kind: str, row: dict, package: str) -> dict:
    """Build a create() spec for a jlcsearch row using KiLO template + stock IPC footprint."""
    from .suppliers.lcsc import LcscProvider
    lcsc = f"C{row['lcsc']}"
    det = None
    try:
        det = LcscProvider().get(lcsc)
    except Exception:  # noqa: BLE001
        pass
    fp = stock.suggest_footprints(package, kind, 2)
    if not fp:
        raise PartError(f"no stock footprint for {kind} {package}")
    if kind == "RES":
        v = float(row["resistance"])
        value = fmt_value(v, "Ω")
        tol = f"{row.get('tolerance_fraction', 0) * 100:g}%" if row.get("tolerance_fraction") else ""
        pw = f"{row.get('power_watts')}mW" if row.get("power_watts") else ""
        desc = f"Resistor {value} {tol} {pw} {package}".replace("  ", " ")
        extra = {"Tolerance": tol, "Power": pw}
        tpl = "R"
    else:
        v = float(row["capacitance_farads"])
        value = fmt_value(v, "F")
        volt = f"{row.get('voltage_rating')}V" if row.get("voltage_rating") else ""
        tc = row.get("temperature_coefficient") or ""
        tol = f"{row.get('tolerance_fraction', 0) * 100:g}%" if row.get("tolerance_fraction") else ""
        desc = f"Capacitor {value} {volt} {tc} {tol} {package}".replace("  ", " ")
        extra = {"Voltage": volt, "Dielectric": tc, "Tolerance": tol}
        tpl = "C"
    fields = {
        "MPN": row.get("mfr", ""), "Manufacturer": (det.manufacturer if det else ""),
        "Description": desc.strip(), "Datasheet": (det.datasheet if det else ""),
        "Package": package, "LCSC": lcsc,
        "JLC_Type": "Basic" if row.get("is_basic") else ("Preferred" if row.get("is_preferred") else "Extended"),
        "Lifecycle": det.lifecycle if det else "", "RoHS": det.rohs if det else "",
        "Specs": _specs_line(det.params) if det else "",
        "Value": value, **{k: v for k, v in extra.items() if v},
    }
    return {"category": kind, "fields": fields,
            "symbol": _default_symbol_spec(kind, tpl),
            "footprint": {"source": "stock", "lib": fp[0]["lib"], "name": fp[0]["name"]}}


def _default_symbol_spec(category: str, fallback: str) -> dict:
    from .kicad_lib import category_default_symbol
    d = category_default_symbol(category) or ("Device", fallback)
    return {"source": "stock", "lib": d[0], "name": d[1]}


def series_values(series: str, decade_from: float, decade_to: float) -> list[float]:
    vals = []
    d = decade_from
    while d <= decade_to * 1.0001:
        for m in E_SERIES[series]:
            v = round(m * d, 12)
            if decade_from <= v <= decade_to * 9.99:
                vals.append(v)
        d *= 10
    return vals
