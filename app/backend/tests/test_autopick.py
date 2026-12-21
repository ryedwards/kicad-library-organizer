from kilo import autopick


def cap(**kw):
    base = {"capacitance_farads": 2.2e-8, "package": "0402", "temperature_coefficient": "X7R", "voltage_rating": 50,
            "tolerance_fraction": 0.1, "capacitor_type": "ceramic", "is_polarized": False}
    return base | kw


def test_requirements_from_fields_and_value():
    assert autopick.requirements({"Value": "0.1uF 50V X7R"}) == {"volts": 50.0, "dielectric": "X7R"}
    assert autopick.requirements({"Value": "10k", "Tolerance": "1%", "Power": "1/16W"}).get("tol") == 0.01
    assert autopick.requirements({"Value": "100nF", "Dielectric": "NP0"})["dielectric"] == "C0G"


def test_fits_filters():
    f = autopick._fits
    assert f("CAP", cap(), 22e-9, "0402", {})
    assert not f("CAP", cap(), 22e-9, "0603", {})                       # wrong size
    assert not f("CAP", cap(capacitance_farads=2.2e-7), 22e-9, "0402", {})  # wrong value
    assert not f("CAP", cap(temperature_coefficient="Y5V"), 22e-9, "0402", {})
    assert not f("CAP", cap(voltage_rating=16), 22e-9, "0402", {"volts": 25})
    assert not f("CAP", cap(), 22e-9, "0402", {"dielectric": "C0G"})
    assert f("CAP", cap(temperature_coefficient="NP0"), 22e-9, "0402", {"dielectric": "C0G"})
    r = {"resistance": 49.9, "package": "0402", "tolerance_fraction": 0.05, "power_watts": 62.5}
    assert f("RES", r, 49.9, "0402", {}) and not f("RES", r, 49.9, "0402", {"tol": 0.01})
