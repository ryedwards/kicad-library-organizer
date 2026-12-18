"""Geometry helpers: SVG path parsing, SVG arc -> (start, mid, end), segment clipping."""
from __future__ import annotations

import math
import re

_CMD = re.compile(r"([MmLlHhVvAaZzCcQq])|(-?\d*\.?\d+(?:[eE][-+]?\d+)?)")


def path_tokens(d: str) -> list[str | float]:
    out: list[str | float] = []
    for m in _CMD.finditer(d.replace(",", " ")):
        out.append(m.group(1) if m.group(1) else float(m.group(2)))
    return out


def parse_path(d: str) -> list[tuple]:
    """Parse an SVG path into absolute segments:
    ('M', x, y) ('L', x, y) ('A', rx, ry, rot, large, sweep, x, y) ('Z',).
    Curves are approximated by their end points (rare in footprints)."""
    toks = path_tokens(d)
    segs: list[tuple] = []
    i = 0
    cmd = None
    cx = cy = 0.0
    sx = sy = 0.0

    def num():
        nonlocal i
        v = toks[i]
        i += 1
        return float(v)

    while i < len(toks):
        t = toks[i]
        if isinstance(t, str):
            cmd = t
            i += 1
            if cmd in "Zz":
                segs.append(("Z",))
                cx, cy = sx, sy
                continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        try:
            if c == "M":
                x, y = num(), num()
                if rel:
                    x, y = cx + x, cy + y
                segs.append(("M", x, y))
                cx, cy = sx, sy = x, y
                cmd = "l" if rel else "L"
            elif c == "L":
                x, y = num(), num()
                if rel:
                    x, y = cx + x, cy + y
                segs.append(("L", x, y))
                cx, cy = x, y
            elif c == "H":
                x = num()
                x = cx + x if rel else x
                segs.append(("L", x, cy))
                cx = x
            elif c == "V":
                y = num()
                y = cy + y if rel else y
                segs.append(("L", cx, y))
                cy = y
            elif c == "A":
                rx, ry, rot, la, sw, x, y = num(), num(), num(), num(), num(), num(), num()
                if rel:
                    x, y = cx + x, cy + y
                segs.append(("A", rx, ry, rot, int(la), int(sw), x, y, cx, cy))
                cx, cy = x, y
            elif c == "C":
                vals = [num() for _ in range(6)]
                x, y = vals[4], vals[5]
                if rel:
                    x, y = cx + x, cy + y
                segs.append(("L", x, y))
                cx, cy = x, y
            elif c == "Q":
                vals = [num() for _ in range(4)]
                x, y = vals[2], vals[3]
                if rel:
                    x, y = cx + x, cy + y
                segs.append(("L", x, y))
                cx, cy = x, y
            else:
                i += 1
        except (IndexError, ValueError):
            break
    return segs


def svg_arc_center(x1, y1, rx, ry, phi_deg, large, sweep, x2, y2):
    """SVG endpoint arc -> (cx, cy, r, theta1, dtheta) per SVG spec F.6.5.
    Assumes circular arcs (rx==ry after scaling)."""
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return None
    phi = math.radians(phi_deg)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p = cp * dx + sp * dy
    y1p = -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p ** 2) / (rx ** 2) + (y1p ** 2) / (ry ** 2)
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    return cx, cy, (rx + ry) / 2, t1, dt


def arc_points(x1, y1, rx, ry, rot, large, sweep, x2, y2):
    """Return (start, mid, end) points of an SVG arc, or None if degenerate."""
    r = svg_arc_center(x1, y1, rx, ry, rot, large, sweep, x2, y2)
    if r is None:
        return None
    cx, cy, rad, t1, dt = r
    tm = t1 + dt / 2
    mid = (cx + rad * math.cos(tm), cy + rad * math.sin(tm))
    return (x1, y1), mid, (x2, y2), (cx, cy, rad, dt)


def clip_segment_outside_rects(p1, p2, rects, step=0.05):
    """Return sub-segments of p1->p2 lying outside all rects (x0,y0,x1,y1)."""
    (x1, y1), (x2, y2) = p1, p2
    L = math.hypot(x2 - x1, y2 - y1)
    if L == 0:
        return []
    n = max(2, int(L / step) + 1)

    def inside(x, y):
        return any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in rects)

    out = []
    cur = None
    prev_pt = None
    for k in range(n + 1):
        t = k / n
        x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        if not inside(x, y):
            if cur is None:
                cur = (x, y)
            prev_pt = (x, y)
        else:
            if cur is not None and prev_pt is not None and math.dist(cur, prev_pt) > 0.1:
                out.append((cur, prev_pt))
            cur = None
            prev_pt = None
    if cur is not None and prev_pt is not None and math.dist(cur, prev_pt) > 0.1:
        out.append((cur, prev_pt))
    return out


def rotate_pt(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def snap(v: float, grid: float) -> float:
    return round(round(v / grid) * grid, 6)
