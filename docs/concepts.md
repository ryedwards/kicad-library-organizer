# Concepts

## Atomic parts

KiCad's own libraries are *generic*: one `R` symbol, and you choose the value, footprint and part number
for each placement. A KiLO library is **atomic**: each symbol is one real, orderable component, with
everything already decided.

| Field | Example |
|---|---|
| IPN (the symbol's name) | `RES-00042` |
| Value | `10k` |
| Footprint | `ACME_Resistors:R_0402_1005Metric` |
| 3D model | `${ACME_LIB_DIR}/3dmodels/ACME.3dshapes/R_0402_1005Metric.step` |
| MPN, Manufacturer | `0402WGF1002TCE`, UNI-ROYAL |
| Datasheet | the manufacturer's PDF |
| Specs | `10kΩ 62.5mW 50V Thick Film Resistor ±100ppm/℃ ±1%` |
| LCSC, DigiKey_PN, Mouser_PN | supplier part numbers, checked to be the same part |
| Alt1_MPN, Alt1_Manufacturer… | approved second sources |

So a schematic is a BOM: no field to fill in later, no footprint mismatch at layout, no "which 10k was it?".

## IPNs

Every part has an **internal part number**: a category prefix and a number, `RES-00042`. It's the symbol's
name in KiCad, so it's what schematics store.

- IPNs are **never reused**. When two parts are merged as duplicates, or a part moves to another
  category, the old IPN is *retired* in `merges.yaml` and points at the part that replaced it. Old designs
  keep working, and **Projects → Re-link** updates them.
- Numbers are handed out per category, one after the highest used (retired ones included).

## Categories

The prefix says what kind of part it is. Each category has its own symbol library, a default footprint
library and reference designator. The defaults:

`RES` Resistors · `CAP` Capacitors · `IND` Inductors · `FB` Ferrite beads · `DIO` Diodes · `TVS` TVS/ESD ·
`LED` LEDs · `BJT` · `FET` MOSFETs · `MCU` Microcontrollers · `PWR` Power ICs · `IFC` Interface ICs ·
`LOG` Logic · `ANA` Analog · `MEM` Memory · `SEN` Sensors · `OSC` Crystals & oscillators · `CON` Connectors ·
`SW` Switches · `RLY` Relays · `FUS` Fuses & PTCs · `MOD` Modules · `MEC` Mechanical · `MSC` Miscellaneous

They're defined in the library's `kpl.yaml`, so a library can add its own. **KiCad & Settings** sets the
stock KiCad symbol each category starts from.

## The library folder

A library is a folder, normally its own git repository:

```
kpl.yaml        library name, categories, required fields
symbols/        ACME_Resistors.kicad_sym, ACME_Capacitors.kicad_sym, …  (one symbol per part)
                ACME_Power.kicad_sym: power rails and flags (not parts)
footprints/     ACME_Resistors.pretty/, …
3dmodels/       ACME.3dshapes/
blocks/         design blocks: reusable circuit snippets
datasheets/
merges.yaml     retired IPNs
```

These are ordinary KiCad libraries: KiCad reads them directly, through the `${ACME_LIB_DIR}` path
variable, which KiLO sets when you **Connect KiCad**. KiLO's own data (supplier caches, the import inbox)
stays in KiLO's folder, never in the library.

### The library name

The name in `kpl.yaml` (`ACME`) prefixes every library KiCad sees, and those names are stored in every
schematic and board that uses the parts. That's why it's chosen once, when the library is made. Libraries
made before KiLO had this choice use `KPL` (`KPL_Resistors`, `${KPL_LIB_DIR}`), and keep it.

## Why the library is a separate repo

- **Different people, different pace.** The app changes when KiLO does; the library changes every time
  someone adds a part. Teams review library pull requests; they don't want app changes in them.
- **Several libraries.** One KiLO can switch between a work library and a personal one.
- **Licensing.** Parts converted from LCSC use EasyEDA's CAD data (see below), so most teams keep their
  library private, while KiLO itself is open source.

## Health

Every part gets a health score from 0 to 100. Errors (no footprint, pins that don't match pads, a
supplier part that doesn't meet the spec) cost more than warnings (no datasheet, a supplier selling a
different MPN). The dashboard shows the library's score and what needs attention. A check that doesn't
apply, such as a 3D model for a mounting hole, can be **ignored**: the waiver is saved in the part
(a hidden `ACME_Ignore` field), so everyone sees it.

## Where the CAD comes from

| Source | Used for | Terms |
|---|---|---|
| KiCad's own libraries and footprint generators | Passives, starter parts, any footprint picked from KiCad | CC-BY-SA 4.0 with the KiCad library exception: use in your designs freely |
| LCSC / EasyEDA | New parts from an LCSC number | EasyEDA's library terms: attribution required; the commercial-use grant is worded for use within EasyEDA/JLCEDA |
| Manufacturer files | STEP models you upload | The manufacturer's terms |

Every LCSC-converted part records `Source = JLCEDA/EasyEDA Official Library (…) - LCSC C…`, so they can be
found and replaced later with KiCad-generator footprints or manufacturer models if you need to.
