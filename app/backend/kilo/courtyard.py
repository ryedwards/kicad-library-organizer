"""Courtyard checks and generation for footprints.

A courtyard (F.CrtYd) is the keep-out DRC uses to stop parts overlapping. Footprints converted by
older EasyEDA tools never have one. KiLO generates an IPC-7351-style rectangle: the union of the
copper pads and the body outline (F.Fab, else F.SilkS), grown by a clearance and snapped outward to
a 0.01 mm grid. Every footprint written into the library goes through ensure(), so no import path
can add one without a courtyard.
"""
from __future__ import annotations

import math
import re
import uuid

from .kicad.sexpr import Doc, Node, reindent

LINE_W = 0.05
GRID = 0.01


def clearance(name: str) -> float:
    """KLC courtyard clearance: 0.5 mm connectors, 1.0 BGA, 0.15 tiny chips, else 0.25."""
    n = name.upper()
    if "BGA" in n:
        return 1.0
    if re.search(r"(CONN|USB|RJ\d|JST|HEADER|PINHEADER|SOCKET|TERMINAL|BARREL|SMA|U\.FL|MOLEX|DB\d)", n):
        return 0.5
    if re.search(r"_(01005|0201|0402)_", f"_{n}_"):
        return 0.15
    return 0.25


def _f(n: Node | None, i: int, d: float = 0.0) -> float:
    try:
        return float(n.arg(i, str(d))) if n is not None else d
    except ValueError:
        return d


def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    # KiCad angles are counter-clockwise with Y pointing down
    a = math.radians(-deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def _pad_points(pad: Node) -> list[tuple[float, float]]:
    at, size = pad.child("at"), pad.child("size")
    px, py, ang = _f(at, 0), _f(at, 1), _f(at, 2)
    w, h = _f(size, 0), _f(size, 1)
    local = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    drill = pad.child("drill")
    if drill is not None:  # oval/round holes can be larger than the copper on NPTH pads
        nums = [float(a) for a in drill.atoms() if re.fullmatch(r"-?\d+(\.\d+)?", a)]
        if nums:
            dw = nums[0]
            dh = nums[1] if len(nums) > 1 else dw
            local += [(-dw / 2, -dh / 2), (dw / 2, dh / 2)]
    prims = pad.child("primitives")
    if prims is not None:
        for g in prims.children():
            wd = _f(g.child("width"), 0) / 2
            for k in ("start", "end", "center", "mid"):
                c = g.child(k)
                if c is not None:
                    local += [(_f(c, 0) - wd, _f(c, 1) - wd), (_f(c, 0) + wd, _f(c, 1) + wd)]
            pts = g.child("pts")
            for xy in pts.children("xy") if pts is not None else []:
                local.append((_f(xy, 0), _f(xy, 1)))
    out = []
    for lx, ly in local:
        rx, ry = _rot(lx, ly, ang)
        out.append((px + rx, py + ry))
    return out


def _graphic_points(g: Node) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    if g.name == "fp_circle":
        c, e = g.child("center"), g.child("end")
        if c is not None and e is not None:
            r = math.dist((_f(c, 0), _f(c, 1)), (_f(e, 0), _f(e, 1)))
            pts += [(_f(c, 0) - r, _f(c, 1) - r), (_f(c, 0) + r, _f(c, 1) + r)]
        return pts
    for k in ("start", "end", "mid"):
        c = g.child(k)
        if c is not None:
            pts.append((_f(c, 0), _f(c, 1)))
    p = g.child("pts")
    for xy in p.children("xy") if p is not None else []:
        pts.append((_f(xy, 0), _f(xy, 1)))
    return pts


def _layer(g: Node) -> str:
    lay = g.child("layer")
    return (lay.arg(0, "") or "") if lay is not None else ""


GRAPHICS = ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly")


def has_courtyard(root: Node) -> bool:
    return any(_layer(g).endswith("CrtYd") for g in root.children() if g.name in GRAPHICS)


def _bbox(pts):
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def pads_bbox(root: Node):
    return _bbox([p for pad in root.children("pad") for p in _pad_points(pad)])


def courtyard_bbox(root: Node):
    return _bbox([p for g in root.children() if g.name in GRAPHICS and _layer(g).endswith("CrtYd")
                  for p in _graphic_points(g)])


def fab_bbox(root: Node):
    """The F.Fab drawing alone: on KiCad and vendor footprints, the component body's outline."""
    return _bbox([p for g in root.children() if g.name in GRAPHICS and _layer(g).endswith("Fab")
                  for p in _graphic_points(g)])


def body_bbox(root: Node):
    """Body outline: Fab and silkscreen together (converted footprints often draw only part of one)."""
    gs = [g for g in root.children() if g.name in GRAPHICS]
    used = [side for side in ("Fab", "SilkS") if any(_layer(g).endswith(side) for g in gs)]
    pts = [p for g in gs if _layer(g).endswith(("Fab", "SilkS")) for p in _graphic_points(g)]
    return (_bbox(pts), "+".join(used)) if pts else (None, None)


def compute(root: Node) -> dict | None:
    """The courtyard rectangle KiLO would draw, or None if the footprint has no pads or body."""
    pads = pads_bbox(root)
    body, src = body_bbox(root)
    boxes = [b for b in (pads, body) if b]
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes); y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes); y1 = max(b[3] for b in boxes)
    c = clearance(root.arg(0, ""))
    snap_lo = lambda v: math.floor(round(v / GRID, 6)) * GRID
    snap_hi = lambda v: math.ceil(round(v / GRID, 6)) * GRID
    pad_layers = [set(p.child("layers").atoms()) if p.child("layers") is not None else set() for p in root.children("pad")]
    on_back = bool(pad_layers) and all(ls and all(l.startswith("B.") for l in ls if l.endswith(".Cu")) and
                                       not any(l in ("F.Cu", "*.Cu") for l in ls) for ls in pad_layers)
    return {"start": (round(snap_lo(x0 - c), 2), round(snap_lo(y0 - c), 2)),
            "end": (round(snap_hi(x1 + c), 2), round(snap_hi(y1 + c), 2)),
            "clearance": c, "body_from": src, "layer": "B.CrtYd" if on_back else "F.CrtYd"}


