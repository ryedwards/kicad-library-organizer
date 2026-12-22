"""LCSC engine over the fixture corpus: every conversion must parse in kicad-cli
and pins must match pads."""
import shutil
from pathlib import Path

import pytest

from kilo import config
from kilo.kicad import render
from kilo.lcsc_cad import convert as conv_mod
from kilo.lcsc_cad.geometry import arc_points
from kilo.lcsc_cad.symbol import infer_type, clean_symbol, PinDef

FIX = Path(__file__).parent / "fixtures" / "lcsc"
# EasyEDA's component data isn't redistributed in this repo (its library terms): download it locally with
#   uv run python tests/fetch_fixtures.py        (the part numbers are in fixtures/lcsc-codes.txt)
CODES = sorted(p.stem for p in FIX.glob("*.json")) or [
    pytest.param(None, marks=pytest.mark.skip(reason="no LCSC fixtures: run tests/fetch_fixtures.py to download them"))]


@pytest.fixture(scope="module", autouse=True)
def cache(tmp_path_factory):
    d = tmp_path_factory.mktemp("cache")
    (d / "lcsc").mkdir()
    for f in FIX.glob("*.json"):
        shutil.copy(f, d / "lcsc" / f.name)
    old = config.CACHE_DIR
    config.CACHE_DIR = d
    yield
    config.CACHE_DIR = old


@pytest.mark.parametrize("code", CODES)
def test_convert_fixture(code):
    r = conv_mod.convert(code, fetch_3d=False, enrich=False)
    assert not [v for v in r.validation if v["level"] == "error" and "pin" in v["message"].lower()], r.validation
    if config.kicad_cli():
        render.footprint_svg(r.footprint["text"])
        for s in r.symbols.values():
            render.symbol_svg(s["text"], s["name"])


def test_svg_arc_sweep():
    # quarter circle from (1,0) to (0,1) clockwise in SVG coords (sweep=1)
    s, m, e, (cx, cy, r, dt) = arc_points(1, 0, 1, 1, 0, 0, 1, 0, 1)
    assert abs(cx) < 1e-9 and abs(cy) < 1e-9 and abs(r - 1) < 1e-9
    assert m[0] > 0.6 and m[1] > 0.6
    # large arc flag -> 270 degrees the other way round
    s, m, e, (cx, cy, r, dt) = arc_points(1, 0, 1, 1, 0, 1, 0, 0, 1)
    assert m[0] < 0 and m[1] < 0


def test_infer_types():
    assert infer_type("GND") == "power_in"
    assert infer_type("VDDA") == "power_in"
    assert infer_type("NC") == "no_connect"
    assert infer_type("PA5") == "bidirectional"
    assert infer_type("EN") == "input"
    assert infer_type("VOUT") == "output"
    assert infer_type("XYZ", "input") == "input"


def test_clean_symbol_stacks_power():
    pins = [PinDef(str(i), n, infer_type(n)) for i, n in enumerate(["VDD", "VDD", "GND", "GND", "PA0", "PA1", "EN", "OUT"], 1)]
    r = clean_symbol(pins, "TEST", "U")
    assert r.text.count("(hide yes)") >= 2 + 2  # 2 stacked pins + hidden props
