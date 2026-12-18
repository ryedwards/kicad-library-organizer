# KPL — KiCad Part Library

A curated, git-backed KiCad 10 library of **atomic parts**, plus a local web app to manage it.

Every part has one internal part number (IPN, e.g. `RES-00042`). That IPN locks together:

- symbol
- footprint
- 3D model
- MPN and manufacturer
- datasheet
- supplier PNs (LCSC/JLC, DigiKey, Mouser)

Placing `RES-00042` in a schematic means a specific, orderable, JLC-assemblable part, with nothing left to fill in later.

This repo is the **app**. The parts themselves live in a separate private library repo
([kpl-budget-library](https://github.com/ryedwards/kpl-budget-library)); the app finds it in a
sibling folder (`../kpl-budget-library`), or wherever `kpl library <path>` points it.

```
app/backend/   Python (FastAPI) – `kpl` CLI + API
app/frontend/  React web UI
kpl.cmd        Windows launcher (system tray);  kpl.sh for macOS/Linux
```

## Setup

Requirements: KiCad 10, git with [git-lfs](https://git-lfs.com), and [uv](https://docs.astral.sh/uv/).

```sh
git lfs install
git clone https://github.com/ryedwards/kicad-library-manager.git
git clone https://github.com/ryedwards/kpl-budget-library.git     # side by side
cd kicad-library-manager/app/backend
uv run kpl library                # shows which library it found
uv run kpl setup-kicad            # add KPL libs + KPL_LIB_DIR to KiCad (backs up your tables first)
uv run kpl setup-kicad --kpl-only # optional: also disable KiCad's stock libraries
```

Restart KiCad. The `KPL_*` libraries now show up in the symbol chooser and footprint browser, and 3D models resolve through `${KPL_LIB_DIR}`.

To undo: run `uv run kpl setup-kicad --disconnect`, or restore a backup from the Settings page. Backups are kept in `<kicad config>/kpl-backups/`.

To get library updates: `git pull` in the library repo. New parts appear in KiCad right away. Re-run `setup-kicad` only when a new category library has been added.

## The manager app

**Windows:** double-click **`kpl.cmd`** in the repo root. KPL starts in the **system tray** (a green **K** icon, possibly under the taskbar's **^** overflow arrow) with no console window, and opens your browser.
- **Click** the icon to open KPL.
- **Right-click** for: Open library folder, Open log, Restart server, Start with Windows, Quit KPL.
- You can also quit from **Settings → KPL app**, or with `uv run kpl stop`.

To get Desktop and Start-menu shortcuts with the KPL icon, run this once from a terminal. Add `--autostart` to also start KPL in the tray whenever you sign in:

```sh
cd app/backend && uv run kpl shortcut
```

To run in a console window instead (handy for debugging), use `kpl.cmd --console` or `uv run kpl serve`. In tray mode, output goes to `.cache/kpl.log`.

**macOS/Linux:** run `./kpl.sh`. It runs in the terminal; the tray icon is Windows-only for now.

The launcher handles the setup for you:
- Opens http://localhost:8765 in your browser.
- Rebuilds the web UI automatically after a `git pull` changes it. This needs Node.js; without it the existing build is served.
- If KPL is already running, it just opens the browser tab.
- If port 8765 is taken by another app, it picks the next free port.

The launch window starts minimized. Close it to stop KPL.

Other options are `kpl serve --no-browser`, `--port N` and `--build` (forces a UI rebuild). For frontend development, run `npm run dev` in `app/frontend`; it proxies `/api` to the backend.

| Page | What it does |
|---|---|
| Dashboard | Library health score; counts of parts missing a footprint, 3D model, datasheet, MPN or supplier PN |
| Parts | Searchable table. Each part shows red/amber badges for symbol, footprint, 3D, data and supplier problems |
| Part detail | Symbol, footprint and 3D views (rendered image plus an interactive STEP viewer); field editor; health checklist with fix-its; live stock and price |
| New part | Takes an LCSC # or MPN. KPL's own EasyEDA converter builds a KLC-style symbol and IPC footprint (courtyard, fab layer, silk cleanup) and places the 3D model from its geometry. A KiCad generator footprint is offered when its land pattern matches |
| Passives | Bulk-create atomic resistors and capacitors from E-series ranges, preferring JLC Basic parts |
| Import inbox | Gathers the parts used in existing designs and turns them into KPL parts |
| Projects & BOM | KPL compliance per project, live-priced BOM, JLC BOM/CPL export, re-link to KPL parts |
| Design blocks | Reusable circuit snippets, created from schematic sheets |
| Git & sharing | Per-part change list with before/after symbol diffs; commit, pull and push; branches and PRs; invite collaborators |
| KiCad & settings | Connect or disconnect KiCad, KPL-only mode, backups, supplier API status |

### Supplier API keys (optional)

Keys are read from the environment, from a gitignored `.env` in the app repo root, or from the Windows user environment. Settings → Supplier APIs tests each one live:

```
DIGIKEY_CLIENT_ID=...
DIGIKEY_CLIENT_SECRET=...
MOUSER_API_KEY=...        # Mouser *Search* API key (not the Order API key)
```

LCSC/JLC needs no key.

### CLI

```
kpl [serve]                web UI (default command)
kpl library [path]         show / set where the library repo is (per machine, kpl.local.json)
kpl tray                   run in the system tray, no console (Windows)
kpl stop                   stop a running KPL (tray or console)
kpl shortcut [--autostart] Desktop + Start-menu shortcuts (Windows)
kpl setup-kicad            connect to KiCad   (--kpl-only, --disconnect, --config-dir)
kpl import [root]          harvest parts from KiCad projects into the Import Inbox
kpl lint [--strict]        library rules check (the library repo's CI runs this on every PR; --changed-since REF)
kpl fix-courtyards         add missing courtyards, redraw ones smaller than the pads (--apply)
kpl regen-footprints       rebuild EasyEDA-converted footprints with KPL's LCSC converter (--apply)
kpl bom <project> [--qty N --live]
kpl seed                   (re)create the generic power symbols
```

## Contributing

- **Parts** go to the library repo by PR; its **Library rules** check (which runs this app's `kpl lint`) blocks merges that break a rule. See its README.
- **App changes** come here by PR; the **App tests** check must pass and the owner approves (CODEOWNERS).

## CAD provenance and licensing

This is why the library is a separate **private** repo. 
Parts converted from LCSC record `Source = JLCEDA/EasyEDA Official Library (…) - LCSC C…`. EasyEDA's library terms require attribution, and their commercial-use grant is worded for use *within* EasyEDA/JLCEDA. Decide for yourself whether that is acceptable for your use. Every such part is labeled, so it can be replaced later with a KiCad-generator footprint or a manufacturer model. Footprints and STEP models taken from KiCad's own generators are CC-BY-SA 4.0 with the KiCad library exception.
