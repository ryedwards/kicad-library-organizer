"""KiCad design blocks (KiCad 9+/10): <library>/blocks/<Lib>.kicad_blocks/<Name>.kicad_block/"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config
from .kicad.render import RenderError, _cache_dir, _h, _run
from .kicad.sexpr import Doc


def block_libs() -> list[Path]:
    return sorted(config.BLOCKS_DIR.glob("*.kicad_blocks"))


def list_blocks() -> list[dict]:
    out = []
    for lib in block_libs():
        for b in sorted(lib.glob("*.kicad_block")):
            meta = {}
            mj = b / f"{b.stem}.json"
            if mj.exists():
                try:
                    meta = json.loads(mj.read_text(encoding="utf-8"))
                except ValueError:
                    meta = {}
            sch = b / f"{b.stem}.kicad_sch"
            refs = []
            libids = set()
            if sch.exists():
                try:
                    d = Doc.load(sch)
                    for s in d.top.children("symbol"):
                        lid = s.child("lib_id").arg(0, "") if s.child("lib_id") else ""
                        libids.add(lid)
                        r = next((p.arg(1) for p in s.children("property") if p.arg(0) == "Reference"), "")
                        if r and not r.startswith("#"):
                            refs.append(r)
                except Exception:  # noqa: BLE001
                    pass
            non_kpl = sorted(l for l in libids if l and not l.startswith(config.LIB_PREFIX))
            out.append({"lib": lib.stem, "name": b.stem, "description": meta.get("description", ""),
                        "keywords": meta.get("keywords", ""), "symbols": len(refs), "non_kpl": non_kpl,
                        "has_schematic": sch.exists(), "has_pcb": (b / f"{b.stem}.kicad_pcb").exists()})
    return out


def block_svg(lib: str, name: str) -> str:
    sch = config.BLOCKS_DIR / f"{lib}.kicad_blocks" / f"{name}.kicad_block" / f"{name}.kicad_sch"
    if not sch.exists():
        raise FileNotFoundError(name)
    key = _h("blk", sch.read_text(encoding="utf-8"))
    out = _cache_dir() / f"{key}.svg"
    if out.exists():
        return out.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as td:
        _run(["sch", "export", "svg", "-o", td, "--exclude-drawing-sheet", "--no-background-color", str(sch)])
        svgs = sorted(Path(td).glob("*.svg"))
        if not svgs:
            raise RenderError("no svg")
        shutil.copy(svgs[0], out)
    return out.read_text(encoding="utf-8")


def create_from_sheet(sch_path: str, name: str, description: str = "", keywords: str = "", lib: str = "") -> dict:
    lib = lib or f"{config.LIB_PREFIX}Blocks"
    src = Path(sch_path)
    if not src.exists() or src.suffix != ".kicad_sch":
        raise FileNotFoundError(sch_path)
    if not re.fullmatch(r"[\w.\-]+", name):
        raise ValueError("block name may only contain letters, digits, _ . -")
    d = config.BLOCKS_DIR / f"{lib}.kicad_blocks" / f"{name}.kicad_block"
    if d.exists():
        raise FileExistsError(name)
    d.mkdir(parents=True)
    shutil.copy(src, d / f"{name}.kicad_sch")
    (d / f"{name}.json").write_text(json.dumps({"description": description, "keywords": keywords, "fields": {}}, indent=2),
                                    encoding="utf-8")
    return {"lib": lib, "name": name}
