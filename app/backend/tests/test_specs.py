"""The Specs field: LCSC's parameter values on one line."""
from kilo import specs


def test_line_keeps_supplier_order_and_drops_blanks_and_repeats():
    params = {"Resistance": "10kΩ", "Power(Watts)": "62.5mW", "Voltage Rating": "50V", "Type": "Thick Film Resistor",
              "Temperature Coefficient": "±100ppm/℃", "Tolerance": "±1%", "Extra": "-", "Dup": "50V",
              "Operating Temperature": "-55℃~+155℃"}
    assert specs.line(params) == "10kΩ 62.5mW 50V Thick Film Resistor ±100ppm/℃ ±1% -55℃~+155℃"


def test_line_empty():
    assert specs.line(None) == "" and specs.line({}) == ""
