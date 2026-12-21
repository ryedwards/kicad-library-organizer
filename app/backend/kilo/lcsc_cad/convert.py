"""Orchestrates LCSC -> KiLO conversion: fetch, parse, normalize, emit, validate."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field, asdict

from .. import config
from ..cad_sources import stock
from ..kicad.footprints import footprint_info
from ..kicad.sexpr import Doc
from . import api
from .footprint import build_footprint
from .model3d import placement, step_bbox
from .parse import parse_footprint, parse_symbol
from .symbol import PinDef, choose_template, clean_symbol, convert_symbol, infer_type, template_symbol

ATTRIBUTION = "JLCEDA/EasyEDA Official Library (https://easyeda.com, https://lceda.cn)"


@dataclass
class Conversion:
    lcsc: str
    title: str
    fields: dict
    symbols: dict            # mode -> {text, name, notes, pins}
    recommended_symbol: str
    footprint: dict          # {name, text, notes, pads}
    model: dict | None       # {filename, uuid, placement, path, size}
    stock_footprints: list   # suggestions with layout comparison
    validation: list         # [{level, message}]
    provenance: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def safe_name(s: str) -> str:
    s = re.sub(r"[^\w.\-+]", "_", s.strip())
    return re.sub(r"_+", "_", s).strip("_")[:90] or "part"


def guess_category(title: str, desc: str, prefix: str, n_pins: int) -> str:
    t = f"{title} {desc}".lower()
    p = prefix.upper()
    table = [("TVS", ("tvs", "esd")), ("LED", ("led",)), ("FB", ("ferrite",)), ("OSC", ("crystal", "oscillator", "resonator")),
             ("FUS", ("fuse", "ptc", "polyfuse")), ("RLY", ("relay",)), ("CON", ("connector", "header", "usb-c", "type-c", "socket", "terminal")),
             ("SW", ("switch", "button", "tact")), ("FET", ("mosfet",)), ("BJT", ("transistor", "npn", "pnp")),
             ("MCU", ("microcontroller", "mcu", "stm32", "esp32", "rp2040")),
             ("PWR", ("ldo", "regulator", "buck", "boost", "converter", "pmic", "charger", "load switch")),
             ("IFC", ("transceiver", "can ", "phy", "rs485", "uart", "usb", "ethernet", "interface")),
             ("MEM", ("flash", "eeprom", "sram", "memory")), ("ANA", ("amplifier", "op amp", "opamp", "comparator", "adc", "dac")),
             ("SEN", ("sensor",)), ("LOG", ("logic", "buffer", "gate", "flip-flop", "74"))]
    by_prefix = {"R": "RES", "C": "CAP", "L": "IND", "FB": "FB", "D": "DIO", "LED": "LED", "Q": "FET",
                 "J": "CON", "P": "CON", "CN": "CON", "USB": "CON", "SW": "SW", "K": "RLY", "F": "FUS",
                 "Y": "OSC", "X": "OSC"}
    if p in ("R",) and n_pins == 2:
        return "RES"
    if p in ("C",) and n_pins == 2:
        return "CAP"
    for cat, words in table:
        if any(w in t for w in words):
            return cat
    if p in by_prefix:
        return by_prefix[p]
    if p == "U":
        return "MSC"
    return "MSC"


def convert(code: str, *, category: str | None = None, refresh: bool = False, fetch_3d: bool = True,
            enrich: bool = True) -> Conversion:
    res = api.component(code, refresh=refresh)
    lcsc = api.normalize_code(code)
    sym = parse_symbol(res)
    fp = parse_footprint(res)
    para = sym.para
    mpn = para.get("Manufacturer Part") or res.get("title", "")
    manu = re.sub(r"\(.*?\)", "", para.get("Manufacturer", "") or "").strip()
    desc = res.get("description") or ""
    datasheet = (fp.para or {}).get("link") or ""
    pin_count = sum(len(u.pins) for u in sym.units)
    # enrich from the LCSC catalog (manufacturer datasheet, description, category, lifecycle)
    det = None
    try:
        from ..suppliers.lcsc import LcscProvider
        det = LcscProvider().get(code) if enrich else None
    except Exception:  # noqa: BLE001
        det = None
    if det:
        desc = det.description if len(det.description or "") > len(desc) else desc
        datasheet = det.datasheet or datasheet
        manu = det.manufacturer or manu
    cat = category or (det.extra.get("kpl_category") if det else None) or \
        guess_category(res.get("title", ""), desc, sym.prefix, pin_count)
    ref = (config.category_by_prefix(cat) or {}).get("ref", sym.prefix or "U")
    validation: list[dict] = []

    # ---- pin numbering: choose the attribute that best matches pad numbers
    pad_nums = {p.number for p in fp.pads if p.number}
    disp = {p.number for u in sym.units for p in u.pins}
    spice = {p.spice_number for u in sym.units for p in u.pins}
    pin_attr = "number" if len(disp & pad_nums) >= len(spice & pad_nums) else "spice"

    # ---- footprint + 3D
    fp_name = safe_name(fp.name)
    model_info = None
    model_path = None
    xform = None
    if fetch_3d and fp.model and fp.model.uuid:
        try:
            data = api.step_model(fp.model.uuid)
            bb = step_bbox(data)
            fname = safe_name(fp.model.title or fp_name) + ".step"
            # origin computed by build_footprint; do a first pass to learn it
            pre = build_footprint(fp, fp_name)
            if bb:
                xform = placement(fp.model, bb, pre.origin)
            model_path = config.MODEL_PREFIX + fname
            model_info = {"filename": fname, "uuid": fp.model.uuid, "placement": xform, "path": model_path,
                          "bytes": len(data)}
            if xform and xform.get("size_mismatch", 0) > 0.35:
                validation.append({"level": "warn", "message":
                                   f"3D model footprint {xform['model_size'][:2]} vs outline {xform.get('outline_size')} "
                                   f"- check rotation"})
        except api.LcscError as e:
            validation.append({"level": "warn", "message": f"3D model unavailable: {e}"})
    elif fetch_3d:
        validation.append({"level": "error", "message": "No 3D model in EasyEDA data"})

    fpr = build_footprint(fp, fp_name, description=f"{fp.name} (from LCSC {lcsc})", tags=fp.name,
                          datasheet=datasheet, model_path=model_path, model_xform=xform)

    # ---- symbols
    vendor_pins = [PinDef(p.number if pin_attr == "number" else p.spice_number, p.name,
                          infer_type(p.name, p.etype), hidden=not p.visible)
                   for u in sym.units for p in u.pins]
    symbols = {}
    conv = convert_symbol(sym, mpn and safe_name(mpn) or "PART", ref, pin_attr)
    symbols["converted"] = {"name": conv.name, "text": conv.text, "notes": conv.notes}
    tpl = choose_template(cat, len(vendor_pins), desc, vendor_pins)
    recommended = "converted"
    if tpl:
        try:
            ts = template_symbol(stock.symbol_text("Device", tpl), tpl, conv.name, vendor_pins, ref)
        except Exception as e:  # noqa: BLE001
            ts = None
            validation.append({"level": "info", "message": f"Template {tpl} failed: {e}"})
        if ts:
            symbols["template"] = {"name": ts.name, "text": ts.text, "notes": ts.notes, "template": tpl}
            recommended = "template"
    if len(vendor_pins) >= 3 and cat not in ("BJT", "FET") and len(sym.units) == 1:
        cl = clean_symbol(vendor_pins, conv.name, ref)
        symbols["clean"] = {"name": cl.name, "text": cl.text, "notes": cl.notes}
        if recommended == "converted" and cat not in ("CON",):
            recommended = "clean"
    for v in symbols.values():
        v["pins"] = [asdict(p) for p in vendor_pins]

    # ---- validation gate
    pins = {p.number for p in vendor_pins}
    fpi = footprint_info(Doc(fpr.text).top)
    pads = fpi.pad_numbers
    if pins - pads:
        validation.append({"level": "error", "message": f"Symbol pins without pad: {', '.join(sorted(pins - pads)[:10])}"})
    if pads - pins:
        validation.append({"level": "warn", "message": f"Pads without symbol pin: {', '.join(sorted(pads - pins)[:10])}"})
    if not pins - pads and not pads - pins:
        validation.append({"level": "ok", "message": f"All {len(pins)} pins match footprint pads"})
    for n in fpr.notes:
        validation.append({"level": "info", "message": n})

    # ---- stock footprint alternatives with land-pattern comparison
    sugg = []
    for s in stock.suggest_footprints(fp.para.get("package", fp.name) if fp.para else fp.name, cat, len(pads)):
        try:
            cmp = stock.compare_layouts(stock.footprint_text(s["lib"], s["name"]), fpr.text)
        except Exception:  # noqa: BLE001
            cmp = {"match": False}
        sugg.append({**s, "compare": cmp})
    sugg.sort(key=lambda s: (not s["compare"].get("match"), s["compare"].get("max_pos_err") or 99))

    fields = {
        "MPN": mpn, "Manufacturer": manu, "Description": desc, "Datasheet": datasheet,
        "Package": (fp.para or {}).get("package", fp.name), "LCSC": lcsc,
        "JLC_Type": "Basic" if "basic" in (para.get("JLCPCB Part Class", "") or "").lower() else
                    ("Extended" if para.get("JLCPCB Part Class") else ""),
        "Value": para.get("Value") or mpn,
        "Source": f"{ATTRIBUTION} - LCSC {lcsc}",
    }
    if det:
        fields["Lifecycle"] = det.lifecycle
        fields["RoHS"] = det.rohs
        if det.extra.get("jlc_type"):
            fields["JLC_Type"] = det.extra["jlc_type"]
        if det.package:
            fields["Package"] = det.package
    prov = {"source": ATTRIBUTION, "lcsc": lcsc, "symbol_uuid": res.get("uuid"),
            "footprint_uuid": (res.get("packageDetail") or {}).get("uuid"),
            "model_uuid": fp.model.uuid if fp.model else None,
            "fetched": dt.date.today().isoformat()}
    return Conversion(lcsc=lcsc, title=res.get("title", ""), fields=fields | {"_category": cat},
                      symbols=symbols, recommended_symbol=recommended,
                      footprint={"name": fpr.name, "text": fpr.text, "notes": fpr.notes, "pads": fpr.pads},
                      model=model_info, stock_footprints=sugg[:6], validation=validation, provenance=prov)
