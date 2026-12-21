from kilo.tidy import plan_symbol


def test_slots_aliases_and_noise():
    props = {"Reference": "D", "Value": "S1G", "Footprint": "KPL_Diodes:D_SMA", "Datasheet": "~",
             "Description": "diode", "ki_keywords": "diode", "IPN": "DIO-1", "MPN": "S1G",
             "LCSC Part": "C95872", "Digi-Key_PN": "S1GFSCT-ND", "Sim.Device": "D", "Sim.Pins": "1=K 2=A",
             "uuid": "std:abc", "Tolerance": "5%"}
    new, notes = plan_symbol(props)
    assert new["LCSC"] == "C95872" and new["DigiKey_PN"] == "S1GFSCT-ND" and new["Mouser_PN"] == ""
    assert not any(k.startswith("Sim.") or k in ("uuid", "LCSC Part", "Digi-Key_PN") for k in new)
    keys = list(new)
    assert keys[:5] == ["Reference", "Value", "Footprint", "Datasheet", "Description"]
    assert keys[-1] == "ki_keywords" and keys.index("Tolerance") > keys.index("Source")


def test_foreign_variant_not_merged():
    props = {"MPN": "SN74LVC1G66DBVR", "Manufacturer_Part_Number": "SN74LVC1G66QDCKRQ1",
             "Mouser Part Number": "595-LVC1G66QDCKRQ1"}
    new, _ = plan_symbol(props)
    assert new["MPN"] == "SN74LVC1G66DBVR" and new["Mouser_PN"] == ""


def test_idempotent():
    new, _ = plan_symbol({"IPN": "X", "MPN": "A", "LCSC Part": "C1"})
    again, notes = plan_symbol(new)
    assert again == new and notes == []
