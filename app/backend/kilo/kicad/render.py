"""Rendering via kicad-cli: symbol SVG, footprint SVG, 3D PNG. Cached by content hash."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .. import config
from .sexpr import Doc
from .symbols import SymbolLib, _wrap_lib
from .footprints import footprint_info

FP_LAYERS = "F.Cu,B.Cu,F.Paste,F.SilkS,B.SilkS,F.Fab,F.CrtYd,F.Mask,Edge.Cuts,User.Drawings"


class RenderError(RuntimeError):
    pass


def _cache_dir() -> Path:
    d = config.CACHE_DIR / "renders"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _h(*parts: str | bytes) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p.encode() if isinstance(p, str) else p)
        h.update(b"\0")
    return h.hexdigest()[:20]


def _run(args: list[str], timeout: int = 60, lib_dir: Path | None = None) -> subprocess.CompletedProcess:
    cli = config.kicad_cli()
    if not cli:
        raise RenderError("kicad-cli not found")
    import os
    env = dict(os.environ)
    env[config.ENV_VAR] = str(lib_dir or config.LIB_DIR).replace("\\", "/")
    r = subprocess.run([cli, *args], capture_output=True, text=True, timeout=timeout, env=env,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RenderError((r.stderr or r.stdout or "kicad-cli failed").strip()[:2000])
    return r


def symbol_svg(symbol_text: str, name: str, unit: int = 1) -> str:
    """Render symbol from its (symbol ...) text. Returns SVG markup."""
    key = _h("sym", symbol_text, str(unit))
    out = _cache_dir() / f"{key}.svg"
    if out.exists():
        return out.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "kpl_render.kicad_sym"
        lib.write_text(_wrap_lib(symbol_text), encoding="utf-8")
        _run(["sym", "export", "svg", "-s", name, "-o", td, str(lib)])
        svgs = sorted(Path(td).glob("*.svg"))
        if not svgs:
            raise RenderError("no SVG produced")
        pick = next((s for s in svgs if s.stem.endswith(f"_unit{unit}")), svgs[0])
        shutil.copy(pick, out)
    return out.read_text(encoding="utf-8")


def symbol_svg_from_lib(lib_path: Path, name: str, unit: int = 1) -> str:
    lib = SymbolLib(lib_path)
    return symbol_svg(lib.symbol_text(name, flatten=True), name, unit)


def footprint_svg(mod_text: str) -> str:
    key = _h("fp", mod_text)
    out = _cache_dir() / f"{key}.svg"
    if out.exists():
        return out.read_text(encoding="utf-8")
    name = Doc(mod_text).top.arg(0, "fp")
    safe = re.sub(r"[^\w.-]", "_", name)
    with tempfile.TemporaryDirectory() as td:
        pretty = Path(td) / "kpl_render.pretty"
        pretty.mkdir()
        text = mod_text
        if safe != name:
            text = text.replace(f'(footprint "{name}"', f'(footprint "{safe}"', 1)
        (pretty / f"{safe}.kicad_mod").write_text(text, encoding="utf-8")
        _run(["fp", "export", "svg", "--fp", safe, "--layers", FP_LAYERS, "--sp", "-o", td, str(pretty)])
        svgs = list(Path(td).glob("*.svg"))
        if not svgs:
            raise RenderError("no SVG produced")
        shutil.copy(svgs[0], out)
    return out.read_text(encoding="utf-8")


def _board_for(mod_text: str) -> str:
    doc = Doc(mod_text)
    info = footprint_info(doc.top)
    x0, y0, x1, y1 = info.bbox or (-2, -2, 2, 2)
    m = 1.0
    name = info.name
    body = mod_text.strip()
    body = body.replace(f'(footprint "{name}"', f'(footprint "KPL:{name}"\n\t(at 100 100)', 1)
    return f"""(kicad_pcb
\t(version 20260206)
\t(generator "kilo")
\t(general (thickness 1.6))
\t(paper "A4")
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(2 "B.Cu" signal)
\t\t(25 "Edge.Cuts" user)
\t)
\t(setup (pad_to_mask_clearance 0))
\t(net 0 "")
{body}
\t(gr_rect (start {100 + x0 - m:.3f} {100 + y0 - m:.3f}) (end {100 + x1 + m:.3f} {100 + y1 + m:.3f}) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts"))
)
"""


def footprint_3d_png(mod_text: str, side: str = "iso", size: int = 520, model_files: list[Path] | None = None,
                     lib_dir: Path | None = None) -> bytes:
    """Render footprint with its 3D models. side: iso | top | bottom | front.
    lib_dir overrides ${KPL_LIB_DIR} (used to preview models staged outside the library)."""
    lib = lib_dir or config.LIB_DIR
    stamp = "".join(f"{p}:{p.stat().st_mtime_ns}" for p in (model_files or []) if p.exists())
    key = _h("3d", mod_text, side, str(size), stamp)
    out = _cache_dir() / f"{key}.png"
    if out.exists():
        return out.read_bytes()
    with tempfile.TemporaryDirectory() as td:
        board = Path(td) / "kpl3d.kicad_pcb"
        board.write_text(_board_for(mod_text), encoding="utf-8")
        args = ["pcb", "render", "-o", str(out), "-w", str(size), "-h", str(size),
                "--quality", "basic", "--background", "transparent",
                "-D", f"{config.ENV_VAR}={str(lib).replace(chr(92), '/')}"]
        if side == "iso":
            args += ["--rotate", "-45,0,45"]
        elif side in ("top", "bottom", "front", "back", "left", "right"):
            args += ["--side", side]
        _run(args + [str(board)], timeout=120, lib_dir=lib)
    return out.read_bytes()
