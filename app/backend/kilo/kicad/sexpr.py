"""Format-preserving S-expression parser/writer for KiCad files.

Parsing yields a tree of `Node` (lists) and `Atom` (symbols/strings) that
remember their character span in the source text.  Edits are expressed as
text splices on those spans (see `Doc`), so anything we do not touch stays
byte-for-byte identical -> clean git diffs.

New content is produced with `dumps()`, which emits KiCad-style formatting
(tab indentation, one child list per line).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator, Union

_TOKEN = re.compile(
    r'(?P<ws>\s+)|(?P<open>\()|(?P<close>\))|(?P<str>"(?:[^"\\]|\\.)*")|(?P<sym>[^\s()"]+)',
    re.S,
)


@dataclass
class Atom:
    value: str
    quoted: bool
    start: int
    end: int

    def __repr__(self) -> str:  # pragma: no cover
        return f'"{self.value}"' if self.quoted else self.value


@dataclass
class Node:
    items: list[Union["Node", Atom]] = field(default_factory=list)
    start: int = 0
    end: int = 0

    # ---- navigation helpers -------------------------------------------
    @property
    def name(self) -> str | None:
        if self.items and isinstance(self.items[0], Atom):
            return self.items[0].value
        return None

    def atoms(self) -> list[str]:
        """Values of atom items after the head."""
        return [i.value for i in self.items[1:] if isinstance(i, Atom)]

    def arg(self, idx: int = 0, default: str | None = None) -> str | None:
        a = self.atoms()
        return a[idx] if idx < len(a) else default

    def atom_item(self, idx: int = 0) -> Atom | None:
        n = 0
        for i in self.items[1:]:
            if isinstance(i, Atom):
                if n == idx:
                    return i
                n += 1
        return None

    def children(self, name: str | None = None) -> Iterator["Node"]:
        for i in self.items:
            if isinstance(i, Node) and (name is None or i.name == name):
                yield i

    def child(self, name: str) -> "Node | None":
        return next(self.children(name), None)

    def walk(self, name: str | None = None) -> Iterator["Node"]:
        for c in self.children():
            if name is None or c.name == name:
                yield c
            yield from c.walk(name)

    def to_py(self) -> list:
        out: list = []
        for i in self.items:
            out.append(i.to_py() if isinstance(i, Node) else i.value)
        return out


def unescape(s: str) -> str:
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r"}.get(n, n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def parse(text: str) -> Node:
    """Parse text containing one or more top-level lists. Returns a synthetic
    root node whose items are the top-level lists."""
    root = Node(start=0, end=len(text))
    stack = [root]
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind == "ws":
            continue
        if kind == "open":
            n = Node(start=m.start())
            stack[-1].items.append(n)
            stack.append(n)
        elif kind == "close":
            if len(stack) == 1:
                raise ValueError(f"unbalanced ')' at {m.start()}")
            n = stack.pop()
            n.end = m.end()
        elif kind == "str":
            stack[-1].items.append(Atom(unescape(m.group()[1:-1]), True, m.start(), m.end()))
        else:
            stack[-1].items.append(Atom(m.group(), False, m.start(), m.end()))
    if len(stack) != 1:
        raise ValueError("unbalanced '(' at end of input")
    return root


# ---------------------------------------------------------------------------
# Writer for new content
# ---------------------------------------------------------------------------
class Sym(str):
    """Marks an unquoted symbol in data passed to dumps()."""


# Lists whose children KiCad writes inline (on one line)
_INLINE = {"at", "xy", "start", "end", "mid", "center", "size", "font", "layers", "offset",
           "length", "number", "name", "hide", "justify", "width", "type", "color", "xyz",
           "thickness", "radius", "drill", "roundrect_rratio", "fill", "uuid", "layer",
           "version", "generator", "generator_version", "pin_names", "in_bom", "on_board",
           "exclude_from_sim", "extends", "tags", "descr", "attr", "rect_delta", "solder_mask_margin"}


def _fmt_atom(v) -> str:
    if isinstance(v, Sym):
        return str(v)
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int,)):
        return str(v)
    if isinstance(v, float):
        return fmt_num(v)
    return '"' + escape(str(v)) + '"'


def fmt_num(v: float) -> str:
    if abs(v) < 5e-7:
        return "0"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def dumps(data: list, indent: int = 0) -> str:
    """Serialize nested python lists. First element is the head symbol (str)."""
    tab = "\t" * indent
    head = data[0]
    atoms = []
    subs = []
    for v in data[1:]:
        if isinstance(v, list):
            subs.append(v)
        elif v is None:
            continue
        else:
            (atoms if not subs else atoms).append(v)
    parts = [str(head)] + [_fmt_atom(a) for a in atoms]
    if not subs:
        return tab + "(" + " ".join(parts) + ")"
    simple = all(not any(isinstance(x, list) for x in s[1:]) for s in subs)
    if simple and head in _INLINE:
        inner = " ".join(dumps(s).strip() for s in subs)
        return tab + "(" + " ".join(parts) + " " + inner + ")"
    lines = [tab + "(" + " ".join(parts)]
    for s in subs:
        if s[0] == "pts":
            lines.append(tab + "\t(pts")
            row = []
            for xy in s[1:]:
                row.append(dumps(xy).strip())
            lines.append(tab + "\t\t" + " ".join(row))
            lines.append(tab + "\t)")
        else:
            lines.append(dumps(s, indent + 1))
    lines.append(tab + ")")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Splice-editing document
# ---------------------------------------------------------------------------
class Doc:
    """A KiCad file held as text + parsed tree, edited by splices."""

    def __init__(self, text: str):
        self.text = text
        self.root = parse(text)
        self._edits: list[tuple[int, int, str]] = []

    @classmethod
    def load(cls, path) -> "Doc":
        with open(path, "r", encoding="utf-8", newline="") as f:
            return cls(f.read())

    @property
    def top(self) -> Node:
        return next(self.root.children())

    def slice(self, node: Node | Atom) -> str:
        return self.text[node.start:node.end]

    def indent_of(self, node: Node | Atom) -> str:
        line_start = self.text.rfind("\n", 0, node.start) + 1
        prefix = self.text[line_start:node.start]
        return prefix if prefix.strip() == "" else ""

    # edits ---------------------------------------------------------------
    def replace(self, node: Node | Atom, new_text: str) -> None:
        self._edits.append((node.start, node.end, new_text))

    def set_atom(self, atom: Atom, value: str, quoted: bool | None = None) -> None:
        q = atom.quoted if quoted is None else quoted
        self.replace(atom, ('"' + escape(value) + '"') if q else value)

    def delete(self, node: Node) -> None:
        """Delete a node including its leading whitespace/line."""
        start = node.start
        ls = self.text.rfind("\n", 0, start)
        if ls >= 0 and self.text[ls + 1:start].strip() == "":
            start = ls
        self._edits.append((start, node.end, ""))

    def insert_before_close(self, parent: Node, text: str) -> None:
        """Append text as last child of parent (before its ')')."""
        close = parent.end - 1
        ind = self.indent_of(parent)
        child_ind = ind + "\t"
        body = "\n".join(child_ind + ln if ln else ln for ln in text.strip("\n").split("\n"))
        # place before the closing paren's line if it is on its own line
        ls = self.text.rfind("\n", 0, close)
        if ls >= 0 and self.text[ls + 1:close].strip() == "":
            self._edits.append((ls, ls, "\n" + body))
        else:
            self._edits.append((close, close, "\n" + body + "\n" + ind))

    def insert_after(self, node: Node, text: str) -> None:
        ind = self.indent_of(node)
        body = "\n".join(ind + ln if ln else ln for ln in text.strip("\n").split("\n"))
        self._edits.append((node.end, node.end, "\n" + body))

    def commit(self) -> str:
        if not self._edits:
            return self.text
        edits = sorted(self._edits, key=lambda e: (e[0], e[1]))
        out = []
        pos = 0
        for s, e, t in edits:
            if s < pos:
                raise ValueError("overlapping edits")
            out.append(self.text[pos:s])
            out.append(t)
            pos = e
        out.append(self.text[pos:])
        self.text = "".join(out)
        self.root = parse(self.text)
        self._edits = []
        return self.text

    def save(self, path) -> None:
        self.commit()
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(self.text)


def reindent(text: str, indent: str) -> str:
    """Re-indent a block (taken from one file) for insertion at another depth."""
    lines = text.split("\n")
    # determine minimum indentation of continuation lines
    first, rest = lines[0], lines[1:]
    if not rest:
        return first
    closing = rest[-1]
    base = len(closing) - len(closing.lstrip("\t"))
    out = [first.lstrip()]
    for ln in rest:
        stripped = ln[base:] if ln[:base].strip("\t") == "" else ln.lstrip("\t")
        out.append(indent + stripped if stripped else stripped)
    return "\n".join(out)
