"""Symbol generation: faithful EasyEDA conversion, clean KLC-style regeneration,
and KiLO templates (stock KiCad Device symbols with remapped pins)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..kicad.sexpr import Doc, Sym, dumps, escape
from ..kicad.symbols import rename_symbol_text
from .geometry import arc_points, parse_path, snap
from .parse import U, EePin, EeSymbol

GRID = 2.54
FONT = 1.27


@dataclass
class PinDef:
    number: str
    name: str
    etype: str = "passive"
    hidden: bool = False
    shape: str = "line"


@dataclass
class SymbolResult:
    name: str
    text: str
    mode: str                     # converted | clean | template:<name>
    pins: list[PinDef]
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# electrical type inference
# ---------------------------------------------------------------------------
RX_GND = re.compile(r"^(A|D|P|S|C|E)?(GND|VSS|VEE)\w*$|^V-$|^0V$|^GROUND$", re.I)
RX_PWR = re.compile(r"^(A|D|P)?(VDD|VCC|VBAT|VIN|VBUS|VDDA|VDDIO|VCCIO|VIO|VS|VM|VPP|PVIN|AVDD|DVDD|VLOGIC|VREG_?IN|IOVDD|V\+)\w*$"
                    r"|^\+?\d+V\d*$|^\d+V\d+$|^VREF\+?$", re.I)
RX_NC = re.compile(r"^(NC|N\.C\.?|DNC|NC_?\d+|NO_?CONNECT)$", re.I)
RX_OUT = re.compile(r"(^|_)(OUT\w*|VOUT\w*|TX\w*|TXD\w*|DO|DOUT|SW\d*|LX\d*|PG|PGOOD|INT\w*|IRQ|ALERT|FAULT|"
                    r"CLKOUT|MCO|SDO|BST|VREG_?OUT)$", re.I)
RX_IN = re.compile(r"(^|_)(IN\w*|EN\w*|CE|NRST|RST\w*|RESET\w*|BOOT\w*|RX|RXD\w*|DI|DIN|FB|SS|SDI|CS\w*|"
                   r"NCS|STBY|STANDBY|SHDN|MODE|SEL\w*|ADDR\w*|A\d|TRIG|SYNC|CLKIN|XTAL_?IN|OSC_?IN)$", re.I)
RX_BIDIR = re.compile(r"^(P[A-Z]\d+\w*|GPIO\d+\w*|IO\d+\w*|SDA|SCL|D\d+|DQ\d*|USB_?D[PM\+\-]|D[+-]|CAN\w*|SWDIO|SWCLK)$",
                      re.I)


def infer_type(name: str, vendor: str = "unspecified") -> str:
    n = name.strip()
    if RX_NC.match(n):
        return "no_connect"
    if RX_GND.match(n) or RX_PWR.match(n):
        return "power_in"
    if vendor and vendor not in ("unspecified",):
        return vendor
    if RX_BIDIR.match(n):
        return "bidirectional"
    if RX_OUT.search(n):
        return "output"
    if RX_IN.search(n):
        return "input"
    return "passive"


def _side_class(p: PinDef) -> str:
    n = p.name
    if RX_GND.match(n) or n.upper() in ("EP", "EPAD", "PAD", "TAB") and "GND" in n.upper():
        return "bottom"
    if RX_PWR.match(n) and p.etype == "power_in":
        return "top"
    if p.etype == "no_connect":
        return "nc"
    if p.etype == "output" or p.etype == "power_out":
        return "right"
    if p.etype == "input":
        return "left"
    return "other"


# ---------------------------------------------------------------------------
# common symbol skeleton
# ---------------------------------------------------------------------------
def _prop(key, value, x, y, hide=False, justify=None):
    n = ["property", key, value, ["at", float(x), float(y), 0], ["show_name", Sym("no")],
         ["do_not_autoplace", Sym("no")]]
    if hide:
        n.append(["hide", Sym("yes")])
    eff = ["effects", ["font", ["size", FONT, FONT]]]
    if justify:
        eff.append(["justify", Sym(justify)])
    n.append(eff)
    return n


def _pin_node(p: PinDef, x, y, angle, length=GRID):
    n = ["pin", Sym(p.etype), Sym(p.shape), ["at", float(x), float(y), int(angle)], ["length", float(length)]]
    if p.hidden:
        n.append(["hide", Sym("yes")])
    n.append(["name", p.name or "~", ["effects", ["font", ["size", FONT, FONT]]]])
    n.append(["number", p.number, ["effects", ["font", ["size", FONT, FONT]]]])
    return n


def _symbol(name, ref, props_xy, units: list[tuple[list, list]], pin_name_offset=1.016,
            hide_pin_numbers=False, hide_pin_names=False) -> str:
    (rx, ry, rj), (vx, vy, vj) = props_xy
    data = ["symbol", name]
    if hide_pin_numbers:
        data.append(["pin_numbers", ["hide", Sym("yes")]])
    pn = ["pin_names", ["offset", float(pin_name_offset)]]
    if hide_pin_names:
        pn.append(["hide", Sym("yes")])
    data.append(pn)
    data += [["exclude_from_sim", Sym("no")], ["in_bom", Sym("yes")], ["on_board", Sym("yes")],
             ["in_pos_files", Sym("yes")], ["duplicate_pin_numbers_are_jumpers", Sym("no")]]
    data.append(_prop("Reference", ref, rx, ry, justify=rj))
    data.append(_prop("Value", name, vx, vy, justify=vj))
    data.append(_prop("Footprint", "", 0, 0, hide=True))
    data.append(_prop("Datasheet", "", 0, 0, hide=True))
    data.append(_prop("Description", "", 0, 0, hide=True))
    for i, (graphics, pins) in enumerate(units, start=1):
        if graphics:
            data.append(["symbol", f"{name}_{i}_0" if len(units) > 1 else f"{name}_0_1", *graphics])
        if pins:
            data.append(["symbol", f"{name}_{i}_1", *pins])
    data.append(["embedded_fonts", Sym("no")])
    return dumps(data)


def _stroke(w=0.254):
    return ["stroke", ["width", float(w)], ["type", Sym("default")]]


def _fill(kind):
    return ["fill", ["type", Sym(kind)]]


# ---------------------------------------------------------------------------
# 1) faithful conversion
# ---------------------------------------------------------------------------
def convert_symbol(sym: EeSymbol, name: str, ref: str, pin_number_attr: str = "number") -> SymbolResult:
    notes: list[str] = []
    units = []
    allpins: list[PinDef] = []
    for u in sym.units:
        # global shift so pins land on 1.27 grid
        dx = dy = 0.0
        if u.pins:
            p0 = u.pins[0]
            kx, ky = (p0.x - u.ox) * U, -(p0.y - u.oy) * U
            dx, dy = snap(kx, FONT) - kx, snap(ky, FONT) - ky

        def P(x, y):
            return round((x - u.ox) * U + dx, 4), round(-(y - u.oy) * U + dy, 4)

        graphics = []
        rects = [s for s in u.shapes if s.kind == "rect"]
        biggest = max(rects, key=lambda s: s.data["w"] * s.data["h"], default=None)
        for s in u.shapes:
            d = s.data
            if s.kind == "rect":
                a = P(d["x"], d["y"])
                b = P(d["x"] + d["w"], d["y"] + d["h"])
                graphics.append(["rectangle", ["start", *a], ["end", *b], _stroke(),
                                 _fill("background" if s is biggest or d["fill"] else "none")])
            elif s.kind == "ellipse":
                c = P(d["cx"], d["cy"])
                if abs(d["rx"] - d["ry"]) < 1e-6:
                    graphics.append(["circle", ["center", *c], ["radius", round(d["rx"] * U, 4)], _stroke(),
                                     _fill("outline" if d["fill"] else "none")])
                else:
                    pts = [P(d["cx"] + d["rx"] * math.cos(t * math.pi / 12), d["cy"] + d["ry"] * math.sin(t * math.pi / 12))
                           for t in range(25)]
                    graphics.append(["polyline", ["pts", *[["xy", *p] for p in pts]], _stroke(), _fill("none")])
            elif s.kind in ("polyline", "polygon"):
                pts = [P(*p) for p in d["pts"]]
                if s.kind == "polygon" and pts:
                    pts.append(pts[0])
                graphics.append(["polyline", ["pts", *[["xy", *p] for p in pts]], _stroke(),
                                 _fill("outline" if d["fill"] else "none")])
            elif s.kind in ("path", "arc"):
                pts: list = []
                for seg in parse_path(d["d"]):
                    if seg[0] in ("M", "L"):
                        if seg[0] == "M" and len(pts) > 1:
                            graphics.append(["polyline", ["pts", *[["xy", *p] for p in pts]], _stroke(), _fill("none")])
                            pts = []
                        pts.append(P(seg[1], seg[2]))
                    elif seg[0] == "A":
                        _, rx, ry, rot, la, sw, x2, y2, x1, y1 = seg
                        ap = arc_points(x1, y1, rx, ry, rot, la, sw, x2, y2)
                        if ap and s.kind == "arc" and len(pts) <= 1:
                            graphics.append(["arc", ["start", *P(*ap[0])], ["mid", *P(*ap[1])], ["end", *P(*ap[2])],
                                             _stroke(), _fill("none")])
                            pts = [P(x2, y2)]
                        elif ap:
                            cx, cy, rad, dt = ap[3]
                            t1 = math.atan2(y1 - cy, x1 - cx)
                            n = max(4, int(abs(dt) / (math.pi / 12)))
                            pts += [P(cx + rad * math.cos(t1 + dt * k / n), cy + rad * math.sin(t1 + dt * k / n))
                                    for k in range(1, n + 1)]
                    elif seg[0] == "Z" and pts:
                        pts.append(pts[0])
                if len(pts) > 1:
                    graphics.append(["polyline", ["pts", *[["xy", *p] for p in pts]], _stroke(),
                                     _fill("outline" if d.get("fill") else "none")])
        pins = []
        for p in u.pins:
            x, y = P(p.x, p.y)
            sx, sy = snap(x, FONT), snap(y, FONT)
            if abs(sx - x) > 0.01 or abs(sy - y) > 0.01:
                notes.append(f"Pin {p.number} snapped to 50 mil grid")
            ang = (p.rotation + 180) % 360
            shape = "inverted_clock" if (p.inverted and p.clock) else "inverted" if p.inverted else "clock" if p.clock else "line"
            num = p.number if pin_number_attr == "number" else p.spice_number
            pd = PinDef(num, p.name, infer_type(p.name, p.etype), hidden=not p.visible, shape=shape)
            allpins.append(pd)
            pins.append(_pin_node(pd, sx, sy, ang, round(p.length * U, 4)))
        units.append((graphics, pins))
    # property positions above/below graphics bbox
    ys = []
    xs = []
    for g, ps in units:
        for item in g + ps:
            for sub in item:
                if isinstance(sub, list) and sub and sub[0] in ("start", "end", "at", "center"):
                    xs.append(sub[1])
                    ys.append(sub[2])
                if isinstance(sub, list) and sub and sub[0] == "pts":
                    for xy in sub[1:]:
                        xs.append(xy[1])
                        ys.append(xy[2])
    top = snap(max(ys) + 1.27, FONT) if ys else 2.54
    bot = snap(min(ys) - 1.27, FONT) if ys else -2.54
    left = snap(min(xs), FONT) if xs else 0
    text = _symbol(name, ref, ((left, top, "left"), (left, bot, "left")), units)
    return SymbolResult(name, text, "converted", allpins, notes)


# ---------------------------------------------------------------------------
# 2) clean KLC-style regeneration from the pin table
# ---------------------------------------------------------------------------
def _natkey(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _group_key(name: str) -> str:
    m = re.match(r"([A-Za-z]+)", name)
    return (m.group(1).upper() if m else "#")[:4]


def clean_symbol(pins: list[PinDef], name: str, ref: str) -> SymbolResult:
    notes = []
    # stack same-named pins (not NC)
    by_name: dict[str, list[PinDef]] = {}
    for p in pins:
        key = p.name.upper() if p.etype != "no_connect" and p.name not in ("", "~") else f"__{p.number}"
        by_name.setdefault(key, []).append(p)
    slots: dict[str, list[list[PinDef]]] = {"top": [], "bottom": [], "left": [], "right": [], "nc": [], "other": []}
    for key, group in by_name.items():
        group.sort(key=lambda q: _natkey(q.number))
        side = _side_class(group[0])
        slots[side].append(group)
    for s in slots.values():
        s.sort(key=lambda g: _natkey(g[0].name or g[0].number))
    # distribute "other" by prefix groups, balancing left/right
    groups: dict[str, list[list[PinDef]]] = {}
    for g in slots["other"]:
        groups.setdefault(_group_key(g[0].name), []).append(g)
    left, right = list(slots["left"]), list(slots["right"])
    for k, gs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        target = left if len(left) <= len(right) else right
        if target and gs:
            target.append(None)  # spacer between groups
        target.extend(gs)
    if slots["nc"]:
        right.append(None)
        right.extend(slots["nc"])
    top, bottom = slots["top"], slots["bottom"]
    # trim leading spacers
    for side in (left, right):
        while side and side[0] is None:
            side.pop(0)

    def nlen(g):
        return len(g[0].name) if g else 0

    cw = 1.0  # approx char width at 1.27mm
    lw = max((nlen(g) for g in left if g), default=0) * cw
    rw = max((nlen(g) for g in right if g), default=0) * cw
    W = max(lw + rw + 2 * GRID, (max(len(top), len(bottom)) + 1) * GRID, 3 * GRID)
    if top or bottom:
        # vertical top/bottom pin names run into the body near x=0: keep side names clear of them
        span = max(len(top), len(bottom)) * GRID
        W = max(W, 2 * max(lw, rw) + span + 2 * GRID)
    tw = max((nlen(g) for g in top), default=0) * cw
    bw = max((nlen(g) for g in bottom), default=0) * cw
    H = max((max(len(left), len(right)) + 1) * GRID, tw + bw + 2 * GRID, 3 * GRID)
    W = math.ceil(W / (2 * GRID)) * 2 * GRID
    H = math.ceil(H / (2 * GRID)) * 2 * GRID
    hw, hh = W / 2, H / 2

    pin_nodes = []

    def place(group, x, y, ang):
        for i, p in enumerate(group):
            q = PinDef(p.number, p.name, p.etype, p.hidden, p.shape)
            if i > 0:  # stacked duplicate
                q.hidden = True
                q.etype = "passive" if p.etype == "power_in" else p.etype
            pin_nodes.append(_pin_node(q, x, y, ang))

    for i, g in enumerate(left):
        if g:
            place(g, -hw - GRID, hh - GRID * (i + 1), 0)
    for i, g in enumerate(right):
        if g:
            place(g, hw + GRID, hh - GRID * (i + 1), 180)
    for i, g in enumerate(top):
        place(g, (i - len(top) // 2) * GRID, hh + GRID, 270)
    for i, g in enumerate(bottom):
        place(g, (i - len(bottom) // 2) * GRID, -hh - GRID, 90)
    stacked = sum(len(g) - 1 for gs in (left, right, top, bottom) for g in gs if g)
    if stacked:
        notes.append(f"Stacked {stacked} duplicate pin(s) (hidden, KLC S4.3)")
    body = [["rectangle", ["start", -hw, hh], ["end", hw, -hh], _stroke(), _fill("background")]]
    ref_y = hh + (2 * GRID + FONT if top else FONT)
    val_y = -hh - (2 * GRID + FONT if bottom else FONT)
    text = _symbol(name, ref, ((-hw, ref_y, "left"), (-hw, val_y, "left")), [(body, pin_nodes)])
    return SymbolResult(name, text, "clean", pins, notes)


# ---------------------------------------------------------------------------
# 3) templates (stock KiCad symbols, pins remapped)
# ---------------------------------------------------------------------------
NAME_ALIASES = {
    "K": {"K", "CATHODE", "KATHODE", "C", "-"}, "A": {"A", "ANODE", "+"},
    "G": {"G", "GATE"}, "D": {"D", "DRAIN"}, "S": {"S", "SOURCE"},
    "B": {"B", "BASE"}, "C": {"C", "COLLECTOR"}, "E": {"E", "EMITTER"},
}


def choose_template(prefix: str, n_pins: int, description: str, pins: list[PinDef]) -> str | None:
    d = (description or "").lower()
    names = {p.name.upper() for p in pins}
    if prefix == "RES" and n_pins == 2:
        return "R"
    if prefix == "CAP" and n_pins == 2:
        if any(w in d for w in ("tantalum", "electrolytic", "polymer")) or names & {"+", "-"}:
            return "C_Polarized"
        return "C"
    if prefix == "IND" and n_pins == 2:
        return "L"
    if prefix == "FB" and n_pins == 2:
        return "FerriteBead"
    if prefix == "FUS" and n_pins == 2:
        return "Polyfuse" if ("ptc" in d or "resettable" in d) else "Fuse"
    if prefix == "LED" and n_pins == 2:
        return "LED"
    if prefix == "DIO" and n_pins == 2:
        return "D_Zener" if "zener" in d else "D_Schottky" if "schottky" in d else "D"
    if prefix == "TVS" and n_pins == 2:
        return "D_TVS"
    if prefix == "OSC" and n_pins == 2:
        return "Crystal"
    if prefix == "OSC" and n_pins == 4 and sum(1 for p in pins if RX_GND.match(p.name) or p.name.upper() in ("GND", "G")) == 2:
        return "Crystal_GND24"
    if prefix == "BJT" and n_pins == 3:
        return "Q_PNP" if "pnp" in d else "Q_NPN"
    if prefix == "FET" and len({p.name.upper()[:1] for p in pins}) <= 3 and names and all(
            n[:1] in "GDS" for n in names):
        return "Q_PMOS" if ("p-channel" in d or "p-ch" in d or "pmos" in d) else "Q_NMOS"
    return None


def template_symbol(stock_text: str, stock_name: str, name: str, pins: list[PinDef], ref: str) -> SymbolResult | None:
    """Remap a stock template's pins onto the vendor pins. Returns None if impossible."""
    from ..kicad.symbols import _wrap_lib, SymbolLib, symbol_info
    notes = []
    text = rename_symbol_text(stock_text, stock_name, name)
    doc = Doc(_wrap_lib(text))
    sym = next(doc.top.children("symbol"))
    tpins = [(sub, p) for sub in sym.children("symbol") for p in sub.children("pin")]
    tnames = []
    for _, p in tpins:
        nm = p.child("name").arg(0, "") if p.child("name") else ""
        num = p.child("number").arg(0, "") if p.child("number") else ""
        tnames.append((nm, num))
    mapping: dict[int, list[PinDef]] = {}
    unassigned = list(pins)
    # by name aliases
    for i, (nm, num) in enumerate(tnames):
        key = nm.upper() if nm not in ("~", "") else num.upper()
        aliases = NAME_ALIASES.get(key, {key})
        for p in list(unassigned):
            if p.name.upper() in aliases:
                mapping.setdefault(i, []).append(p)
                unassigned.remove(p)
    # crystals: GND pins
    if unassigned:
        for i, (nm, num) in enumerate(tnames):
            if nm.upper() == "G" and i not in mapping:
                g = [p for p in unassigned if RX_GND.match(p.name) or p.name.upper() in ("GND", "G")]
                if g:
                    mapping[i] = [g[0]]
                    unassigned.remove(g[0])
    # by order for symmetric parts
    if unassigned:
        free = [i for i in range(len(tnames)) if i not in mapping]
        unassigned.sort(key=lambda q: _natkey(q.number))
        if len(free) == len(unassigned) and all(nm in ("~", "") or nm.isdigit() or nm in ("K", "A") for nm, _ in
                                                  (tnames[i] for i in free)):
            for i, p in zip(free, unassigned):
                mapping[i] = [p]
            if any(tnames[i][0] in ("K", "A") for i in free):
                notes.append("Polarity assumed pin 1 = cathode - verify against datasheet")
            unassigned = []
    if unassigned or len(mapping) != len(tnames):
        return None
    for i, (sub, p) in enumerate(tpins):
        vp = mapping[i]
        numnode = p.child("number")
        doc.set_atom(numnode.atom_item(0), vp[0].number, quoted=True)
        for extra in vp[1:]:
            ptxt = doc.slice(p)
            ptxt = re.sub(r'\(number "[^"]*"', f'(number "{escape(extra.number)}"', ptxt, count=1)
            ptxt = ptxt.replace("(pin ", "(pin ", 1)
            ptxt = re.sub(r"^\(pin (\w+) (\w+)", r"(pin passive \2", ptxt)
            ptxt = re.sub(r"\(length ([\d.]+)\)", r"(length \1)\n(hide yes)", ptxt, count=1)
            doc.insert_after(p, ptxt)
    if any(len(v) > 1 for v in mapping.values()):
        notes.append("Stacked multiple package pins onto one symbol pin")
    doc.commit()
    sym = next(doc.top.children("symbol"))
    for pr in sym.children("property"):
        if pr.arg(0) == "Reference":
            doc.set_atom(pr.atom_item(1), ref, quoted=True)
        if pr.arg(0) in ("Description", "ki_keywords", "ki_fp_filters", "Footprint", "Datasheet"):
            doc.set_atom(pr.atom_item(1), "", quoted=True)
    doc.commit()
    sym = next(doc.top.children("symbol"))
    for pr in list(sym.children("property")):
        if pr.arg(0) in ("ki_fp_filters",):
            doc.delete(pr)
    doc.commit()
    from ..kicad.sexpr import reindent
    out = reindent(doc.slice(next(doc.top.children("symbol"))), "")
    return SymbolResult(name, out, f"template:{stock_name}", pins, notes)
