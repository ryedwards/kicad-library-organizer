from kilo.cad_sources.stock import transfer_placement


def test_shift_only():
    # our footprint's pads are centred at (1, -0.5); LCSC's at origin
    cmp = {"rotation": 0, "centroid_a": (1.0, -0.5), "centroid_b": (0.0, 0.0)}
    off, rot = transfer_placement(cmp, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    assert off == (1.0, 0.5, 0.0)          # y-up offset
    assert rot == (0.0, 0.0, 0.0)


def test_rotated_maps_pad1_to_pad1():
    # a: pad1 (8,5) pad2 (12,5); b: pad1 (0,2) pad2 (0,-2)  -> b turned 90 deg
    cmp = {"rotation": 90, "centroid_a": (10.0, 5.0), "centroid_b": (0.0, 0.0)}
    # a model whose origin sits on b's pad 1 (footprint (0,2) -> y-up (0,-2))
    off, rot = transfer_placement(cmp, (0.0, -2.0, 0.3), (0.0, 0.0, 0.0))
    assert off == (8.0, -5.0, 0.3)         # a's pad 1, y-up
    assert rot == (0.0, 0.0, 90.0)
