"""KiCad stock content as a *source* (copied into KiLO, never referenced).

KiCad's official footprints/3D models are produced by the IPC-7351 based
kicad-footprint-generator / CadQuery generators - the best quality for
standard packages.  We copy what we need into KiLO and rewrite 3D paths.
"""
from __future__ import annotations

import math
from collections import Counter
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
    """Copy a stock footprint (and its 3D model) into the library. Returns the library footprint ref."""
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


def pad_list(mod_text: str) -> list[tuple[str, float, float, float, float]]:
    """Every numbered pad as (number, x, y, w, h). Unlike pad_layout, repeated numbers (two "SH" shield
    tabs, several "MP" mounting pads) are all kept."""
    out = []
    for p in footprint_info(Doc(mod_text).top).pads:
        if p.number:
            w, h = (p.h, p.w) if round(p.angle) % 180 == 90 else (p.w, p.h)
            out.append((p.number, p.x, p.y, w, h))
    return out


def _fmt_names(names: list[str], n: int = 4) -> str:
    return ", ".join(names[:n]) + (f" +{len(names) - n} more" if len(names) > n else "")


def compare_layouts(a: str, b: str) -> dict:
    """Compare two footprints' land patterns; b is moved onto a (0/90/180/270 degrees).

    Pads whose number is unique in both footprints anchor the alignment. The rest (repeated or
    differently named pads, e.g. KiCad's two "SH" tabs vs LCSC's "SH1"/"SH2") are paired by position.

    match        - same pad numbers in the same places: safe to swap one footprint for the other
                   (the symbol's pins connect by pad number)
    same_package - every pad has a counterpart close enough that it's the same body, even if pads are
                   numbered differently or the land pattern is a different density: a 3D model carries over
    renamed      - [[a_number, b_number], ...] pads in the same place under another number
    unmatched_a/_b - pads with no counterpart
    centroid_a/_b, rotation - the alignment, for transfer_placement()
    """
    la, lb = pad_list(a), pad_list(b)
    fail = {"match": False, "same_package": False, "max_pos_err": None, "max_size_err": None, "rotation": None,
            "renamed": [], "unmatched_a": [], "unmatched_b": []}
    if not la or not lb:
        return {**fail, "reason": "a footprint has no numbered pads"}
    na, nb = Counter(p[0] for p in la), Counter(p[0] for p in lb)
    anchors = sorted(k for k in na if na[k] == 1 and nb.get(k) == 1)
    if len(anchors) < 2 and not (len(la) == len(lb) == 1 and anchors):
        anchors = []  # too few unique numbers in common (e.g. a mounting hole whose pads are all "1"): go by position
    A = {p[0]: p for p in la if p[0] in anchors}
    B = {p[0]: p for p in lb if p[0] in anchors}

    def centroid(ps):
        return sum(v[1] for v in ps) / len(ps), sum(v[2] for v in ps) / len(ps)

    ca, cb = centroid(list(A.values()) or la), centroid(list(B.values()) or lb)
    xs, ys = [p[1] for p in la], [p[2] for p in la]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    body_tol = max(0.6, 0.15 * span)

    def moved(p, rot):  # pad of b, in a's coordinates
        bx, by, w, h = p[1] - cb[0], p[2] - cb[1], p[3], p[4]
        for _ in range(rot // 90):
            bx, by = -by, bx
            w, h = h, w
        return p[0], bx + ca[0], by + ca[1], w, h

    def err(p, q):
        return max(abs(p[1] - q[1]), abs(p[2] - q[2])), max(abs(p[3] - q[3]), abs(p[4] - q[4]))

    def pair(rot):
        """Anchors by number; every other pad with the nearest free pad (same number preferred)."""
        rest_a = [p for p in la if p[0] not in A]
        rest_b = [moved(q, rot) for q in lb if q[0] not in B]
        cand = sorted((err(p, q)[0], p[0] != q[0], i, j) for i, p in enumerate(rest_a) for j, q in enumerate(rest_b))
        used_a, used_b, pairs = set(), set(), [(A[k], moved(B[k], rot)) for k in anchors]
        for d, _, i, j in cand:
            if d <= body_tol and i not in used_a and j not in used_b:
                used_a.add(i)
                used_b.add(j)
                pairs.append((rest_a[i], rest_b[j]))
        return pairs, rest_a, rest_b, used_a, used_b

    if anchors:
        rot = min((0, 90, 180, 270), key=lambda r: max(err(A[k], moved(B[k], r))[0] for k in anchors))
    else:  # the rotation that pairs the most pads, then the closest
        def score(r):
            pairs, ra, rb, ua, ub = pair(r)
            return len(ra) - len(ua) + len(rb) - len(ub), max((err(p, q)[0] for p, q in pairs), default=99)
        rot = min((0, 90, 180, 270), key=score)
    pairs, rest_a, rest_b, used_a, used_b = pair(rot)
    if not pairs:
        return {**fail, "reason": f"no pads line up ({len(la)} vs {len(lb)} pads)"}
    unmatched_a = [p[0] for i, p in enumerate(rest_a) if i not in used_a]
    unmatched_b = [q[0] for j, q in enumerate(rest_b) if j not in used_b]
    renamed = [[p[0], q[0]] for p, q in pairs if p[0] != q[0]]
    perr = max(err(p, q)[0] for p, q in pairs)
    serr = max(err(p, q)[1] for p, q in pairs)
    unmatched = unmatched_a or unmatched_b
    out = {"match": not unmatched and not renamed and perr < 0.1 and serr < 0.25,
           "same_package": not unmatched and perr <= body_tol,
           "max_pos_err": round(perr, 3), "max_size_err": round(serr, 3), "rotation": rot,
           "renamed": renamed, "unmatched_a": unmatched_a, "unmatched_b": unmatched_b,
           "centroid_a": (round(ca[0], 4), round(ca[1], 4)), "centroid_b": (round(cb[0], 4), round(cb[1], 4))}
    if unmatched:
        parts = []
        if unmatched_a:
            parts.append(f"{len(unmatched_a)} pad(s) only in the first ({_fmt_names(unmatched_a)})")
        if unmatched_b:
            parts.append(f"{len(unmatched_b)} only in the second ({_fmt_names(unmatched_b)})")
        out["reason"] = "pads don't line up: " + " and ".join(parts)
    elif renamed:
        out["reason"] = "same places, different pad numbers: " + _fmt_names([f"{x}→{y}" for x, y in renamed])
    return out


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
