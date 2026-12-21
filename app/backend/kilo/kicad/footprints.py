"""Read/modify KiCad .kicad_mod footprints (format-preserving)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .sexpr import Doc, Node, dumps, Sym

FP_VERSION = "20260206"


@dataclass
class Pad:
    number: str
    kind: str  # smd, thru_hole, np_thru_hole, connect
    shape: str
    x: float
    y: float
    w: float
    h: float
    layers: list[str]
    angle: float = 0.0


@dataclass
class Model:
    path: str
    offset: tuple[float, float, float] = (0, 0, 0)
    rotate: tuple[float, float, float] = (0, 0, 0)
    scale: tuple[float, float, float] = (1, 1, 1)
    hidden: bool = False


@dataclass
class FootprintInfo:
    name: str
    properties: dict[str, str]
    descr: str = ""
    tags: str = ""
    attr: list[str] = field(default_factory=list)
    pads: list[Pad] = field(default_factory=list)
    models: list[Model] = field(default_factory=list)
    layers_used: set[str] = field(default_factory=set)
    bbox: tuple[float, float, float, float] | None = None  # courtyard or pad bbox
    courtyard_ok: bool | None = None  # courtyard covers every pad (None: no courtyard)

    @property
    def pad_numbers(self) -> set[str]:
        return {p.number for p in self.pads if p.number and p.kind != "np_thru_hole"}

    @property
    def has_courtyard(self) -> bool:
        return any(l.endswith("CrtYd") for l in self.layers_used)

    @property
    def has_fab(self) -> bool:
        return any(l.endswith("Fab") for l in self.layers_used)

    @property
    def has_silk(self) -> bool:
        return any(l.endswith("SilkS") for l in self.layers_used)


def _xyz(node: Node | None, default):
    if node is None:
        return default
    x = node.child("xyz")
    if x is None:
        return default
    a = x.atoms()
    try:
        return tuple(float(v) for v in a[:3])
    except ValueError:
        return default


def footprint_info(root: Node) -> FootprintInfo:
    props = {}
    for p in root.children("property"):
        a = p.atoms()
        if len(a) >= 2:
            props[a[0]] = a[1]
    descr = root.child("descr")
    tags = root.child("tags")
    attr = root.child("attr")
    info = FootprintInfo(
        name=root.arg(0, ""),
        properties=props,
        descr=descr.arg(0, "") if descr else "",
        tags=tags.arg(0, "") if tags else "",
        attr=attr.atoms() if attr else [],
    )
    xs: list[float] = []
    ys: list[float] = []
    cy_x: list[float] = []
    cy_y: list[float] = []
    for c in root.children():
        lay = c.child("layer")
        if lay is not None:
            info.layers_used.add(lay.arg(0, ""))
            if (lay.arg(0, "") or "").endswith("CrtYd"):
                for k in ("start", "end", "center", "mid"):
                    n = c.child(k)
                    if n is not None:
                        cy_x.append(float(n.arg(0, "0")))
                        cy_y.append(float(n.arg(1, "0")))
                pts = c.child("pts")
                if pts is not None:
                    for xy in pts.children("xy"):
                        cy_x.append(float(xy.arg(0, "0")))
                        cy_y.append(float(xy.arg(1, "0")))
        if c.name == "pad":
            at = c.child("at")
            size = c.child("size")
            layers = c.child("layers")
            pad = Pad(
                number=c.arg(0, ""),
                kind=c.arg(1, ""),
                shape=c.arg(2, ""),
                x=float(at.arg(0, "0")) if at else 0,
                y=float(at.arg(1, "0")) if at else 0,
                w=float(size.arg(0, "0")) if size else 0,
                h=float(size.arg(1, "0")) if size else 0,
                layers=layers.atoms() if layers else [],
                angle=float(at.arg(2, "0")) if at else 0.0,
            )
            info.pads.append(pad)
            info.layers_used.update(pad.layers)
            xs += [pad.x - pad.w / 2, pad.x + pad.w / 2]
            ys += [pad.y - pad.h / 2, pad.y + pad.h / 2]
        if c.name == "model":
            hide = c.child("hide")
            info.models.append(Model(
                path=c.arg(0, ""),
                offset=_xyz(c.child("offset"), (0, 0, 0)),
                rotate=_xyz(c.child("rotate"), (0, 0, 0)),
                scale=_xyz(c.child("scale"), (1, 1, 1)),
                hidden=(hide is not None and hide.arg(0, "yes") == "yes") or "hide" in c.atoms(),
            ))
    if cy_x:
        info.bbox = (min(cy_x), min(cy_y), max(cy_x), max(cy_y))
    elif xs:
        info.bbox = (min(xs), min(ys), max(xs), max(ys))
    return info


class Footprint:
    def __init__(self, path: Path, doc: Doc | None = None):
        self.path = Path(path)
        self.doc = doc or Doc.load(self.path)

    @property
    def top(self) -> Node:
        return self.doc.top

    def info(self) -> FootprintInfo:
        return footprint_info(self.top)

    def rename(self, new_name: str) -> None:
        self.doc.set_atom(self.top.atom_item(0), new_name, quoted=True)
        for p in self.top.children("property"):
            if p.arg(0) == "Value":
                self.doc.set_atom(p.atom_item(1), new_name, quoted=True)
        self.doc.commit()

    def set_property(self, key: str, value: str) -> None:
        for p in self.top.children("property"):
            if p.arg(0) == key:
                self.doc.set_atom(p.atom_item(1), value, quoted=True)
                self.doc.commit()
                return
        props = list(self.top.children("property"))
        text = dumps(["property", key, value, ["at", 0.0, 0.0, 0], ["layer", "F.Fab"],
                      ["hide", Sym("yes")], ["effects", ["font", ["size", 1.0, 1.0], ["thickness", 0.15]]]])
        if props:
            self.doc.insert_after(props[-1], text)
        else:
            self.doc.insert_before_close(self.top, text)
        self.doc.commit()

    def set_models(self, models: list[Model]) -> None:
        for m in self.top.children("model"):
            self.doc.delete(m)
        self.doc.commit()
        for m in models:
            self.doc.insert_before_close(self.top, model_text(m))
        self.doc.commit()

    def save(self, path: Path | None = None) -> None:
        p = Path(path or self.path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(p)


def model_text(m: Model) -> str:
    data = ["model", m.path]
    if m.hidden:
        data.append(["hide", Sym("yes")])
    data += [["offset", ["xyz", *map(float, m.offset)]],
             ["scale", ["xyz", *map(float, m.scale)]],
             ["rotate", ["xyz", *map(float, m.rotate)]]]
    return dumps(data)


def list_pretty(dir_: Path) -> list[Path]:
    return sorted(Path(dir_).glob("*.kicad_mod"))
