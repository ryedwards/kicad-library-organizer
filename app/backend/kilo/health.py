"""Per-part health checks. Each issue: {code, severity, message, area}.

severity: error (-25), warn (-8), info (-2).  area drives UI badges:
symbol, footprint, 3d, data, supplier.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from . import config
from .fields import is_url

if TYPE_CHECKING:
    from .library import Library, Part

PENALTY = {"error": 25, "warn": 8, "info": 2}

# Symbol property listing the checks a part waives, e.g. "no_3d" on a mounting hole that has no body.
# Stored in the library, so a waiver is shared with everyone who uses it.
IGNORE_FIELD = config.IGNORE_FIELD  # "<library name>_Ignore"


def ignored_codes(fields: dict) -> list[str]:
    return [c for c in re.split(r"[\s,;]+", fields.get(IGNORE_FIELD) or "") if c]


_CHIP = r"(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)"
# MPN families that encode the imperial chip size right after the series prefix (Yageo, Vishay, Stackpole, Samsung-less)
_MPN_CHIP = re.compile(r"^(RC|RT|AC|CC|CQ|CRCW|RMCF|RNCP|CRGCQ|ERA|AF)" + _CHIP)


def _part_chip_sizes(fields: dict) -> dict[str, str]:
    """Imperial chip size implied by the Package field and by the MPN (when the MPN family encodes it)."""
    out = {}
    m = re.search(r"(?<![\d.])" + _CHIP + r"(?![\d.])", fields.get("Package") or "")
    if m:
        out["Package"] = m.group(1)
    m = _MPN_CHIP.match((fields.get("MPN") or "").upper())
    if m:
        out[f"MPN {fields.get('MPN')}"] = m.group(2)
    return out


_YAGEO_RC = re.compile(r"^(?:RC|AC|RT)\d{4}[A-Z]{2}-\d{2}([0-9]+[RKM][0-9]*)L?$")


def mpn_value(mpn: str | None) -> float | None:
    """Resistance encoded in a Yageo RC/AC/RT MPN (e.g. RC0603FR-0710KL -> 10000)."""
    m = _YAGEO_RC.match((mpn or "").upper().strip())
    if not m:
        return None
    from .parts import parse_value
    return parse_value(m.group(1))


def value_conflict(fields: dict) -> str | None:
    mv = mpn_value(fields.get("MPN"))
    if mv is None:
        return None
    from .parts import parse_value
    v = parse_value(fields.get("Value") or "")
    if v is None or abs(v - mv) <= 1e-6 * max(1.0, mv):
        return None
    return f"MPN {fields.get('MPN')} encodes {mv:g} Ω but Value is {fields.get('Value')}"


def chip_size(s: str | None) -> str | None:
    m = re.search(r"(?<![\d.])" + _CHIP + r"(?![\d.])", s or "")
    return m.group(1) if m else None


# How to fix each issue, shown under it in the UI. `action` names a one-click fix the UI offers.
FIX: dict[str, dict[str, str]] = {
    "ipn_format": {"hint": "Symbol names must be an IPN like RES-00001. Re-create the part from the inbox or rename it."},
    "no_pins": {"hint": "The symbol has no pins. Replace it from the KiCad library browser or an LCSC import."},
    "no_footprint": {"hint": "Pick a footprint with \"Change footprint\" (KiCad library browser), or import one from LCSC."},
    "footprint_external": {"hint": "The footprint points outside the library. Copy it in with \"Change footprint\" so friends can use the part."},
    "footprint_missing": {"hint": "The footprint file was deleted or renamed. Pick a footprint again."},
    "pin_pad_mismatch": {"hint": "A symbol pin number has no pad with the same number, so that net never reaches copper. "
                                 "Open the pin map below: renumber the symbol pin to the pad it belongs to.",
                         "action": "pinmap"},
    "pad_unconnected": {"hint": "A copper pad has no symbol pin. Fine for mechanical/shield tabs you leave floating; "
                                "otherwise map a pin to it in the pin map below.", "action": "pinmap"},
    "package_mismatch": {"hint": "The MPN and the footprint disagree on size. Either change the footprint or run the "
                                 "LCSC/DigiKey pick to choose a part in the footprint's size."},
    "value_mismatch": {"hint": "The MPN encodes a different value than the Value field. Re-pick the part, or correct Value."},
    "no_courtyard": {"hint": "Footprint has no F.CrtYd outline, so DRC can't check part spacing. KiLO can draw one: "
                             "pads + body outline + IPC clearance (0.25 mm, 0.5 mm connectors).", "action": "courtyard"},
    "courtyard_small": {"hint": "The courtyard is smaller than the pads (usually the body outline drawn on F.CrtYd), "
                                "so DRC misses overlaps. KiLO can redraw it around pads + body.", "action": "courtyard"},
    "no_fab": {"hint": "Footprint has no F.Fab outline. Cosmetic; add one in the footprint editor if you want assembly drawings."},
    "no_3d": {"hint": "Fetch LCSC's model, upload the manufacturer's STEP file, or switch to a KiCad footprint that comes with one."},
    "3d_missing_file": {"hint": "The footprint names a 3D file that isn't there. Re-fetch it or point the footprint at the right file."},
    "3d_external": {"hint": "The 3D model lives outside the library, so it won't travel with the repo. Copy it into the library's 3dmodels folder."},
    "missing_mpn": {"hint": "Click Find & fill: KiLO looks the part up by its LCSC / DigiKey / Mouser number or Value.", "action": "fill"},
    "missing_manufacturer": {"hint": "Find & fill gets it from the suppliers.", "action": "fill"},
    "missing_description": {"hint": "Find & fill gets it from the suppliers, or type a short one, e.g. \"10k 1% 0402 resistor\".", "action": "fill"},
    "missing_datasheet": {"hint": "Find & fill gets the datasheet link from the suppliers.", "action": "fill"},
    "datasheet_not_url": {"hint": "Datasheet should be a link so it opens from KiCad. Find & fill can get one.", "action": "fill"},
    "missing_value": {"hint": "Set Value; it's what prints on the schematic."},
    "ipn_field_mismatch": {"hint": "The IPN field should equal the symbol name. Run tidy-fields or edit the field."},
    "no_supplier": {"hint": "Find & fill looks the MPN up at LCSC, DigiKey and Mouser.", "action": "fill"},
    "no_lcsc": {"hint": "Find & fill checks whether LCSC stocks it (needed for JLC assembly).", "action": "fill"},
    "lifecycle": {"hint": "Part is going away. Find a replacement and record it as Alt1_MPN, or swap the MPN."},
    "supplier_spec_mismatch": {"hint": "Order from this supplier and you'd get a part that doesn't meet the spec. Pick a "
                                       "matching part number there (the Distributors panel does it for resistors and "
                                       "capacitors), or correct the number, then Re-check suppliers.", "action": "crosscheck"},
    "supplier_other_mpn": {"hint": "Every supplier number should be the MPN or a recorded alternate, so a buyer knows what "
                                   "they're getting. If it's an acceptable second source, add it as an alternate; if not, "
                                   "replace the number.", "action": "crosscheck"},
    "category_suspect": {"hint": "Change category moves it (new IPN in that category's library). Designs that use the "
                                 "old IPN keep working, and Projects -> Re-link updates them.", "action": "recategorize"},
    "duplicate_mpn": {"hint": "Two IPNs are the same physical part. Merge one into the other from the LCSC pick card."},
}


def _issue(p: "Part", code: str, sev: str, area: str, msg: str) -> None:
    p.issues.append({"code": code, "severity": sev, "area": area, "message": msg, **FIX.get(code, {})})


def evaluate(p: "Part", lib: "Library") -> None:
    """Run the checks. Waived ones move to p.ignored: no score penalty, no badge, not counted as missing."""
    _evaluate(p, lib)
    waived = set(ignored_codes(p.fields))
    p.ignored = [i for i in p.issues if i["code"] in waived]
    p.issues = [i for i in p.issues if i["code"] not in waived]
    p.score = max(0, 100 - sum(PENALTY[i["severity"]] for i in p.issues))


def _evaluate(p: "Part", lib: "Library") -> None:
    p.issues = []
    f = p.fields
    kpl_fp_libs = set(lib.footprint_libs())

    # ---- identity
    if p.category is None:
        _issue(p, "ipn_format", "warn", "data", f"Name '{p.ipn}' is not a valid IPN (e.g. RES-00001)")
    if not p.pins:
        _issue(p, "no_pins", "error", "symbol", "Symbol has no pins")
    if p.category == "MSC":  # Miscellaneous is the fallback when an import couldn't tell
        from .recategorize import suggest
        if g := suggest(p):
            name = (config.category_by_prefix(g) or {}).get("name", g)
            _issue(p, "category_suspect", "warn", "data", f"Filed under Miscellaneous, but it looks like {name} ({g})")
            p.issues[-1]["suggest"] = g

    # ---- footprint
    ref = p.footprint_ref
    on_board = True
    if not ref:
        _issue(p, "no_footprint", "error", "footprint", "No footprint assigned")
    else:
        fp_lib = ref.split(":")[0]
        if fp_lib not in kpl_fp_libs:
            _issue(p, "footprint_external", "error", "footprint",
                   f"Footprint '{ref}' is not in the library")
        elif p.footprint is None:
            _issue(p, "footprint_missing", "error", "footprint", f"Footprint file for '{ref}' not found")

    if p.footprint:
        fp = p.footprint
        pins = {x["number"] for x in p.pins if x["number"]}
        pads = set(fp["pad_numbers"])
        missing_pads = sorted(pins - pads)
        extra_pads = sorted(pads - pins)
        if missing_pads:
            _issue(p, "pin_pad_mismatch", "error", "footprint",
                   f"Symbol pins with no pad: {', '.join(missing_pads[:12])}")
        if extra_pads:
            _issue(p, "pad_unconnected", "warn", "footprint",
                   f"Pads with no symbol pin: {', '.join(extra_pads[:12])}")
        m = re.search(r"_(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)_", f"_{ref.split(':')[-1]}_")
        if m:
            for src, size in _part_chip_sizes(p.fields).items():
                if size != m.group(1):
                    _issue(p, "package_mismatch", "error", "footprint",
                           f"{src} says {size} but the footprint is {m.group(1)}")
                    break
        if not fp["courtyard"]:
            _issue(p, "no_courtyard", "error", "footprint", "Footprint has no courtyard")
        elif fp.get("courtyard_ok") is False:
            _issue(p, "courtyard_small", "error", "footprint", "Courtyard doesn't cover all the pads")
        if not fp["fab"]:
            _issue(p, "no_fab", "info", "footprint", "Footprint has no fab layer")
        # ---- 3D
        visible = [m for m in p.models]
        if not visible:
            _issue(p, "no_3d", "error", "3d", "No 3D model")
        for m in visible:
            if not m["exists"]:
                _issue(p, "3d_missing_file", "error", "3d", f"3D model file not found: {m['path']}")
            elif not m["in_kpl"]:
                _issue(p, "3d_external", "warn", "3d", f"3D model lives outside the library: {m['path']}")
    vc = value_conflict(p.fields)
    if vc:
        _issue(p, "value_mismatch", "error", "data", vc)

    if not p.in_bom:  # mounting holes, fiducials, test points: nothing to buy
        return

    # ---- data
    for fd in config.field_schema():
        n = fd["name"]
        if fd.get("required") and n != "IPN" and not f.get(n, "").strip():
            sev = "warn" if n == "Datasheet" else "error"
            _issue(p, f"missing_{n.lower()}", sev, "data", f"Missing {n}")
    if f.get("Datasheet") and not is_url(f["Datasheet"]) and f["Datasheet"] != "~":
        _issue(p, "datasheet_not_url", "info", "data", "Datasheet is not a URL")
    if not f.get("Value"):
        _issue(p, "missing_value", "warn", "data", "Missing Value")
    if f.get("IPN") and f.get("IPN") != p.ipn:
        _issue(p, "ipn_field_mismatch", "warn", "data", f"IPN field '{f['IPN']}' != symbol name")

    # ---- supply chain
    if not any(f.get(k, "").strip() for k in ("LCSC", "DigiKey_PN", "Mouser_PN")):
        _issue(p, "no_supplier", "warn", "supplier", "No supplier part number (LCSC/DigiKey/Mouser)")
    elif not f.get("LCSC", "").strip():
        _issue(p, "no_lcsc", "info", "supplier", "No LCSC part - not JLC assemblable")
    lc = f.get("Lifecycle", "").lower()
    if any(w in lc for w in ("obsolete", "nrnd", "not recommended", "discontinued", "last time")):
        _issue(p, "lifecycle", "warn", "supplier", f"Lifecycle: {f['Lifecycle']}")

    # ---- the same part at every supplier? (offline: from the supplier cache; "Re-check suppliers" refreshes it)
    from .crosscheck import check as crosscheck
    for code, sev, msg, extra in crosscheck(p.category, f)["issues"]:
        _issue(p, code, sev, "supplier", msg)
        p.issues[-1].update(extra)


def missing_areas(p: "Part") -> dict[str, str]:
    """area -> worst severity, for UI badges."""
    order = {"info": 0, "warn": 1, "error": 2}
    out: dict[str, str] = {}
    for i in p.issues:
        a = i["area"]
        if a not in out or order[i["severity"]] > order[out[a]]:
            out[a] = i["severity"]
    return out


def summary(parts: list["Part"]) -> dict:
    counts: dict[str, int] = {}
    for p in parts:
        for i in p.issues:
            counts[i["code"]] = counts.get(i["code"], 0) + 1
    n = len(parts) or 1
    return {
        "parts": len(parts),
        "score": round(sum(p.score for p in parts) / n) if parts else 100,
        "clean": sum(1 for p in parts if not any(i["severity"] != "info" for i in p.issues)),
        "with_errors": sum(1 for p in parts if any(i["severity"] == "error" for i in p.issues)),
        "issue_counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
        "ignored": sum(len(getattr(p, "ignored", [])) for p in parts),
        "missing": {
            "footprint": sum(1 for p in parts if any(i["code"] in ("no_footprint", "footprint_missing", "footprint_external") for i in p.issues)),
            "3d": sum(1 for p in parts if any(i["area"] == "3d" and i["severity"] == "error" for i in p.issues)),
            "datasheet": sum(1 for p in parts if any(i["code"] == "missing_datasheet" for i in p.issues)),
            "mpn": sum(1 for p in parts if any(i["code"] == "missing_mpn" for i in p.issues)),
            "supplier": sum(1 for p in parts if any(i["code"] == "no_supplier" for i in p.issues)),
        },
    }