def rect_text(cy: dict) -> str:
    (x0, y0), (x1, y1) = cy["start"], cy["end"]
    return (f"(fp_rect\n\t(start {x0:g} {y0:g})\n\t(end {x1:g} {y1:g})\n"
            f"\t(stroke\n\t\t(width {LINE_W:g})\n\t\t(type solid)\n\t)\n\t(fill no)\n"
            f"\t(layer \"{cy['layer']}\")\n\t(uuid \"{uuid.uuid4()}\")\n)")


def ensure(text: str) -> tuple[str, dict | None]:
    """Return footprint text with a courtyard; the dict describes what was added (None = already had one)."""
    doc = Doc(text)
    root = doc.top
    if has_courtyard(root):
        return text, None
    cy = compute(root)
    if cy is None:
        return text, None
    first_pad = next(root.children("pad"), None)
    graphics = [g for g in root.children() if g.name in GRAPHICS]
    if graphics:
        doc.insert_after(graphics[-1], rect_text(cy))
    elif first_pad is not None:
        doc.insert_after(first_pad, rect_text(cy))  # keeps it inside the footprint at the right depth
    else:
        doc.insert_before_close(root, rect_text(cy))
    return doc.commit(), cy


def regenerate(text: str) -> tuple[str, dict | None]:
    """Replace a courtyard that doesn't cover the pads (usually a body outline drawn on CrtYd)."""
    doc = Doc(text)
    root = doc.top
    if encloses(root) is not False:
        return text, None
    for g in root.children():
        if g.name in GRAPHICS and _layer(g).endswith("CrtYd"):
            doc.delete(g)
    out, cy = ensure(doc.commit())
    return out, cy


def fix(text: str) -> tuple[str, str | None, dict | None]:
    """Add a missing courtyard or replace one that's too small. Returns (text, 'added'|'replaced'|None, rect)."""
    out, cy = ensure(text)
    if cy:
        return out, "added", cy
    out, cy = regenerate(text)
    return (out, "replaced", cy) if cy else (text, None, None)


def copy_from(text: str, donor_text: str, tol: float = 0.01) -> tuple[str, bool]:
    """Copy the donor's courtyard graphics if both footprints have the same pad geometry (same origin)."""
    a, b = Doc(text).top, Doc(donor_text).top
    if has_courtyard(a) or not has_courtyard(b) or not same_pads(a, b, tol):
        return text, False
    doc = Doc(text)
    root = doc.top
    items = [g for g in b.children() if g.name in GRAPHICS and _layer(g).endswith("CrtYd")]
    body = "\n".join(reindent(Doc(donor_text).slice(g), "") for g in items)
    body = re.sub(r'\(uuid\s+"[^"]*"\)', lambda _: f'(uuid "{uuid.uuid4()}")', body)
    graphics = [g for g in root.children() if g.name in GRAPHICS]
    anchor = graphics[-1] if graphics else next(root.children("pad"), None)
    if anchor is None:
        doc.insert_before_close(root, body)
    else:
        doc.insert_after(anchor, body)
    return doc.commit(), True


def same_pads(a: Node, b: Node, tol: float = 0.01) -> bool:
    def key(root):
        out = []
        for p in root.children("pad"):
            at = p.child("at")
            out.append((round(_f(at, 0) / tol), round(_f(at, 1) / tol)))
        return sorted(out)
    ka, kb = key(a), key(b)
    return bool(ka) and ka == kb


def encloses(root: Node) -> bool | None:
    """Does the courtyard cover every pad? None when there is no courtyard."""
    cy, pads = courtyard_bbox(root), pads_bbox(root)
    if not cy or not pads:
        return None
    e = 0.005
    return cy[0] <= pads[0] + e and cy[1] <= pads[1] + e and cy[2] >= pads[2] - e and cy[3] >= pads[3] - e
