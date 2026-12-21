"""compare_layouts: `match` decides footprint swaps (pad numbers must agree); `same_package` decides
whether a 3D model carries over (only the body position matters)."""
from kilo.cad_sources.stock import compare_layouts, pad_list


def fp(*pads, dx=0.0, dy=0.0, size=1.5):
    body = "".join(f'\t(pad "{n}" thru_hole circle (at {x + dx} {y + dy}) (size {size} {size}) (drill 0.9) (layers "*.Cu" "*.Mask"))\n'
                   for n, x, y in pads)
    return f'(footprint "T"\n\t(layer "F.Cu")\n{body})\n'


# HR911105A-style RJ45: 12 signal pins + two shield tabs
PINS = [(str(i + 1), i * 1.27, -2.54 * (i % 2)) for i in range(8)] + [("9", -2.2, 11.3), ("10", 0.35, 11.3), ("11", 8.5, 11.3), ("12", 11.1, 11.3)]
KICAD = fp(*PINS, ("SH", -3.3, 3.3), ("SH", 12.2, 3.3))
LCSC = fp(*PINS, ("SH1", -3.3, 3.3), ("SH2", 12.2, 3.3), dx=5.0, dy=-1.0, size=1.6)


def test_repeated_pad_numbers_are_all_kept():
    assert [p[0] for p in pad_list(KICAD)].count("SH") == 2


def test_renamed_shield_pads_are_same_package_not_match():
    c = compare_layouts(KICAD, LCSC)
    assert c["same_package"] is True           # 3D model can move over
    assert c["match"] is False                 # but don't swap footprints: SH vs SH1/SH2
    assert sorted(c["renamed"]) == [["SH", "SH1"], ["SH", "SH2"]]
    assert c["unmatched_a"] == c["unmatched_b"] == []
    assert c["max_pos_err"] < 0.01 and c["rotation"] == 0


def test_identical_footprints_match():
    c = compare_layouts(KICAD, fp(*PINS, ("SH", -3.3, 3.3), ("SH", 12.2, 3.3), dx=2, dy=2))
    assert c["match"] and c["same_package"] and c["renamed"] == []


def test_rotated_copy_matches():
    rot = fp(*[(n, -y, x) for n, x, y in PINS], ("SH", -3.3, -3.3), ("SH", -3.3, 12.2))
    c = compare_layouts(KICAD, rot)
    assert c["match"] and c["rotation"] in (90, 270)


def test_extra_pad_is_reported_and_blocks_both():
    c = compare_layouts(KICAD, fp(*PINS, ("SH1", -3.3, 3.3), ("SH2", 12.2, 3.3), ("MP", 4.4, 8.0)))
    assert not c["same_package"] and not c["match"]
    assert c["unmatched_b"] == ["MP"]
    assert "MP" in c["reason"]


def test_different_part_is_not_same_package():
    other = fp(*[(str(i + 1), i * 2.54, 0.0) for i in range(12)], ("SH", -3.3, 3.3), ("SH", 12.2, 3.3))
    c = compare_layouts(KICAD, other)
    assert not c["same_package"] and not c["match"]


def test_same_shape_numbered_differently_goes_by_position():
    # e.g. a diode's A/K vs 1/2: no numbers in common, but the same body
    c = compare_layouts(fp(("A", 0, 0), ("K", 5, 0)), fp(("1", 10, 10), ("2", 15, 10)))
    assert c["same_package"] and not c["match"]
    assert sorted(c["renamed"]) == [["A", "1"], ["K", "2"]]


def test_repeated_numbers_only_still_match():
    # mounting hole: pad "1" on top, bottom and around the hole, no unique numbers at all
    hole = fp(("1", 0, 0), ("1", 0, 0), ("1", 2, 0), ("1", -2, 0))
    c = compare_layouts(hole, fp(("1", 5, 5), ("1", 5, 5), ("1", 7, 5), ("1", 3, 5)))
    assert c["match"] and c["same_package"]


def test_unrelated_layouts():
    c = compare_layouts(fp(("1", 0, 0), ("2", 1, 0)), fp(("1", 0, 0), ("2", 30, 0), ("3", 60, 0)))
    assert not c["same_package"] and not c["match"]
