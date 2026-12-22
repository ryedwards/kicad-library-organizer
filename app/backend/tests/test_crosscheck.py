"""Do a part's LCSC / DigiKey / Mouser listings meet the same spec? (listings shaped like the real APIs)"""
from kilo import crosscheck
from kilo.suppliers.base import SupplierPart


def sp(provider, mpn, params, package="", manufacturer="M"):
    return SupplierPart(provider=provider, pn="x", mpn=mpn, manufacturer=manufacturer, package=package, params=params)


LCSC_CAP = sp("lcsc", "CL31A106KBHNNNE", {"Capacitance": "10uF", "Temperature Coefficient": "X5R", "Tolerance": "±10%",
                                          "Voltage Rating": "50V"}, "1206")
DK_CAP_6V3 = sp("digikey", "CL31B106KQHNFNE", {"Capacitance": "10 µF", "Tolerance": "±10%", "Voltage - Rated": "6.3V",
                                               "Temperature Coefficient": "X7R", "Package / Case": "1206 (3216 Metric)"})
LCSC_RES = sp("lcsc", "0402WGF1002TCE", {"Resistance": "10kΩ", "Power(Watts)": "62.5mW", "Voltage Rating": "50V",
                                         "Temperature Coefficient": "±100ppm/℃", "Tolerance": "±1%"}, "0402")
DK_RES_OK = sp("digikey", "CRCW040210K0FKED", {"Resistance": "10 kOhms", "Tolerance": "±1%", "Power (Watts)": "0.1W, 1/10W",
                                               "Temperature Coefficient": "±100ppm/°C", "Package / Case": "0402 (1005 Metric)"})
MOUSER_RES_5PCT = sp("mouser", "RC0402JR-0710KL", {"Resistance": "10 kOhms", "Tolerance": "5 %", "Power Rating": "62.5 mW (1/16 W)",
                                                   "Package / Case": "0402 (1005 metric)"})


def run(listings, fields):
    by = {"lcsc": "C1", "digikey": "D1", "mouser": "M1"}
    f = {crosscheck.SUPPLIER_FIELD[p]: by[p] for p in listings} | fields
    return crosscheck.check(fields.get("_cat", "CAP"), f, lambda prov, pn: listings.get(prov))


def test_lower_voltage_is_an_error_better_dielectric_is_fine():
    r = run({"lcsc": LCSC_CAP, "digikey": DK_CAP_6V3}, {"MPN": "CL31A106KBHNNNE", "Alt1_MPN": "CL31B106KQHNFNE"})
    errs = [m for c, s, m, _ in r["issues"] if c == "supplier_spec_mismatch"]
    assert len(errs) == 1 and "rated 6.3 V (needs 50 V)" in errs[0] and "dielectric" not in errs[0]


def test_resistor_better_power_ok_looser_tolerance_flagged():
    r = run({"lcsc": LCSC_RES, "digikey": DK_RES_OK, "mouser": MOUSER_RES_5PCT},
            {"_cat": "RES", "MPN": "0402WGF1002TCE", "Alt1_MPN": "CRCW040210K0FKED", "Alt2_MPN": "RC0402JR-0710KL"})
    assert r["listings"]["digikey"]["ok"] is True
    assert r["listings"]["mouser"]["problems"] == ["tolerance ±5% (needs ±1%)"]


def test_unrecorded_mpn_warns_with_the_part_to_add():
    r = run({"lcsc": LCSC_CAP, "digikey": DK_CAP_6V3}, {"MPN": "CL31A106KBHNNNE"})
    other = [x for x in r["issues"] if x[0] == "supplier_other_mpn"]
    assert len(other) == 1 and other[0][3] == {"mpn": "CL31B106KQHNFNE", "manufacturer": "M", "supplier": "digikey"}


def test_packaging_suffix_and_maker_tag_are_the_same_part():
    assert crosscheck.same_mpn("PESD1LIN,135", "PESD1LIN")
    assert crosscheck.same_mpn("SN74LVC1G66DBVR(UMW)", "SN74LVC1G66DBVR")
    assert crosscheck.same_mpn("1N4448WX-TP", "1N4448WX")
    assert not crosscheck.same_mpn("SN74LVC1G66QDCKRQ1", "SN74LVC1G66DBVR")
    assert not crosscheck.same_mpn("CC0603KRX7R8BB104", "CC0603KRX7R9BB104")


def test_value_and_size_mismatch():
    dk = sp("digikey", "X", {"Capacitance": "1 µF", "Voltage - Rated": "50V", "Package / Case": "0805 (2012 Metric)"})
    r = run({"lcsc": LCSC_CAP, "digikey": dk}, {"MPN": "CL31A106KBHNNNE", "Alt1_MPN": "X"})
    probs = r["listings"]["digikey"]["problems"]
    assert "value 1µ instead of 10µ" in probs and "size 0805 instead of 1206" in probs


def test_single_supplier_or_ics_only_get_the_mpn_check():
    assert run({"lcsc": LCSC_CAP}, {"MPN": "CL31A106KBHNNNE"})["issues"] == []
    ic = sp("digikey", "OTHER123", {"Voltage - Supply": "3.3V"})
    r = run({"lcsc": sp("lcsc", "ABC12345", {}), "digikey": ic}, {"_cat": "MCU", "MPN": "ABC12345"})
    assert [c for c, *_ in r["issues"]] == ["supplier_other_mpn"]
