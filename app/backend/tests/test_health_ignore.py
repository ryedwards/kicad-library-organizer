"""Waiving health checks per part (KPL_Ignore), e.g. no 3D model on a mounting hole."""
from __future__ import annotations

from types import SimpleNamespace

from kilo import health


class _Lib:
    def footprint_libs(self):
        return ["KPL_Mechanical"]


def _hole(**fields):
    fp = {"pad_numbers": ["1"], "courtyard": True, "courtyard_ok": True, "fab": True}
    return SimpleNamespace(ipn="MEC-00001", category="MEC", fields={"Value": "MountingHole", **fields},
                           pins=[{"number": "1"}], footprint_ref="KPL_Mechanical:MountingHole_3.2mm_M3",
                           footprint=fp, models=[], in_bom=False, issues=[], ignored=[], score=100)


def test_ignored_codes_parses_lists():
    assert health.ignored_codes({"KPL_Ignore": "no_3d, no_fab;no_lcsc"}) == ["no_3d", "no_fab", "no_lcsc"]
    assert health.ignored_codes({}) == []


def test_no_3d_flagged_by_default():
    p = _hole()
    health.evaluate(p, _Lib())
    assert [i["code"] for i in p.issues] == ["no_3d"]
    assert p.score == 75 and health.missing_areas(p) == {"3d": "error"}


def test_waived_check_costs_nothing_and_is_listed():
    p = _hole(KPL_Ignore="no_3d")
    health.evaluate(p, _Lib())
    assert p.issues == [] and p.score == 100 and health.missing_areas(p) == {}
    assert [i["code"] for i in p.ignored] == ["no_3d"]
    s = health.summary([p])
    assert s["missing"]["3d"] == 0 and s["ignored"] == 1


def test_bad_code_rejected_without_writing():
    from fastapi.testclient import TestClient
    from kilo import server
    r = TestClient(server.app).put("/api/parts/NOPE-99999/ignore/no_3d", json={"ignore": True})
    assert r.status_code == 404
