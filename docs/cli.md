# Command line

Everything KiLO does in bulk is also a command. Run them from `app/backend` with uv, which uses KiLO's own Python:

```sh
cd app/backend
uv run kilo lint
uv run kilo --help            # every command; `uv run kilo specs --help` for one
```

Commands that change the library only **show** what they would do until you add `--apply`.
They work on the library KiLO is set to (`kilo library` shows which); `KILO_LIBRARY=<folder>` overrides it for one run.

## Running KiLO

| Command | |
|---|---|
| `kilo` or `kilo serve` | Run KiLO in this terminal and open it in the browser (`--port`, `--no-browser`) |
| `kilo tray` | Its own window plus the tray icon, no console (Windows; what the shortcuts run) |
| `kilo stop` | Stop a running KiLO |
| `kilo shortcut [--autostart]` | Desktop and Start-menu shortcuts; `--autostart` also starts KiLO at sign-in (Windows) |
| `kilo update [--check]` | Update KiLO to the latest version |
| `kilo --version` | |

## Libraries and KiCad

| Command | |
|---|---|
| `kilo library [path]` | Show, or set, the library for this computer |
| `kilo new-library PATH NAME` | Start a new library. `--title`, `--starter` (common resistors and capacitors), `--no-git`, `--no-ci`, `--use` (switch to it) |
| `kilo setup-kicad` | Connect KiCad to the library. `--library-only` switches KiCad's own libraries off; `--disconnect` undoes it |
| `kilo seed` | Add KiCad's power symbols (GND, +3V3…) to the library's power library |

## Parts

| Command | |
|---|---|
| `kilo passives RES 0402 10k 4.7k` | Make resistor or capacitor parts, JLC Basic first. Or `--series E24 --range 10 1M`. `--any` drops the Basic preference |
| `kilo import [folder]` | Collect the parts used in KiCad projects under a folder into the Import inbox |
| `kilo recategorize IPN PREFIX` | Move a part to another category: `kilo recategorize MSC-00001 MCU` |
| `kilo specs` | Fill the Specs field from LCSC (`--category RES`, `--all`, `--overwrite`, `--apply`) |
| `kilo tidy-fields` | Standardize fields: supplier slots, old field names, order (`--apply`) |
| `kilo pick-passives` | Choose LCSC parts for resistors and capacitors that have none (`--apply`) |
| `kilo pick-distributors [IPN…]` | Add matching DigiKey / Mouser numbers to resistors and capacitors (`--only digikey`, `--force` to re-pick, `--apply`) |
| `kilo fix-courtyards` | Add missing courtyards and redraw ones smaller than the pads (`--apply`) |
| `kilo regen-footprints` | Rebuild LCSC-converted footprints with KiLO's current converter (`--apply`) |

## Checks and reports

| Command | |
|---|---|
| `kilo lint` | Library health. `--strict` fails on errors (for CI); `--changed-since REF` checks only what changed since a git ref; `--github` writes GitHub annotations |
| `kilo crosscheck [IPN…]` | Supplier listings that don't meet the part's spec; `--refresh` fetches fresh listings (needs [API keys](suppliers.md)) |
| `kilo bom PROJECT [--qty N] [--live]` | A project's BOM; `--live` adds current prices and stock |

`kpl` still works as another name for `kilo`, for scripts written before KiLO was renamed.
