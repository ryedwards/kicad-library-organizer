from kilo.pinmap import _guess, _norm


def test_norm():
    assert _norm("01") == "1" and _norm("a1") == "A1" and _norm("A01") == "A1"


def test_shield_pin_maps_to_sh_pad():
    assert _guess({"number": "S1", "name": "SHIELD"}, ["SH"], 17)[0] == "SH"


def test_epad():
    assert _guess({"number": "EP", "name": "GND"}, ["9"], 8)[0] == "9"


def test_leading_zero():
    assert _guess({"number": "01", "name": "VCC"}, ["1", "7"], 8)[0] == "1"


def test_no_guess_when_ambiguous():
    assert _guess({"number": "12", "name": "IO"}, ["13", "14"], 14)[0] is None
