"""KiLO field schema and legacy field-name normalization."""
from __future__ import annotations

import re

# Canonical KiLO field -> legacy aliases seen in the wild (case/space/punct-insensitive)
ALIASES: dict[str, list[str]] = {
    "MPN": ["MPN", "Manufacturer_Part_Number", "Manufacturer Part Number", "Manufacturer Part",
            "Mfr Part", "MFR_PN", "PartNumber", "Part Number", "MP", "Mfr. #", "Mfr_PN"],
    "Manufacturer": ["Manufacturer", "Manufacturer_Name", "MFR", "Mfr", "Manufacturer Name", "Vendor"],
    "LCSC": ["LCSC", "LCSC Part", "LCSC Part #", "LCSC#", "LCSC_PN", "LCSC Part Number",
             "JLCPCB Part Number", "JLCPCB Part #", "JLC", "JLCPCB", "Supplier Part"],
    "DigiKey_PN": ["DigiKey_PN", "Digi-Key_PN", "DigiKey Part Number", "Digi-Key Part Number",
                   "DK_PN", "DigiKey", "Digikey"],
    "Mouser_PN": ["Mouser_PN", "Mouser Part Number", "Mouser", "Mouser Part #"],
    "Datasheet": ["Datasheet", "DK_Datasheet_Link"],
    "Description": ["Description", "ki_description"],
    "Package": ["Package", "Case", "Package / Case"],
    "Lifecycle": ["Lifecycle", "Status", "Part Status"],
    "JLC_Type": ["JLC_Type", "JLCPCB Part Class", "JLC Part Class", "LCSC Class"],
}

# Fields that are noise from vendor tools - dropped on import
DROP = {"Mouser Price/Stock", "Arrow Part Number", "Arrow Price/Stock", "DK_Detail_Page",
        "Height", "Family", "Category", "SuppliersPartNumber", "uuid", "KLC_S6.2",
        "Supplier", "Sim.Pins", "Sim.Device", "Mouser Testing Part Number",
        "Mouser Testing Price/Stock", "Supplier Part", "Manufacturer Part", "private"}


def is_junk(name: str) -> bool:
    """Vendor/simulation noise that KiLO parts don't carry (SPICE Sim.* fields, KLC notes, EasyEDA uuids...)."""
    return name in DROP or name.startswith("Sim.")

KICAD_BUILTIN = {"Reference", "Value", "Footprint", "Datasheet", "Description", "ki_keywords",
                 "ki_fp_filters", "ki_description", "ki_locked"}


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


_LOOKUP = {_key(a): canon for canon, al in ALIASES.items() for a in al}


def canonical(name: str) -> str | None:
    return _LOOKUP.get(_key(name))


_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def clean_text(v: str | None) -> str:
    """Strip zero-width / bidi control characters that sneak in from web copy-paste."""
    return _INVISIBLE.sub("", v or "").strip()


def norm_pn(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", clean_text(s).upper())


def normalize(props: dict[str, str]) -> dict[str, str]:
    """Map legacy property names onto KiLO names. Keeps unknown fields,
    drops vendor noise, never overwrites a non-empty canonical value."""
    out: dict[str, str] = {}
    for k, v in props.items():
        v = clean_text(v)
        if is_junk(k) and canonical(k) is None:
            continue
        c = canonical(k) or k
        if c in ("~",):
            continue
        if c == "Datasheet" and v in ("~", ""):
            v = ""
        if c == "LCSC":
            m = re.search(r"C\d{3,}", v.upper())
            v = m.group(0) if m else v
        if not out.get(c):
            out[c] = v
    return out


def is_url(s: str | None) -> bool:
    return bool(s) and bool(re.match(r"https?://", s.strip()))
