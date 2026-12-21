"""EasyEDA footprint -> normalized, KLC-style KiCad 10 footprint."""
from __future__ import annotations

import math
import re
import uuid as uuidlib
from dataclasses import dataclass, field

from ..kicad.sexpr import Sym, dumps, fmt_num
from ..kicad.footprints import FP_VERSION
from .geometry import arc_points, clip_segment_outside_rects, parse_path, rotate_pt
from .parse import U, EeFootprint, EePad

LAYER = {"1": "F.Cu", "2": "B.Cu", "3": "F.SilkS", "4": "B.SilkS", "5": "F.Paste", "6": "B.Paste",
         "7": "F.Mask", "8": "B.Mask", "13": "F.Fab", "14": "B.Fab", "99": "F.Fab", "101": "F.Fab"}

SILK_W = 0.12
FAB_W = 0.10
CRT_W = 0.05
SILK_CLEAR = 0.2
COURTYARD_EXCESS = 0.25


@dataclass
class FootprintResult:
    name: str
    text: str
    pads: list[dict]
    body_bbox: tuple[float, float, float, float]
    courtyard: tuple[float, float, float, float]
    origin: tuple[float, float]        # EasyEDA units
    notes: list[str] = field(default_factory=list)


def _r(v: float, nd=4) -> float:
    return round(v + 0.0, nd)


