"""3D model placement for EasyEDA models.

EasyEDA's `c_origin` is unreliable (sometimes in a different coordinate
space).  The SVGNODE outline - the model's top-view projection - is always in
footprint coordinates, so we align the STEP's (rotated) XY bounding-box center
to the outline bbox center, and the model bottom to the `z` attribute.
"""
from __future__ import annotations

import math
import re

from .parse import U, Ee3D

_PT = re.compile(rb"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*\)")

# KiCad rotates model points by R = Rz(-rz) * Ry(-ry) * Rx(-rx) (angles in deg)
# (pcbnew 3D viewer convention, verified against renders)


_IDPT = re.compile(rb"#(\d+)\s*=\s*CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*\)")
_VTX = re.compile(rb"VERTEX_POINT\s*\(\s*'[^']*'\s*,\s*#(\d+)\s*\)")


def step_bbox(data: bytes) -> tuple[float, float, float, float, float, float] | None:
    """Bounding box of the real geometry: only points referenced by VERTEX_POINTs
    (CARTESIAN_POINTs also include axis placements that can lie far outside)."""
    pts = {m.group(1): m for m in _IDPT.finditer(data)}
    ids = [m.group(1) for m in _VTX.finditer(data)]
    src = [pts[i] for i in ids if i in pts] or list(_PT.finditer(data))
    xs, ys, zs = [], [], []
    for m in src:
        g = m.groups()[-3:]
        try:
            x, y, z = float(g[0]), float(g[1]), float(g[2])
        except ValueError:
            continue
        xs.append(x)
        ys.append(y)
        zs.append(z)
    if not xs:
        return None
    scale = 25.4 if re.search(rb"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", data) else 1.0
    return (min(xs) * scale, min(ys) * scale, min(zs) * scale, max(xs) * scale, max(ys) * scale, max(zs) * scale)


def _rot(p, rx, ry, rz):
    x, y, z = p
    a = math.radians(rx)
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    a = math.radians(ry)
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    a = math.radians(rz)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return x, y, z


def kicad_rotation(m: Ee3D) -> tuple[float, float, float]:
    rx, ry, rz = m.rotation
    return tuple(float((-(v)) % 360) for v in (rx, ry, rz))


def placement(m: Ee3D, bbox: tuple, fp_origin: tuple[float, float]) -> dict:
    """Compute KiCad (offset, rotate) so the model lands on the outline."""
    krot = kicad_rotation(m)
    x0, y0, z0, x1, y1, z1 = bbox
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    # KiCad applies rotation with negated angles internally
    rc = [_rot(c, -krot[0], -krot[1], -krot[2]) for c in corners]
    mcx = (min(c[0] for c in rc) + max(c[0] for c in rc)) / 2
    mcy = (min(c[1] for c in rc) + max(c[1] for c in rc)) / 2
    mminz = min(c[2] for c in rc)
    if m.outline_bbox:
        b = m.outline_bbox
        tx, ty = ((b[0] + b[2]) / 2 - fp_origin[0]) * U, ((b[1] + b[3]) / 2 - fp_origin[1]) * U
    else:
        tx, ty = (m.origin[0] - fp_origin[0]) * U, (m.origin[1] - fp_origin[1]) * U
    zmm = m.z * U
    off = (round(tx - mcx, 4), round(-ty - mcy, 4), round(zmm - mminz, 4))
    size = (max(c[0] for c in rc) - min(c[0] for c in rc), max(c[1] for c in rc) - min(c[1] for c in rc),
            max(c[2] for c in rc) - min(c[2] for c in rc))
    out = {"offset": tuple(0.0 if abs(v) < 1e-4 else v for v in off), "rotate": krot,
           "model_size": tuple(round(v, 3) for v in size),
           "placed_center": (round(tx, 3), round(ty, 3))}
    if m.outline_bbox:
        b = m.outline_bbox
        ow, oh = (b[2] - b[0]) * U, (b[3] - b[1]) * U
        out["outline_size"] = (round(ow, 3), round(oh, 3))
        out["size_mismatch"] = round(max(abs(ow - size[0]), abs(oh - size[1])), 3)
    return out
