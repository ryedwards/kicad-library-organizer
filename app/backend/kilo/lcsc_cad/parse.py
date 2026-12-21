"""Parse EasyEDA (std) component JSON into typed models.

Units: EasyEDA canvas units are 10 mil (0.254 mm) for both symbols and
footprints.  Y axis points down in both.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

U = 0.254  # mm per EasyEDA unit

ELECTRIC = {"0": "unspecified", "1": "input", "2": "output", "3": "bidirectional", "4": "power_in"}


def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- symbol
@dataclass
class EePin:
    number: str          # displayed pin number
    spice_number: str    # settings pin number
    name: str
    etype: str
    x: float             # connection point (EasyEDA units)
    y: float
    rotation: int        # EasyEDA: 0 = pin on right side pointing right
    length: float
    visible: bool = True
    name_visible: bool = True
    inverted: bool = False
    clock: bool = False


@dataclass
class EeShape:
    kind: str            # rect, ellipse, polyline, polygon, path, arc, text
    data: dict


@dataclass
class EeSymbolUnit:
    ox: float
    oy: float
    pins: list[EePin] = field(default_factory=list)
    shapes: list[EeShape] = field(default_factory=list)


@dataclass
class EeSymbol:
    units: list[EeSymbolUnit]
    prefix: str
    name: str
    para: dict


def _pin(s: str) -> EePin | None:
    segs = s.split("^^")
    head = segs[0].split("~")
    if len(head) < 7:
        return None
    x, y = _f(head[4]), _f(head[5])
    rot = int(_f(head[6])) % 360
    length = 10.0
    if len(segs) > 2:
        path = segs[2].split("~")[0]
        m = re.search(r"[hHvV]\s*(-?\d*\.?\d+)", path)
        if m:
            length = abs(float(m.group(1)))
        else:
            nums = [float(n) for n in re.findall(r"-?\d*\.?\d+", path)]
            if len(nums) >= 4:
                length = ((nums[2] - nums[0]) ** 2 + (nums[3] - nums[1]) ** 2) ** 0.5
    name = num = ""
    name_vis = True
    if len(segs) > 3:
        ns = segs[3].split("~")
        name = ns[4] if len(ns) > 4 else ""
        name_vis = ns[0] == "1"
    if len(segs) > 4:
        us = segs[4].split("~")
        num = us[4] if len(us) > 4 else ""
    inverted = len(segs) > 5 and segs[5].split("~")[0] == "1"
    clock = len(segs) > 6 and segs[6].split("~")[0] == "1"
    return EePin(
        number=(num or head[3]).strip(), spice_number=head[3].strip(), name=name.strip(),
        etype=ELECTRIC.get(head[2], "unspecified"), x=x, y=y, rotation=rot, length=length,
        visible=head[1] != "none", name_visible=name_vis, inverted=inverted, clock=clock,
    )


def _sym_unit(ds: dict) -> EeSymbolUnit:
    head = ds.get("head", {})
    u = EeSymbolUnit(ox=_f(head.get("x")), oy=_f(head.get("y")))
    for s in ds.get("shape", []):
        t = s.split("~", 1)[0]
        f = s.split("~")
        try:
            if t == "P":
                p = _pin(s)
                if p:
                    u.pins.append(p)
            elif t == "R":
                rx, ry = _f(f[3]), _f(f[4])
                u.shapes.append(EeShape("rect", {"x": _f(f[1]), "y": _f(f[2]), "w": _f(f[5]), "h": _f(f[6]),
                                                 "rx": rx, "fill": f[10] not in ("none", "")}))
            elif t == "E":
                u.shapes.append(EeShape("ellipse", {"cx": _f(f[1]), "cy": _f(f[2]), "rx": _f(f[3]), "ry": _f(f[4]),
                                                    "fill": f[8] not in ("none", "")}))
            elif t in ("PL", "PG"):
                nums = [float(n) for n in f[1].split()]
                pts = list(zip(nums[0::2], nums[1::2]))
                u.shapes.append(EeShape("polygon" if t == "PG" else "polyline",
                                        {"pts": pts, "fill": len(f) > 5 and f[5] not in ("none", "")}))
            elif t == "PT":
                u.shapes.append(EeShape("path", {"d": f[1], "fill": len(f) > 5 and f[5] not in ("none", "")}))
            elif t == "A":
                u.shapes.append(EeShape("arc", {"d": f[1], "fill": len(f) > 6 and f[6] not in ("none", "")}))
            elif t == "T":
                u.shapes.append(EeShape("text", {"x": _f(f[2]), "y": _f(f[3]), "rot": _f(f[4]), "text": f[12] if len(f) > 12 else "",
                                                 "size": f[7] if len(f) > 7 else ""}))
        except (IndexError, ValueError):
            continue
    return u


def parse_symbol(result: dict) -> EeSymbol:
    ds = result["dataStr"]
    para = ds.get("head", {}).get("c_para", {})
    units: list[EeSymbolUnit] = []
    subs = result.get("subparts") or []
    if subs:
        for sp in subs:
            units.append(_sym_unit(sp["dataStr"]))
    else:
        units.append(_sym_unit(ds))
    return EeSymbol(units=units, prefix=para.get("pre", "U?").rstrip("?"), name=result.get("title", ""), para=para)


# ---------------------------------------------------------------- footprint
@dataclass
class EePad:
    shape: str
    x: float
    y: float
    w: float
    h: float
    layer: str
    number: str
    hole_r: float
    points: list[tuple[float, float]]
    rotation: float
    hole_len: float
    plated: bool


@dataclass
class Ee3D:
    uuid: str
    title: str
    origin: tuple[float, float]
    z: float
    rotation: tuple[float, float, float]
    outline_bbox: tuple[float, float, float, float] | None


@dataclass
class EeFootprint:
    name: str
    ox: float
    oy: float
    pads: list[EePad] = field(default_factory=list)
    tracks: list[dict] = field(default_factory=list)      # {layer, width, pts}
    arcs: list[dict] = field(default_factory=list)        # {layer, width, d}
    circles: list[dict] = field(default_factory=list)     # {layer, width, cx, cy, r}
    rects: list[dict] = field(default_factory=list)
    regions: list[dict] = field(default_factory=list)     # {layer, d, type}
    holes: list[dict] = field(default_factory=list)       # {x, y, r}
    model: Ee3D | None = None
    para: dict = field(default_factory=dict)
    is_smd: bool = True


def parse_footprint(result: dict) -> EeFootprint:
    pd = result["packageDetail"]
    ds = pd["dataStr"]
    head = ds.get("head", {})
    fp = EeFootprint(name=pd.get("title", "footprint"), ox=_f(head.get("x")), oy=_f(head.get("y")),
                     para=head.get("c_para", {}))
    for s in ds.get("shape", []):
        t = s.split("~", 1)[0]
        f = s.split("~")
        try:
            if t == "PAD":
                nums = [float(n) for n in f[10].split()] if len(f) > 10 and f[10].strip() else []
                fp.pads.append(EePad(
                    shape=f[1], x=_f(f[2]), y=_f(f[3]), w=_f(f[4]), h=_f(f[5]), layer=f[6],
                    number=f[8].strip(), hole_r=_f(f[9]), points=list(zip(nums[0::2], nums[1::2])),
                    rotation=_f(f[11]), hole_len=_f(f[13]) if len(f) > 13 else 0.0,
                    plated=(f[15] != "N") if len(f) > 15 else True,
                ))
            elif t == "TRACK":
                nums = [float(n) for n in f[4].split()]
                fp.tracks.append({"width": _f(f[1]), "layer": f[2], "pts": list(zip(nums[0::2], nums[1::2]))})
            elif t == "ARC":
                fp.arcs.append({"width": _f(f[1]), "layer": f[2], "d": f[4]})
            elif t == "CIRCLE":
                fp.circles.append({"cx": _f(f[1]), "cy": _f(f[2]), "r": _f(f[3]), "width": _f(f[4]), "layer": f[5]})
            elif t == "RECT":
                fp.rects.append({"x": _f(f[1]), "y": _f(f[2]), "w": _f(f[3]), "h": _f(f[4]), "layer": f[5],
                                 "width": _f(f[8]) if len(f) > 8 else 0.0})
            elif t == "SOLIDREGION":
                fp.regions.append({"layer": f[1], "d": f[3], "type": f[4] if len(f) > 4 else "solid"})
            elif t == "HOLE":
                fp.holes.append({"x": _f(f[1]), "y": _f(f[2]), "r": _f(f[3])})
            elif t == "VIA":
                fp.holes.append({"x": _f(f[1]), "y": _f(f[2]), "r": _f(f[5]), "plated": True, "dia": _f(f[3])})
            elif t == "SVGNODE":
                node = json.loads(s.split("~", 1)[1])
                a = node.get("attrs", {})
                if a.get("c_etype") != "outline3D":
                    continue
                pts = []
                for ch in node.get("childNodes", []):
                    p = ch.get("attrs", {}).get("points", "")
                    vals = [float(v) for v in re.findall(r"-?\d*\.?\d+", p)]
                    pts += list(zip(vals[0::2], vals[1::2]))
                bbox = (min(p[0] for p in pts), min(p[1] for p in pts),
                        max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None
                ox, oy = (a.get("c_origin", "0,0").split(",") + ["0"])[:2]
                rot = tuple(_f(v) for v in (a.get("c_rotation", "0,0,0").split(",") + ["0", "0"])[:3])
                fp.model = Ee3D(uuid=a.get("uuid", ""), title=a.get("title", ""), origin=(_f(ox), _f(oy)),
                                z=_f(a.get("z")), rotation=rot, outline_bbox=bbox)
        except (IndexError, ValueError, json.JSONDecodeError):
            continue
    fp.is_smd = not any(p.hole_r > 0 for p in fp.pads)
    return fp
