from kilo import fill
from kilo.suppliers.base import SupplierPart


def test_looks_like_mpn():
    assert fill.looks_like_mpn("2311776-1")
    assert fill.looks_like_mpn("STM32G474RET6")
    for v in ("10k", "22nF", "4.7uF", "100", "Polyfuse", "1k 1%", ""):
        assert not fill.looks_like_mpn(v), v


def test_clean_manufacturer():
    assert fill.clean_manufacturer("Harting(浩亭)") == "Harting"
    assert fill.clean_manufacturer("TE Connectivity") == "TE Connectivity"


def _sp(prov, pn, mpn, stock=10, **kw):
    return SupplierPart(provider=prov, pn=pn, mpn=mpn, manufacturer="M", stock=stock, **kw)


def test_conflicting_clues_clear_the_other_parts_numbers():
    a = {"mpn": "AAA-1", "sources": {"digikey": _sp("digikey", "AAA-1-ND", "AAA-1", datasheet="http://a", description="26 pos D-Sub")}, "evidence": ["Value field"]}
    b = {"mpn": "BBB-2", "sources": {"lcsc": _sp("lcsc", "C123", "BBB-2")}, "evidence": ["LCSC field"]}
    groups = {"AAA1": a, "BBB2": b}
    fields = {"Value": "AAA-1", "LCSC": "C123", "Description": "Generic connector"}
    rows = {r["field"]: r for r in fill._candidate(a, fields, groups)["fields"]}
    assert rows["MPN"]["kind"] == "fill" and rows["MPN"]["checked"]
    assert rows["LCSC"]["kind"] == "clear" and rows["LCSC"]["checked"]
    assert rows["Description"]["checked"]                       # generic text gets replaced
    assert "Value" not in rows                                  # already right
    rows_b = {r["field"]: r for r in fill._candidate(b, fields, groups)["fields"]}
    assert rows_b["Value"]["value"] == "BBB-2" and rows_b["Value"]["checked"]


def test_no_clues():
    r = fill.find({"Value": "10k"})
    assert r["candidates"] == [] and r["notes"]
