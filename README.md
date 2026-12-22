# KiLO: the Library Organizer for KiCad

KiLO keeps a KiCad parts library that you can trust: every part in it is a specific, orderable component
with its symbol, footprint, 3D model, datasheet and supplier part numbers already filled in and checked.
Place `RES-00042` in a schematic and the BOM is done. There's nothing to look up later.

(*Kilo* is NATO for **K**, hence the logo.)

![The part page: symbol, footprint and 3D model, fields, and a health checklist that caught a DigiKey part with the wrong tempco](docs/images/part.png)

**What it does**

- **New parts from an LCSC number or MPN.** KiLO builds the symbol, an IPC footprint and a placed 3D
  model, fills in the MPN, datasheet, specs and LCSC/DigiKey/Mouser numbers, and files it in a category.
- **Bulk resistors and capacitors** from E-series ranges, JLC Basic parts first, with KiCad's own symbols and footprints.
- **Health checks with one-click fixes:** missing footprints, 3D models, datasheets or MPNs; pins that don't match pads;
  courtyards; duplicates; and supplier listings that aren't the same part (a 6.3 V capacitor where 50 V is needed).
- **Projects and BOMs:** which parts of a design aren't in the library yet, live-priced BOMs, JLC BOM/CPL export.
- **Sharing through git:** per-part change lists with before/after views, commit, pull, push and pull requests,
  plus a GitHub check that stops a PR from merging a broken part.

![Dashboard: library health, missing items and the parts that need attention](docs/images/dashboard.png)

## Get started

**Windows:** install [Git for Windows](https://git-scm.com/download/win) and [KiCad 10](https://www.kicad.org/download/), then

```sh
git clone https://github.com/ryedwards/kicad-library-organizer.git
```

and double-click **`kilo.cmd`** in the new folder. The first run takes about a minute: it installs
[uv](https://docs.astral.sh/uv/), which brings its own Python. You don't need Python or Node.js.

KiLO opens with a short checklist: **start a new library** (or clone your team's), **connect KiCad**, and
optionally add Desktop and Start-menu shortcuts. Restart KiCad and your library is in its symbol and footprint choosers.

**macOS/Linux:** run `./kilo.sh`. KiLO opens in your browser. (Tested mostly on Windows so far: please
[report](https://github.com/ryedwards/kicad-library-organizer/issues) anything that doesn't work.)

**Updating:** **KiCad & Settings → KiLO app → Update and restart**, shown whenever there's a new version
(the sidebar says *update*). Or `git pull` in the KiLO folder.

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install, your first library, your first part, using it in KiCad |
| [Concepts](docs/concepts.md) | Atomic parts, IPNs, categories, the library folder, why it's a separate repo |
| [Using KiLO](docs/using-kilo.md) | Every page; health checks and ignoring them; moving parts; supplier cross-checks; Specs; 3D models |
| [Working as a team](docs/teams.md) | Sharing the library through GitHub, pull requests, the Library rules check |
| [Supplier API keys](docs/suppliers.md) | Free DigiKey and Mouser keys, and keeping them safe |
| [Command line](docs/cli.md) | Every `kilo` command |
| [Troubleshooting](docs/troubleshooting.md) | Logs, ports, the tray icon, undoing the KiCad connection |
| [Developing KiLO](docs/development.md) | Code layout, tests, building the UI, pull requests |

## CAD licensing

Parts KiLO converts from LCSC use EasyEDA's CAD data. They're labeled (`Source = JLCEDA/EasyEDA Official
Library … - LCSC C…`), and EasyEDA's terms require attribution and word their commercial-use grant for use
*within* EasyEDA/JLCEDA, so decide whether that suits you. That's also why most teams keep their library
repo **private**. Footprints and 3D models from KiCad's own libraries and generators (all resistors and
capacitors made with **Passives**, and the starter parts) are CC-BY-SA 4.0 with the KiCad library exception.
See [Concepts](docs/concepts.md#where-the-cad-comes-from).

KiLO itself is [MIT licensed](LICENSE).

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems
privately, as described in [SECURITY.md](SECURITY.md).
