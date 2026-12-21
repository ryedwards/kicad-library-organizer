from types import SimpleNamespace as NS

from kilo import merge


def part(ipn, cat="RES", fp="KPL_Resistors:R_0402_1005Metric", **f):
    return NS(ipn=ipn, category=cat, in_bom=True, footprint_ref=fp, fields=f)


def test_duplicates_by_supplier_numbers_and_value(monkeypatch):
    monkeypatch.setattr(merge, "load", lambda: {"retired": {}, "distinct": [["RES-00009", "RES-00010"]]})
    parts = [
        part("RES-00001", MPN="RC0402FR-0710KL", LCSC="C25744"),
        part("RES-00002", MPN="rc0402fr-0710kl"),                 # same MPN, case differs
        part("RES-00003", LCSC="C1", MPN="X"),
        part("CON-00001", cat="CON", fp="A", Value="USB_C", LCSC="~"),
        part("CON-00002", cat="CON", fp="A", Value="USB_C"),      # no MPN: same value + footprint
        part("RES-00009", LCSC="C9"), part("RES-00010", LCSC="C9"),  # marked distinct
    ]
    g = {tuple(x["ipns"]): x["strength"] for x in merge.duplicates(parts)}
    assert g == {("RES-00001", "RES-00002"): "strong", ("CON-00001", "CON-00002"): "possible"}


def test_alts_skip_known_and_drop_alt_equal_to_mpn():
    f = {"MPN": "A", "Alt1_MPN": "A", "Alt1_Manufacturer": "m", "Alt2_MPN": "B", "Alt2_Manufacturer": "m"}
    out = merge._alts(f, [("A", "m"), ("B", "m"), ("C", "n")])
    assert out["Alt1_MPN"] == "C" and out["Alt1_Manufacturer"] == "n" and out["Alt2_MPN"] == "B"
