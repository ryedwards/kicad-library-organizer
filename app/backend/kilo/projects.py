"""Read KiCad projects: schematic symbol instances, embedded lib symbols,
footprint resolution (project libs / stock / board-embedded)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .fields import normalize
from .kicad.sexpr import Doc, Node, reindent


@dataclass
class Instance:
    ref: str
    lib_id: str
    value: str
    footprint: str
    fields: dict
    sheet: str
    unit: int = 1
    dnp: bool = False
    in_bom: bool = True
    on_board: bool = True


@dataclass
class Project:
    name: str
    dir: Path
    pro: Path
    schematics: list[Path] = field(default_factory=list)
    pcb: Path | None = None


def find_projects(root: Path | None = None, max_depth: int = 3) -> list[Project]:
    root = Path(root or config.PROJECTS_ROOT)
    out = []
    # the app's own folder holds no designs (also under its pre-rename name)
    skip = {"node_modules", ".git", ".venv", "__pycache__", config.REPO_ROOT.name, "kicad-library-manager"}

    def walk(d: Path, depth: int):
        if depth > max_depth or d.name in skip:
            return
        try:
            entries = list(d.iterdir())
        except OSError:
            return
        for p in entries:
            if p.suffix == ".kicad_pro":
                pr = Project(p.stem, d, p, sorted(d.glob("*.kicad_sch")))
                pcb = d / f"{p.stem}.kicad_pcb"
                pr.pcb = pcb if pcb.exists() else None
                out.append(pr)
        for p in entries:
            if p.is_dir() and not p.name.startswith("."):
                walk(p, depth + 1)

    walk(root, 0)
    return out


def _props(n: Node) -> dict[str, str]:
    out = {}
    for p in n.children("property"):
        a = p.atoms()
        if len(a) >= 2:
            out[a[0]] = a[1]
    return out


def _yn(n: Node, key: str, default: bool) -> bool:
    c = n.child(key)
    return default if c is None else c.arg(0) == "yes"


def read_schematic(path: Path) -> tuple[list[Instance], dict[str, str]]:
    """Instances and embedded lib_symbols (lib_id -> symbol text)."""
    doc = Doc.load(path)
    top = doc.top
    libsyms: dict[str, str] = {}
    ls = top.child("lib_symbols")
    if ls is not None:
        for s in ls.children("symbol"):
            libsyms[s.arg(0)] = reindent(doc.slice(s), "")
    inst = []
    for s in top.children("symbol"):
        lid = s.child("lib_id")
        if lid is None:
            continue
        pr = _props(s)
        unit = s.child("unit")
        inst.append(Instance(
            ref=pr.get("Reference", "?"), lib_id=lid.arg(0, ""), value=pr.get("Value", ""),
            footprint=pr.get("Footprint", ""), fields=pr, sheet=path.name,
            unit=int(unit.arg(0, "1")) if unit else 1, dnp=_yn(s, "dnp", False),
            in_bom=_yn(s, "in_bom", True), on_board=_yn(s, "on_board", True)))
    return inst, libsyms


def instances(project: Project) -> tuple[list[Instance], dict[str, str]]:
    """De-duplicated (multi-unit -> one per ref) non-power instances."""
    allinst, libs = [], {}
    for sch in project.schematics:
        try:
            i, l = read_schematic(sch)
        except Exception:  # noqa: BLE001
            continue
        allinst += i
        libs.update(l)
    seen = {}
    for i in allinst:
        if i.ref.startswith("#") or i.lib_id.startswith("power:"):
            continue
        if i.ref not in seen:
            seen[i.ref] = i
    return list(seen.values()), libs


def project_fp_libs(project: Project) -> dict[str, Path]:
    out: dict[str, Path] = {}
    share = config.kicad_share()
    if share:
        for d in (share / "footprints").glob("*.pretty"):
            out[d.stem] = d
    t = project.dir / "fp-lib-table"
    if t.exists():
        for n in Doc.load(t).top.children("lib"):
            name = n.child("name").arg(0, "") if n.child("name") else ""
            uri = n.child("uri").arg(0, "") if n.child("uri") else ""
            p = Path(config.expand_vars(uri, {"KIPRJMOD": str(project.dir).replace("\\", "/")}))
            if p.exists():
                out[name] = p
    return out


_STRIP = {"at", "path", "sheetname", "sheetfile", "uuid", "locked", "placed", "tstamp", "tedit", "net",
          "component_classes"}


def board_footprints(project: Project) -> dict[str, tuple[str, str]]:
    """ref -> (fpid, library-style footprint text) extracted from the board."""
    if not project.pcb:
        return {}
    doc = Doc.load(project.pcb)
    out = {}
    for fp in doc.top.children("footprint"):
        props = _props(fp)
        ref = props.get("Reference", "")
        layer = fp.child("layer").arg(0, "F.Cu") if fp.child("layer") else "F.Cu"
        if not ref or layer != "F.Cu":
            continue
        at = fp.child("at")
        rot = float(at.arg(2, "0")) if at and len(at.atoms()) > 2 else 0.0
        fpid = fp.arg(0, "")
        out[ref] = (fpid, _lib_footprint_text(doc, fp, fpid.split(":")[-1], rot))
    return out


def _lib_footprint_text(doc: Doc, fp: Node, name: str, rot: float) -> str:
    sub = Doc(doc.slice(fp))
    top = sub.top
    sub.set_atom(top.atom_item(0), name, quoted=True)

    def clean(node: Node, depth: int):
        for c in list(node.children()):
            if c.name in _STRIP and (depth == 0 or c.name in ("net", "uuid", "tstamp")):
                sub.delete(c)
                continue
            if c.name in ("pad", "property", "fp_text") and rot:
                a = c.child("at")
                if a is not None and len(a.atoms()) >= 2:
                    ang = (float(a.arg(2, "0")) - rot) % 360
                    vals = a.atoms()[:2] + ([f"{ang:g}"] if abs(ang) > 1e-6 else [])
                    sub.replace(a, "(at " + " ".join(vals) + ")")
            if c.name == "pad":
                clean(c, depth + 1)

    clean(top, 0)
    sub.commit()
    for p in sub.top.children("property"):
        if p.arg(0) == "Reference":
            sub.set_atom(p.atom_item(1), "REF**", quoted=True)
        elif p.arg(0) == "Value":
            sub.set_atom(p.atom_item(1), name, quoted=True)
    sub.commit()
    text = sub.text
    if "(version" not in text[:200]:
        text = text.replace(f'(footprint "{name}"', f'(footprint "{name}"\n\t(version 20260206)\n\t(generator "kpl")', 1)
    return reindent(text, "") + "\n"


def instance_key(i: Instance) -> tuple[str, str]:
    f = normalize(i.fields)
    mpn = (f.get("MPN") or "").strip()
    if mpn and mpn not in ("~", "-", "DNP", "NA", "N/A"):
        return "mpn", re.sub(r"\s+", "", mpn.upper())
    if f.get("LCSC") and re.fullmatch(r"C\d+", f["LCSC"]):
        return "lcsc", f["LCSC"]
    return "generic", f"{i.lib_id}|{i.value}|{i.footprint}"
