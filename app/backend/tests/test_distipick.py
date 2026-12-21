from kilo import distipick as d


def test_parsers():
    assert abs(d._num("0.022 µF", "F") - 22e-9) < 1e-15
    assert abs(d._num("22 nF", "F") - 22e-9) < 1e-15
    assert d._num("10 kOhms", "Ohm") == 10e3 and d._num("49.9 Ohms", "Ohm") == 49.9
    assert d._num("49.9 kOhms", "Ohm") == 49.9e3            # not 49.9
    assert d._mw("0.063W, 1/16W") == 63 and d._mw("1/10W") == 100
    assert d._tol("±1%") == 0.01 and d._diel("C0G, NP0") == "C0G" and d._size("0402 (1005 Metric)") == "0402"
    assert d._size("0201 (0603 Metric)") == "0201"


def _dk(mpn="C0402C223K5RACAUTO", cap="0.022 µF", pkg="0402 (1005 Metric)", var=None):
    return {"ManufacturerProductNumber": mpn, "Manufacturer": {"Name": "KEMET"},
            "Parameters": [{"ParameterText": "Capacitance", "ValueText": cap}, {"ParameterText": "Package / Case", "ValueText": pkg},
                           {"ParameterText": "Voltage - Rated", "ValueText": "50V"},
                           {"ParameterText": "Temperature Coefficient", "ValueText": "X7R"},
                           {"ParameterText": "Tolerance", "ValueText": "±10%"}],
            "ProductVariations": var if var is not None else [
                {"DigiKeyProductNumber": "399-1-ND", "PackageType": {"Name": "Tape & Reel (TR)"}, "MinimumOrderQuantity": 10000,
                 "QuantityAvailableforPackageType": 900000},
                {"DigiKeyProductNumber": "399-2-ND", "PackageType": {"Name": "Cut Tape (CT)"}, "MinimumOrderQuantity": 1,
                 "QuantityAvailableforPackageType": 688846, "StandardPricing": [{"BreakQuantity": 1, "UnitPrice": 0.1}]}]}


def test_digikey_cut_tape_only():
    c = d._dk_cand(_dk())
    assert c.pn == "399-2-ND" and c.stock == 688846 and c.size == "0402" and c.volts == 50 and c.dielectric == "X7R"
    assert d.fits("CAP", c, 22e-9, "0402", {"volts": 50, "dielectric": "X7R", "tol": 0.1})
    assert not d.fits("CAP", c, 22e-9, "0402", {"tol": 0.05})
    reel_only = _dk(var=[{"DigiKeyProductNumber": "x", "PackageType": {"Name": "Tape & Reel (TR)"}, "MinimumOrderQuantity": 15000}])
    assert d._dk_cand(reel_only) is None


def test_mouser_matches_verified_mpn():
    spec = d._dk_cand(_dk())
    p = {"ManufacturerPartNumber": "C0402C223K5RACAUTO", "MouserPartNumber": "80-C0402C223K5RAUTO", "Manufacturer": "KEMET",
         "AvailabilityInStock": "123456", "Min": "1", "PriceBreaks": [{"Quantity": 1, "Price": "$0.10"}]}
    c = d._mouser_cand(p, spec)
    assert c.provider == "mouser" and c.pn == "80-C0402C223K5RAUTO" and c.stock == 123456 and c.volts == 50
    assert d._mouser_cand(p | {"ManufacturerPartNumber": "OTHER"}, spec) is None
    assert d._mouser_cand(p | {"Min": "4000"}, spec) is None
    assert d._mouser_cand(p | {"AvailabilityInStock": None, "Availability": "1,234 In Stock"}, spec).stock == 1234
