"""KiCad stock content as a *source* (copied into KPL, never referenced).

KiCad's official footprints/3D models are produced by the IPC-7351 based
kicad-footprint-generator / CadQuery generators - the best quality for
standard packages.  We copy what we need into KPL and rewrite 3D paths.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

from .. import config
from ..kicad.footprints import Footprint, Model, footprint_info
from ..kicad.sexpr import Doc
from ..kicad.symbols import SymbolLib


def share() -> Path | None:
    return config.kicad_share()


@lru_cache
def footprint_index() -> list[tuple[str, str]]:
    s = share()
    if not s:
        return []
    out = []
    for pretty in sorted((s / "footprints").glob("*.pretty")):
        for f in pretty.glob("*.kicad_mod"):
            out.append((pretty.stem, f.stem))
    return out


@lru_cache
def symbol_index() -> list[tuple[str, str, str]]:
    """(lib, name, description) for every stock symbol (regex scan, fast)."""
    s = share()
    if not s:
        return []
    out = []
    rx = re.compile(r'^\t\(symbol "([^"]+)"', re.M)
    drx = re.compile(r'\(property "Description" "((?:[^"\\]|\\.)*)"')
    for lib in sorted((s / "symbols").glob("*.kicad_sym")):
        text = lib.read_text(encoding="utf-8")
        ms = list(rx.finditer(text))
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
            d = drx.search(text, m.end(), min(end, m.end() + 4000))
            out.append((lib.stem, m.group(1), d.group(1) if d else ""))
    return out


def search_footprints(q: str, limit: int = 60) -> list[dict]:
    terms = [t for t in re.split(r"\s+", q.lower().strip()) if t]
    res = []
    for lib, name in footprint_index():
        hay = f"{lib}:{name}".lower()
        if all(t in hay for t in terms):
            res.append({"lib": lib, "name": name, "ref": f"{lib}:{name}"})
            if len(res) >= limit:
                break
    return res


def search_symbols(q: str, limit: int = 60) -> list[dict]:
    terms = [t for t in re.split(r"\s+", q.lower().strip()) if t]
    res = []
    for lib, name, descr in symbol_index():
        hay = f"{lib}:{name} {descr}".lower()
        if all(t in hay for t in terms):
            res.append({"lib": lib, "name": name, "description": descr, "ref": f"{lib}:{name}"})
            if len(res) >= limit:
                break
    return res


def footprint_path(lib: str, name: str) -> Path:
    return share() / "footprints" / f"{lib}.pretty" / f"{name}.kicad_mod"


def footprint_text(lib: str, name: str) -> str:
    return footprint_path(lib, name).read_text(encoding="utf-8")


def symbol_text(lib: str, name: str) -> str:
    return SymbolLib(share() / "symbols" / f"{lib}.kicad_sym").symbol_text(name, flatten=True)


def import_footprint(lib: str, name: str, target_lib: str, library) -> str:
    """Copy a stock footprint (and its 3D model) into KPL. Returns KPL footprint ref."""
    path = footprint_path(lib, name)
    fp = Footprint(path)
    models = []
    for m in fp.info().models:
        src = Path(config.expand_vars(m.path))
        step = src.with_suffix(".step")
        use = step if step.exists() else src
        if use.exists():
            new = library.add_model(use.name, use.read_bytes())
            models.append(Model(new, m.offset, m.rotate, m.scale, m.hidden))
    fp.set_models(models)
    return library.add_footprint(target_lib, name, fp.doc.text)


# ---------------------------------------------------------------------------
# Package recognition: vendor package string -> stock footprint candidates
# ---------------------------------------------------------------------------
CHIP_SIZES = {"01005": "0402Metric", "0201": "0603Metric", "0402": "1005Metric", "0603": "1608Metric",
              "0805": "2012Metric", "1206": "3216Metric", "1210": "3225Metric", "1812": "4532Metric",
              "2010": "5025Metric", "2512": "6332Metric"}
CHIP_LIB = {"RES": ("Resistor_SMD", "R"), "CAP": ("Capacitor_SMD", "C"), "IND": ("Inductor_SMD", "L"),
            "FB": ("Inductor_SMD", "L"), "LED": ("LED_SMD", "LED"), "DIO": ("Diode_SMD", "D"),
            "FUS": ("Fuse", "Fuse")}


def suggest_footprints(package: str, prefix: str | None, pin_count: int | None) -> list[dict]:
    pkg = (package or "").upper().replace("_", "-")
    out: list[dict] = []
    m = re.search(r"(?<!\d)(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?!\d)", pkg)
    if m and prefix in CHIP_LIB:
        lib, p = CHIP_LIB[prefix]
        name = f"{p}_{m.group(1)}_{CHIP_SIZES[m.group(1)]}"
        if (lib, name) in set(footprint_index()):
            out.append({"lib": lib, "name": name, "ref": f"{lib}:{name}", "why": f"chip {m.group(1)}"})
        return out
    # generic token search: family + pin count
    fam = re.search(r"(SOT-?\d+|SOD-?\d+\w*|HTSSOP|TSSOP|MSOP|SSOP|SOIC|SOP|VQFN|WQFN|UQFN|UFQFPN|LQFN|QFN|DFN|"
                    r"LQFP|TQFP|QFP|BGA|SC-?70|TO-?\d+|SMA|SMB|SMC|DO-?\d+\w*|LGA|WSON|USON|SON)", pkg)
    if not fam:
        return out
    fam_s = fam.group(1)
    fam_s = re.sub(r"^(SOT|SOD|SC|TO)(\d)", r"\1-\2", fam_s)
    fam_s = {"UFQFPN": "QFN", "LQFN": "QFN", "VQFN": "QFN", "WQFN": "QFN", "UQFN": "QFN"}.get(fam_s, fam_s)
    if fam_s in ("SMA", "SMB", "SMC"):
        fam_s = "D_" + fam_s
    libs = PREFIX_LIBS.get(prefix or "", None)
    n = pin_count
    has_ep = bool(re.search(r"-EP|EP\d|THERMAL", pkg))
    dims = re.findall(r"L(\d+(?:\.\d+)?)-W(\d+(?:\.\d+)?)", pkg) or re.findall(r"(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", pkg)
    pitch = re.search(r"-P(\d+(?:\.\d+)?)", pkg)
    cands = []
    for lib, name in footprint_index():
        if libs and not any(lib.startswith(l) for l in libs):
            continue
        u = name.upper()
        if not u.startswith(fam_s.upper()):
            continue
        score = 1
        body_n = re.match(r"-(\d+)", u[len(fam_s):])
        name_n = int(body_n.group(1)) if body_n else None
        if name_n is not None:
            total = name_n + (int(m2.group(1)) if (m2 := re.search(r"-(\d+)EP", u)) else 0)
            if n and n not in (name_n, total):
                continue
            score += 3
        elif fam_s.upper() in ("SOT-23", "SOD-123", "SOD-323", "D_SMA", "D_SMB", "D_SMC", "SOT-223") or not n:
            score += 1
        else:
            continue
        if has_ep == ("EP" in u):
            score += 1
        for a, b in dims:
            if f"{float(a):g}X{float(b):g}MM" in u or f"{float(b):g}X{float(a):g}MM" in u:
                score += 3
        if pitch and f"P{float(pitch.group(1)):g}MM" in u:
            score += 2
        if any(w in u for w in ("HANDSOLDER", "THERMALVIAS", "_VIAS", "MANUAL")):
            score -= 2
        cands.append((score, lib, name))
    cands.sort(key=lambda t: (-t[0], len(t[2])))
    for s, lib, name in cands[:8]:
        out.append({"lib": lib, "name": name, "ref": f"{lib}:{name}", "why": f"{fam_s} match ({s})"})
    return out


PREFIX_LIBS = {
    "DIO": ["Diode_SMD", "Diode_THT"], "TVS": ["Diode_SMD", "Package_TO_SOT_SMD"], "LED": ["LED_SMD", "LED_THT"],
    "BJT": ["Package_TO_SOT"], "FET": ["Package_TO_SOT", "Package_SO", "Package_DFN_QFN"],
    "RES": ["Resistor_"], "CAP": ["Capacitor_"], "IND": ["Inductor_"],
}
for _p in ("MCU", "PWR", "IFC", "LOG", "ANA", "MEM", "SEN", "MSC"):
    PREFIX_LIBS[_p] = ["Package_"]


def pad_layout(mod_text: str) -> dict[str, tuple[float, float, float, float]]:
    info = footprint_info(Doc(mod_text).top)
    out = {}
    for p in info.pads:
        if not p.number:
            continue
        w, h = (p.h, p.w) if round(p.angle) % 180 == 90 else (p.w, p.h)
        out[p.number] = (p.x, p.y, w, h)
    return out


def compare_layouts(a: str, b: str) -> dict:
    """Compare two footprints' land patterns (by pad number).  Tries 0/90/180/270
    rotation of b.  Returns {match, max_pos_err, max_size_err, rotation}."""
    pa, pb = pad_layout(a), pad_layout(b)
    common = set(pa) & set(pb)
    if not common or set(pa) != set(pb):
        return {"match": False, "reason": f"pad sets differ ({len(pa)} vs {len(pb)})",
                "max_pos_err": None, "max_size_err": None, "rotation": None}

    def centroid(d):
        xs = [v[0] for v in d.values()]
        ys = [v[1] for v in d.values()]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    ca, cb = centroid(pa), centroid(pb)
    best = None
    for rot in (0, 90, 180, 270):
        perr = serr = 0.0
        for k in common:
            ax, ay = pa[k][0] - ca[0], pa[k][1] - ca[1]
            bx, by = pb[k][0] - cb[0], pb[k][1] - cb[1]
            w, h = pb[k][2], pb[k][3]
            for _ in range(rot // 90):
                bx, by = -by, bx
                w, h = h, w
            perr = max(perr, abs(ax - bx), abs(ay - by))
            serr = max(serr, abs(pa[k][2] - w), abs(pa[k][3] - h))
        if best is None or perr < best[0]:
            best = (perr, serr, rot)
    perr, serr, rot = best
    xs = [v[0] for v in pa.values()]
    ys = [v[1] for v in pa.values()]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    return {"match": perr < 0.1 and serr < 0.25, "max_pos_err": round(perr, 3),
            "max_size_err": round(serr, 3), "rotation": rot,
            # same package, different land pattern (e.g. IPC density vs vendor): the
            # body is the same, so a 3D model can be carried over by re-centering
            "same_package": perr <= max(0.6, 0.15 * span),
            "centroid_a": (round(ca[0], 4), round(ca[1], 4)), "centroid_b": (round(cb[0], 4), round(cb[1], 4))}


def transfer_placement(cmp: dict, offset, rotate) -> tuple[tuple, tuple]:
    """Move a 3D model placed on footprint b onto footprint a, using the alignment
    compare_layouts(a, b) found (centroid shift + 90-degree rotation).

    Model offsets are y-up while footprint coordinates are y-down; a rotation step
    in compare_layouts is clockwise on screen, which is +90 in KiCad's model
    rotate-z field (see lcsc_cad.model3d.placement)."""
    rot = cmp.get("rotation") or 0
    (ax, ay), (bx, by) = cmp["centroid_a"], cmp["centroid_b"]
    px, py = offset[0] - bx, offset[1] + by          # relative to b's centroid, y-up
    t = math.radians(-rot)                            # clockwise = negative, right-handed
    qx = px * math.cos(t) - py * math.sin(t)
    qy = px * math.sin(t) + py * math.cos(t)
    new_off = (round(qx + ax, 4), round(qy - ay, 4), offset[2])
    new_rot = (rotate[0], rotate[1], float((rotate[2] + rot) % 360))
    return tuple(0.0 if abs(v) < 1e-4 else v for v in new_off), new_rot
