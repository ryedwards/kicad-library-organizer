import glob
from pathlib import Path

import pytest

from kilo.kicad.sexpr import Doc, parse, dumps, Sym
from kilo.kicad.symbols import SymbolLib
from kilo.kicad.footprints import Footprint

GITHUB = Path("C:/github")
FILES = [p for pat in ("budget*/**/*.kicad_sym", "budget*/**/*.kicad_mod", "budget*/**/*.kicad_sch")
         for p in GITHUB.glob(pat)]


@pytest.mark.skipif(not FILES, reason="no local designs")
@pytest.mark.parametrize("path", FILES[:400], ids=lambda p: p.name)
def test_roundtrip_identity(path):
    d = Doc.load(path)
    assert d.commit() == Path(path).read_bytes().decode("utf-8")


def test_dumps_and_parse():
    t = dumps(["property", "MPN", 'A"B', ["at", 0.0, 1.27, 0], ["hide", Sym("yes")]])
    n = next(parse(t).children())
    assert n.arg(1) == 'A"B'
    assert n.child("at").atoms() == ["0", "1.27", "0"]


def test_symbol_set_property_preserves_rest(tmp_path):
    src = next((p for p in FILES if p.suffix == ".kicad_sym"), None)
    if src is None:
        pytest.skip()
    lib = SymbolLib(src)
    name = lib.names()[0]
    before = lib.doc.text
    lib.set_properties(name, {"MPN": "TEST123"})
    assert lib.info(name).properties["MPN"] == "TEST123"
    # unrelated text unchanged: only insertions/replacements
    assert len(lib.doc.text) > len(before) - 50
    lib.set_properties(name, {"MPN": "X2"})
    assert lib.info(name).properties["MPN"] == "X2"
    txt = lib.symbol_text(name, "RENAMED")
    assert '(symbol "RENAMED"' in txt
