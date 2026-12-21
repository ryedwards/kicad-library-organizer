from kilo import courtyard as C
from kilo.kicad.sexpr import Doc

FP = '''(footprint "SOT-23_TEST"
	(version 20260206)
	(layer "F.Cu")
	(fp_line
		(start -0.65 -1.45)
		(end 0.65 -1.45)
		(stroke
			(width 0.1)
			(type solid)
		)
		(layer "F.Fab")
	)
	(pad "1" smd rect
		(at -1.1 -0.95)
		(size 1.0 0.6)
		(layers "F.Cu" "F.Paste" "F.Mask")
	)
	(pad "2" smd rect
		(at -1.1 0.95)
		(size 1.0 0.6)
		(layers "F.Cu" "F.Paste" "F.Mask")
	)
	(pad "3" smd rect
		(at 1.1 0 90)
		(size 1.0 0.6)
		(layers "F.Cu" "F.Paste" "F.Mask")
	)
)
'''


def test_adds_rect_around_pads_and_body():
    out, what, cy = C.fix(FP)
    assert what == "added"
    assert cy["start"] == (-1.85, -1.7) and cy["end"] == (1.65, 1.5)  # pads x -1.6..1.4, y to 1.25; body y -1.45; +0.25
    root = Doc(out).top
    assert C.has_courtyard(root) and C.encloses(root)
    assert C.fix(out)[1] is None  # idempotent


def test_rotated_pad_extent():
    # pad 3 is 1.0 x 0.6 rotated 90 deg: 0.6 wide in x, so it reaches x = 1.1 + 0.3 = 1.4
    assert round(C.pads_bbox(Doc(FP).top)[2], 3) == 1.4


def test_replaces_courtyard_smaller_than_pads():
    small = FP.replace('(layer "F.Fab")', '(layer "F.CrtYd")')
    assert C.encloses(Doc(small).top) is False
    out, what, _ = C.fix(small)
    assert what == "replaced" and C.encloses(Doc(out).top)


def test_copy_from_same_pads():
    donor, _, _ = C.fix(FP)
    out, ok = C.copy_from(FP, donor)
    assert ok and C.has_courtyard(Doc(out).top)


def test_clearance_by_kind():
    assert C.clearance("USB_C_Receptacle") == 0.5 and C.clearance("R_0402_1005Metric") == 0.15
    assert C.clearance("SOIC-8") == 0.25 and C.clearance("BGA-256") == 1.0