def _pad_extent(p: EePad) -> list[tuple[float, float]]:
    if p.shape == "POLYGON" and p.points:
        return p.points
    hw, hh = p.w / 2, p.h / 2
    pts = []
    for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
        rx, ry = rotate_pt(dx, dy, p.rotation)
        pts.append((p.x + rx, p.y + ry))
    return pts


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _natkey(s: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def build_footprint(fp: EeFootprint, name: str, *, description: str = "", tags: str = "",
                    datasheet: str = "", model_path: str | None = None,
                    model_xform: dict | None = None, pad_number_map: dict[str, str] | None = None) -> FootprintResult:
    notes: list[str] = []
    pads = list(fp.pads)
    if not pads:
        raise ValueError("footprint has no pads")

    # ---- origin
    all_pts = [pt for p in pads for pt in _pad_extent(p)]
    px0, py0, px1, py1 = _bbox(all_pts)
    if fp.is_smd:
        ox, oy = (px0 + px1) / 2, (py0 + py1) / 2
    else:
        p1 = next((p for p in pads if p.number == "1"), pads[0])
        ox, oy = p1.x, p1.y

    def mm(x, y):
        return _r((x - ox) * U), _r((y - oy) * U)

    items: list[list] = []
    pad_rects_mm: list[tuple[float, float, float, float]] = []
    pad_summ: list[dict] = []

    areas = sorted(p.w * p.h for p in pads if p.hole_r == 0)
    median = areas[len(areas) // 2] if areas else 0

    for p in sorted(pads, key=lambda q: _natkey(q.number)):
        num = (pad_number_map or {}).get(p.number, p.number)
        x, y = mm(p.x, p.y)
        w, h = _r(p.w * U), _r(p.h * U)
        ang = (-p.rotation) % 360
        ext = [mm(*pt) for pt in _pad_extent(p)]
        bx = _bbox(ext)
        pad_rects_mm.append(bx)
        th = p.hole_r > 0
        if th:
            kind = "thru_hole" if (p.plated and num) else "np_thru_hole"
            layers = ["*.Cu", "*.Mask"] if kind == "thru_hole" else ["*.Cu", "*.Mask"]
        else:
            kind = "smd"
            side = "B" if p.layer == "2" else "F"
            layers = [f"{side}.Cu", f"{side}.Mask", f"{side}.Paste"]
        shape = {"RECT": "rect", "OVAL": "oval", "ELLIPSE": "circle", "POLYGON": "custom"}.get(p.shape, "rect")
        if shape == "circle" and abs(w - h) > 1e-3:
            shape = "oval"
        node: list = ["pad", num, Sym(kind), Sym(shape), ["at", x, y] + ([float(_r(ang, 2))] if ang else [])]
        if shape == "custom":
            node.append(["size", 0.2, 0.2])
        else:
            node.append(["size", w, h])
        if th:
            d = _r(p.hole_r * 2 * U)
            if p.hole_len > 0 and abs(p.hole_len * U - d) > 0.01:
                L = _r(p.hole_len * U)
                node.append(["drill", Sym("oval"), *( (L, d) if w > h else (d, L) )])
            else:
                node.append(["drill", d])
        # paste windows for large exposed pads
        big = (not th and len(pads) >= 4 and w * h >= 2.5 and p.w * p.h >= 4 * max(median, 1e-9))
        if big:
            layers = [l for l in layers if not l.endswith("Paste")]
        node.append(["layers", *layers])
        if shape == "rect" and not th:
            node[3] = Sym("roundrect")
            node.append(["roundrect_rratio", _r(min(0.25, 0.25 / max(min(w, h), 1e-6)), 4)])
        if shape == "custom":
            rel = [(_r(px - x), _r(py - y)) for px, py in (mm(*pt) for pt in p.points)]
            # undo pad angle (primitives are in pad frame)
            if ang:
                rel = [tuple(_r(v) for v in rotate_pt(a, b, -ang)) for a, b in rel]
            node.append(["options", ["clearance", Sym("outline")], ["anchor", Sym("rect")]])
            node.append(["primitives", ["gr_poly", ["pts", *[["xy", a, b] for a, b in rel]],
                                        ["width", 0.0], ["fill", Sym("yes")]]])
        items.append(node)
        pad_summ.append({"number": num, "x": x, "y": y, "w": w, "h": h, "kind": kind, "angle": ang})
        if big:
            nx = max(1, math.ceil(w / 1.5))
            ny = max(1, math.ceil(h / 1.5))
            cw, ch = w / nx, h / ny
            for i in range(nx):
                for j in range(ny):
                    cx = x - w / 2 + cw * (i + 0.5)
                    cy = y - h / 2 + ch * (j + 0.5)
                    items.append(["pad", "", Sym("smd"), Sym("roundrect"), ["at", _r(cx), _r(cy)],
                                  ["size", _r(cw * 0.75), _r(ch * 0.75)], ["layers", "F.Paste"],
                                  ["roundrect_rratio", 0.25]])
            notes.append(f"Pad {num}: paste split into {nx}x{ny} windows (~56% coverage)")

    for hcl in fp.holes:
        x, y = mm(hcl["x"], hcl["y"])
        d = _r(hcl["r"] * 2 * U)
        if hcl.get("plated"):
            dia = _r(hcl.get("dia", hcl["r"] * 2) * U)
            items.append(["pad", "", Sym("thru_hole"), Sym("circle"), ["at", x, y], ["size", dia, dia],
                          ["drill", d], ["layers", "*.Cu", "*.Mask"]])
        else:
            items.append(["pad", "", Sym("np_thru_hole"), Sym("circle"), ["at", x, y], ["size", d, d],
                          ["drill", d], ["layers", "*.Cu", "*.Mask"]])
        pad_rects_mm.append((x - d / 2, y - d / 2, x + d / 2, y + d / 2))

    # ---- body bbox
    body = None
    if fp.model and fp.model.outline_bbox:
        b = fp.model.outline_bbox
        a, c = mm(b[0], b[1]), mm(b[2], b[3])
        body = (a[0], a[1], c[0], c[1])
    if body is None:
        pts = []
        for t in fp.tracks:
            if t["layer"] == "99":
                pts += [mm(*q) for q in t["pts"]]
        body = _bbox(pts) if pts else None
    pads_bb = _bbox([(r[0], r[1]) for r in pad_rects_mm] + [(r[2], r[3]) for r in pad_rects_mm])
    if body is None or (body[2] - body[0]) < 0.05:
        body = pads_bb
        notes.append("No body outline available - fab outline uses pad extents")

    # ---- silk (converted + cleaned)
    keepout = [(r[0] - SILK_CLEAR - SILK_W / 2, r[1] - SILK_CLEAR - SILK_W / 2,
                r[2] + SILK_CLEAR + SILK_W / 2, r[3] + SILK_CLEAR + SILK_W / 2) for r in pad_rects_mm]
    silk_segments: list[tuple] = []
    for t in fp.tracks:
        lay = LAYER.get(t["layer"])
        if lay not in ("F.SilkS", "B.SilkS"):
            continue
        pts = [mm(*q) for q in t["pts"]]
        for a, b in zip(pts, pts[1:]):
            silk_segments.append((lay, a, b))
    for a in fp.arcs:
        lay = LAYER.get(a["layer"])
        if lay not in ("F.SilkS", "B.SilkS"):
            continue
        for seg in parse_path(a["d"]):
            if seg[0] == "A":
                _, rx, ry, rot, la, sw, x2, y2, x1, y1 = seg
                ap = arc_points(x1, y1, rx, ry, rot, la, sw, x2, y2)
                if not ap:
                    continue
                cx, cy, rad, dt = ap[3]
                t1 = math.atan2(y1 - cy, x1 - cx)
                n = max(4, int(abs(dt) / (math.pi / 16)))
                ptsa = [mm(cx + rad * math.cos(t1 + dt * k / n), cy + rad * math.sin(t1 + dt * k / n)) for k in range(n + 1)]
                for p, q in zip(ptsa, ptsa[1:]):
                    silk_segments.append((lay, p, q))
    for c in fp.circles:
        lay = LAYER.get(c["layer"])
        if lay not in ("F.SilkS", "B.SilkS"):
            continue
        cx, cy = mm(c["cx"], c["cy"])
        r = c["r"] * U
        if any(k[0] <= cx <= k[2] and k[1] <= cy <= k[3] for k in keepout):
            continue
        items.append(["fp_circle", ["center", cx, cy], ["end", _r(cx + max(r, 0.05)), cy],
                      ["stroke", ["width", _r(max(c["width"] * U, SILK_W))], ["type", Sym("solid")]],
                      ["fill", Sym("no")], ["layer", lay]])
    dropped = 0
    for lay, a, b in silk_segments:
        parts = clip_segment_outside_rects(a, b, keepout, step=0.02)
        if not parts:
            dropped += 1
        for p, q in parts:
            items.append(["fp_line", ["start", _r(p[0]), _r(p[1])], ["end", _r(q[0]), _r(q[1])],
                          ["stroke", ["width", SILK_W], ["type", Sym("solid")]], ["layer", lay]])
    if dropped:
        notes.append(f"Removed {dropped} silk segment(s) overlapping pads")

    # pin-1 marker if silk has nothing near pin 1
    p1 = next((p for p in pad_summ if p["number"] == "1"), None)
    if p1 and len(pad_summ) >= 3:
        near = False
        for it in items:
            if it[0] in ("fp_line", "fp_circle") and it[-1][1] in ("F.SilkS",):
                pt = it[1][1:3]
                if math.dist(pt, (p1["x"], p1["y"])) < max(p1["w"], p1["h"]) + 1.2:
                    near = True
                    break
        if not near:
            cx0, cy0 = (pads_bb[0] + pads_bb[2]) / 2, (pads_bb[1] + pads_bb[3]) / 2
            dx, dy = p1["x"] - cx0, p1["y"] - cy0
            ew, eh = (p1["h"], p1["w"]) if p1["angle"] in (90, 270) else (p1["w"], p1["h"])
            if abs(dx) >= abs(dy):
                mx = p1["x"] + math.copysign(ew / 2 + SILK_CLEAR + 0.25, dx or -1)
                my = p1["y"]
            else:
                mx = p1["x"]
                my = p1["y"] + math.copysign(eh / 2 + SILK_CLEAR + 0.25, dy or -1)
            items.append(["fp_circle", ["center", _r(mx), _r(my)], ["end", _r(mx + 0.1), _r(my)],
                          ["stroke", ["width", 0.2], ["type", Sym("solid")]], ["fill", Sym("yes")], ["layer", "F.SilkS"]])
            notes.append("Added pin-1 silk marker")

    # ---- fab outline with pin-1 chamfer
    bx0, by0, bx1, by1 = (_r(v, 3) for v in body)
    bw, bh = bx1 - bx0, by1 - by0
    if p1 and len(pad_summ) >= 3:
        ch = _r(min(1.0, 0.25 * min(bw, bh)), 3)
        cx0, cy0 = (bx0 + bx1) / 2, (by0 + by1) / 2
        left = p1["x"] <= cx0
        top = p1["y"] <= cy0
        corners = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
        idx = {(True, True): 0, (False, True): 1, (False, False): 2, (True, False): 3}[(left, top)]
        poly = []
        for i, (x, y) in enumerate(corners):
            if i == idx:
                nx_ = corners[(i + 1) % 4]
                pv = corners[(i - 1) % 4]
                def toward(a, b, d):
                    L = math.dist(a, b) or 1
                    return (_r(a[0] + (b[0] - a[0]) * d / L), _r(a[1] + (b[1] - a[1]) * d / L))
                poly += [toward((x, y), pv, ch), toward((x, y), nx_, ch)]
            else:
                poly.append((x, y))
        items.append(["fp_poly", ["pts", *[["xy", a, b] for a, b in poly]],
                      ["stroke", ["width", FAB_W], ["type", Sym("solid")]], ["fill", Sym("no")], ["layer", "F.Fab"]])
    else:
        items.append(["fp_rect", ["start", bx0, by0], ["end", bx1, by1],
                      ["stroke", ["width", FAB_W], ["type", Sym("solid")]], ["fill", Sym("no")], ["layer", "F.Fab"]])

    # ---- courtyard
    cx0 = min(pads_bb[0], bx0) - COURTYARD_EXCESS
    cy0 = min(pads_bb[1], by0) - COURTYARD_EXCESS
    cx1 = max(pads_bb[2], bx1) + COURTYARD_EXCESS
    cy1 = max(pads_bb[3], by1) + COURTYARD_EXCESS
    cy = (math.floor(cx0 * 100) / 100, math.floor(cy0 * 100) / 100, math.ceil(cx1 * 100) / 100, math.ceil(cy1 * 100) / 100)
    items.append(["fp_rect", ["start", cy[0], cy[1]], ["end", cy[2], cy[3]],
                  ["stroke", ["width", CRT_W], ["type", Sym("solid")]], ["fill", Sym("no")], ["layer", "F.CrtYd"]])

    tsize = _r(max(0.25, min(1.0, min(bw, bh) * 0.4)), 2)
    items.append(["fp_text", Sym("user"), "${REFERENCE}", ["at", _r((bx0 + bx1) / 2), _r((by0 + by1) / 2), 0],
                  ["layer", "F.Fab"], ["effects", ["font", ["size", tsize, tsize], ["thickness", _r(tsize * 0.15, 3)]]]])

    def prop(k, v, at, layer, hide=False):
        n = ["property", k, v, ["at", *at], ["layer", layer]]
        if hide:
            n.append(["hide", Sym("yes")])
        n.append(["effects", ["font", ["size", 1.0, 1.0], ["thickness", 0.15]]])
        return n

    head = ["footprint", name,
            ["version", Sym(FP_VERSION)],
            ["generator", "kpl"],
            ["generator_version", "10.0"],
            ["layer", "F.Cu"],
            ["descr", description or name],
            ["tags", tags or name],
            prop("Reference", "REF**", (0.0, _r(cy[1] - 0.8), 0), "F.SilkS"),
            prop("Value", name, (0.0, _r(cy[3] + 0.8), 0), "F.Fab"),
            prop("Datasheet", datasheet or "", (0.0, 0.0, 0), "F.Fab", True),
            prop("Description", description or "", (0.0, 0.0, 0), "F.Fab", True),
            ["attr", Sym("smd" if fp.is_smd else "through_hole")],
            ["duplicate_pad_numbers_are_jumpers", Sym("no")]]
    data = head + items + [["embedded_fonts", Sym("no")]]
    if model_path:
        x = model_xform or {}
        data.append(["model", model_path,
                     ["offset", ["xyz", *[float(v) for v in x.get("offset", (0, 0, 0))]]],
                     ["scale", ["xyz", 1.0, 1.0, 1.0]],
                     ["rotate", ["xyz", *[float(v) for v in x.get("rotate", (0, 0, 0))]]]])
    text = dumps(data) + "\n"
    return FootprintResult(name=name, text=text, pads=pad_summ, body_bbox=(bx0, by0, bx1, by1),
                           courtyard=cy, origin=(ox, oy), notes=notes)
