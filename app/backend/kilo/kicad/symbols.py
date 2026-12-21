"""Read/modify KiCad .kicad_sym symbol libraries (format-preserving)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .sexpr import Doc, Node, dumps, escape, reindent, Sym

SYM_LIB_VERSION = "20251024"


@dataclass
class Pin:
    number: str
    name: str
    etype: str
    unit: int
    hidden: bool = False
    x: float = 0.0
    y: float = 0.0


@dataclass
class SymbolInfo:
    name: str
    properties: dict[str, str]
    pins: list[Pin] = field(default_factory=list)
    extends: str | None = None
    units: int = 1
    is_power: bool = False
    in_bom: bool = True
    on_board: bool = True

    @property
    def pin_numbers(self) -> set[str]:
        return {p.number for p in self.pins}


def _pins(sym: Node) -> list[Pin]:
    pins: list[Pin] = []
    for sub in sym.children("symbol"):
        m = re.search(r"_(\d+)_(\d+)$", sub.arg(0) or "")
        unit = int(m.group(1)) if m else 0
        for p in sub.children("pin"):
            at = p.child("at")
            hidden = "hide" in p.atoms()
            h = p.child("hide")
            if h is not None and h.arg(0, "yes") == "yes":
                hidden = True
            nm = p.child("name")
            num = p.child("number")
            pins.append(Pin(
                number=num.arg(0, "") if num else "",
                name=nm.arg(0, "") if nm else "",
                etype=p.arg(0, "passive"),
                unit=unit,
                hidden=hidden,
                x=float(at.arg(0, "0")) if at else 0.0,
                y=float(at.arg(1, "0")) if at else 0.0,
            ))
    return pins


def symbol_info(sym: Node) -> SymbolInfo:
    props = {}
    for p in sym.children("property"):
        a = p.atoms()
        if len(a) >= 2:
            props[a[0]] = a[1]
    ext = sym.child("extends")
    units = set()
    for sub in sym.children("symbol"):
        m = re.search(r"_(\d+)_(\d+)$", sub.arg(0) or "")
        if m and int(m.group(1)) > 0:
            units.add(int(m.group(1)))

    def yn(name: str, default=True):
        n = sym.child(name)
        return default if n is None else n.arg(0) == "yes"

    return SymbolInfo(
        name=sym.arg(0, ""),
        properties=props,
        pins=_pins(sym),
        extends=ext.arg(0) if ext else None,
        units=max(units) if units else 1,
        is_power=sym.child("power") is not None,
        in_bom=yn("in_bom"),
        on_board=yn("on_board"),
    )


def property_node(key: str, value: str, at=(0.0, 0.0, 0), hide: bool = True, size: float = 1.27) -> str:
    data = ["property", key, value,
            ["at", float(at[0]), float(at[1]), int(at[2])],
            ["show_name", Sym("no")],
            ["do_not_autoplace", Sym("no")]]
    if hide:
        data.append(["hide", Sym("yes")])
    data.append(["effects", ["font", ["size", size, size]]])
    return dumps(data)


class SymbolLib:
    def __init__(self, path: Path, doc: Doc | None = None):
        self.path = Path(path)
        if doc is None:
            if self.path.exists():
                doc = Doc.load(self.path)
            else:
                doc = Doc(new_library_text())
        self.doc = doc

    @property
    def top(self) -> Node:
        return self.doc.top

    def symbol_nodes(self) -> list[Node]:
        return list(self.top.children("symbol"))

    def find(self, name: str) -> Node | None:
        for s in self.top.children("symbol"):
            if s.arg(0) == name:
                return s
        return None

    def names(self) -> list[str]:
        return [s.arg(0) for s in self.symbol_nodes()]

    def infos(self, resolve_extends: bool = True) -> list[SymbolInfo]:
        infos = {s.arg(0): symbol_info(s) for s in self.symbol_nodes()}
        if resolve_extends:
            for i in infos.values():
                if i.extends and i.extends in infos:
                    parent = infos[i.extends]
                    i.pins = parent.pins
                    i.units = parent.units
                    merged = dict(parent.properties)
                    merged.update(i.properties)
                    i.properties = merged
        return list(infos.values())

    def info(self, name: str) -> SymbolInfo | None:
        for i in self.infos():
            if i.name == name:
                return i
        return None

    # ---- edits (call save() afterwards) -----------------------------------
    def set_property(self, name: str, key: str, value: str, hide: bool = True) -> None:
        sym = self.find(name)
        if sym is None:
            raise KeyError(name)
        for p in sym.children("property"):
            if p.arg(0) == key:
                self.doc.set_atom(p.atom_item(1), value, quoted=True)
                return
        props = list(sym.children("property"))
        text = property_node(key, value, hide=hide)
        if props:
            self.doc.insert_after(props[-1], text)
        else:
            self.doc.insert_before_close(sym, text)

    def remove_property(self, name: str, key: str) -> None:
        sym = self.find(name)
        for p in sym.children("property") if sym else []:
            if p.arg(0) == key:
                self.doc.delete(p)

    def set_properties(self, name: str, props: dict[str, str | None]) -> None:
        """Set many properties in one go. None removes the property."""
        for k, v in props.items():
            if v is None:
                self.remove_property(name, k)
            else:
                self.set_property(name, k, v)
        self.doc.commit()

    def symbol_text(self, name: str, new_name: str | None = None, flatten: bool = True) -> str:
        """Return text of a symbol, optionally renamed and with `extends` resolved."""
        sym = self.find(name)
        if sym is None:
            raise KeyError(name)
        ext = sym.child("extends")
        if flatten and ext is not None:
            parent_name = ext.arg(0)
            parent_text = self.symbol_text(parent_name, new_name or name, flatten=True)
            # overlay child's properties onto parent's
            pdoc = Doc(parent_text)
            plib = SymbolLib(self.path, Doc(_wrap_lib(parent_text)))
            for k, v in symbol_info(sym).properties.items():
                plib.set_property(new_name or name, k, v)
            plib.doc.commit()
            return plib.doc.slice(plib.find(new_name or name))
        text = self.doc.slice(sym)
        text = reindent(text, "")
        if new_name and new_name != name:
            text = rename_symbol_text(text, name, new_name)
        return text

    def add_symbol_text(self, text: str) -> None:
        self.doc.insert_before_close(self.top, text)
        self.doc.commit()

    def remove_symbol(self, name: str) -> None:
        sym = self.find(name)
        if sym is not None:
            self.doc.delete(sym)
            self.doc.commit()

    def replace_symbol_text(self, name: str, text: str) -> None:
        sym = self.find(name)
        if sym is None:
            self.add_symbol_text(text)
        else:
            ind = self.doc.indent_of(sym)
            body = "\n".join((ind + ln if i and ln else ln) for i, ln in enumerate(reindent(text, "").split("\n")))
            self.doc.replace(sym, body.lstrip())
            self.doc.commit()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(self.path)


def rename_symbol_text(text: str, old: str, new: str) -> str:
    esc_old = re.escape(escape(old))
    text = re.sub(r'^(\s*\(symbol )"' + esc_old + '"', lambda m: m.group(1) + '"' + escape(new) + '"', text, count=1)
    text = re.sub(r'\(symbol "' + esc_old + r'_(\d+_\d+)"', lambda m: f'(symbol "{escape(new)}_{m.group(1)}"', text)
    return text


def _wrap_lib(sym_text: str) -> str:
    body = "\n".join(("\t" + ln if ln else ln) for ln in sym_text.strip().split("\n"))
    return new_library_text().rstrip().rstrip(")") + body + "\n)\n"


def new_library_text() -> str:
    return (
        "(kicad_symbol_lib\n"
        f"\t(version {SYM_LIB_VERSION})\n"
        '\t(generator "kilo")\n'
        '\t(generator_version "10.0")\n'
        ")\n"
    )
