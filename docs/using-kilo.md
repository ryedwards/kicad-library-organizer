# Using KiLO

## The pages

| Page | What it's for |
|---|---|
| **Dashboard** | Library health score, counts of parts missing a footprint, 3D model, datasheet, MPN or supplier number, and the parts that need attention most |
| **Parts** | Search every field at once (`±0.1% 0603`, `C0G 50V`, an MPN). Filter by category, health or what's missing. Badges show symbol, footprint, 3D, data and supplier problems |
| **Part page** | Symbol, footprint and 3D views; field editor; health checklist with fixes; live stock and prices; where the part is used |
| **New part** | From an LCSC number or MPN (see [Getting started](getting-started.md#4-add-your-first-part)) |
| **Passives** | Resistors and capacitors in bulk: a list of values or an E-series range, one size, JLC Basic parts first |
| **Import inbox** | Collects the parts used in your existing KiCad designs and turns them into library parts |
| **Duplicates** | Parts that look like the same component; merge them (the others' IPNs are retired) or mark them distinct |
| **Projects & BOM** | How much of each design uses library parts; live-priced BOM; JLC BOM/CPL export; **Re-link** a design to library parts |
| **Design blocks** | Reusable circuit snippets, made from schematic sheets |
| **Git & sharing** | What changed, part by part, with before/after symbol views; commit, pull, push, branches, pull requests, collaborators |
| **KiCad & Settings** | Connect or disconnect KiCad, library-only mode, backups, category symbols, supplier API keys, the KiLO app (startup, quit, updates) |

## The health checklist

Each part page lists what's wrong with the part, worst first, and most items have a button that fixes
them: **Find & fill** looks the MPN up at LCSC, DigiKey and Mouser and fills in the gaps; the 3D panel
fetches a model; **Draw courtyard** adds a missing courtyard or redraws one that's smaller than the pads.

### Checks that don't apply

A mounting hole has no 3D model, and never will. Click **ignore** on the check (or **This part doesn't need
a 3D model** in the 3D panel). It stops counting against the part's health, for everyone using the library,
because it's saved in the part itself. **check again** brings it back.

## Moving a part to another category

Click the category badge on the part page (`ACME_Misc ▾`) and pick the right one. The part gets a new IPN
there (`MSC-00001` becomes, say, `MCU-00006`) with the same symbol, footprint, 3D model and fields. The old
IPN is retired, so designs that use it still resolve to the part; **Projects → Re-link** updates them.

Parts filed under Miscellaneous that look like they belong somewhere else get a warning with a one-click
**Move to …**.

## Supplier cross-checks

A part's LCSC, DigiKey and Mouser numbers are often parts from different manufacturers, and "10k" at every
supplier can still hide a 5% resistor or a 6.3 V capacitor. KiLO compares every listing with the LCSC part
(plus any Tolerance, Voltage, Power or Dielectric fields on the part):

- **Error:** a different value or size, or a *worse* tolerance, voltage, power, dielectric, tempco or
  current rating. (A better rating is fine.)
- **Warning:** the listing is a different MPN that isn't recorded as an alternate. If it's an acceptable
  second source, **Add … as an alternate** records it as `Alt1_MPN`. (The button isn't offered when that
  listing is also out of spec.)

The checks use KiLO's supplier cache, so they're instant and work offline. **Re-check suppliers** on the
part fetches fresh listings. The **DigiKey & Mouser pick** panel finds a matching number automatically for
resistors and capacitors, requiring the same ratings as the LCSC part.

## Specs

Each part can carry its key ratings on one line, taken from LCSC's parameters:
`10kΩ 62.5mW 50V Thick Film Resistor ±100ppm/℃ ±1% -55℃~+155℃`. New parts get it automatically.
Because the parts search looks in every field, it's how you find "the 0.1% resistors" or "every C0G 50V
capacitor". `kilo specs --apply` fills it in for existing parts.

## 3D models

The 3D panel on the part page can:

- **fetch** LCSC's model (pads named differently, such as `SH` and `SH1`/`SH2`, are matched by position),
- **upload** a manufacturer's STEP file,
- **adjust placement**: nudge, rotate and check it from the top, bottom and side,
- **replace** or **remove** it.

Models are stored in the library (`3dmodels/ACME.3dshapes`), so everyone gets them.

## Duplicates and merging

**Duplicates** groups parts with the same MPN or supplier number, or the same value and footprint. Merging
keeps one part: you choose which part's symbol and footprint to use and, field by field, which value wins.
The other MPNs become alternates, the others' IPNs are retired, and footprints nobody uses any more are
removed. **Different parts** stops a group from being flagged again.

## Switching libraries

Click the library name at the top of the sidebar. Pick a recent library, open a folder, clone one, or start
a new one. KiLO restarts on it and, if KiCad was connected, re-points KiCad too (backup first), so restart
KiCad afterwards. The choice is saved for this computer only.
