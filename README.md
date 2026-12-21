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

## Getting started

**Windows:** you need [Git for Windows](https://git-scm.com/download/win) and [KiCad 10](https://www.kicad.org/download/). Then:

```sh
git clone https://github.com/ryedwards/kicad-library-manager.git
```

and double-click **`kpl.cmd`** in the cloned folder. KPL opens in its own window. That's it:

- The first run sets itself up in about a minute. It installs [uv](https://docs.astral.sh/uv/), which brings its own Python, and KPL's packages. You don't need Python or Node.js.
- KPL opens with a short checklist. Every step is a button:
  1. **Get the parts library:** clone your team's library (it goes next to the app), or open a folder you already have.
  2. **Connect KiCad:** adds the `KPL_*` libraries and the `KPL_LIB_DIR` path to KiCad. Your KiCad settings are backed up first.
  3. **Add shortcuts** (optional): Desktop and Start-menu shortcuts.
- Restart KiCad. The `KPL_*` libraries now show up in the symbol chooser and footprint browser.

**macOS/Linux:** run `./kpl.sh`. It installs uv if needed and runs KPL in the terminal.

**Switching libraries:** click the library name at the top of the sidebar, or **Settings → Library → Switch library…**. Pick a recent library, paste or browse to a folder, or clone one from a git URL. KPL restarts on the new library and re-points KiCad (if KiCad was connected). The choice is saved per computer in `kpl.local.json`. The command-line equivalent is `kpl library <path>`. A `KPL_LIBRARY` environment variable overrides both.

To get library updates: `git pull` in the library folder, or **Git & sharing → Pull**. New parts appear in KiCad right away.

To undo the KiCad connection: **Settings → Disconnect**, or restore a backup there. Backups are kept in `<kicad config>/kpl-backups/`.

## The manager app

On Windows, KPL runs in **its own window**, using Microsoft Edge WebView2, which comes with Windows 10/11. It also keeps a green **K** icon in the **system tray** (possibly under the taskbar's **^** overflow arrow):
- **Closing the window doesn't quit KPL.** It keeps running in the tray, so nothing is lost if you close it by accident. Click the **K** icon to bring the window back.
- **Right-click** the icon for: Open in browser, Open library folder, Open log, Restart server, Start with Windows, **Quit KPL**.
- You can also quit from **Settings → KPL app**, or with `uv run kpl stop`.
- Starting KPL again while it's running just brings its window to the front.
- The window remembers its size and position. Exports (JLC BOM/CPL) ask where to save; datasheet and GitHub links open in your normal browser.
- If WebView2 isn't available, KPL opens in your browser instead.

On macOS/Linux, KPL opens in your browser.

If something goes wrong, run `kpl.cmd --console` to see messages as they happen (extra options pass through, e.g. `kpl.cmd --console --port 9000`). In tray mode, output goes to `.cache/kpl.log`.

The launcher:
- Serves KPL on http://localhost:8765, which you can also open in any browser.
- If port 8765 is taken by another app, it picks the next free port.

The backend is a FastAPI app (`app/backend/kpl/server.py`) served by uvicorn; the UI is React (`app/frontend`). The built UI (`app/frontend/dist`) is committed, so running KPL never needs Node.js. **If you change the UI**, run `npm run build` in `app/frontend` and commit `dist/` too. The `App tests` check fails otherwise. For UI development, run `npm run dev` in `app/frontend`; it proxies `/api` to the backend.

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
kpl [serve]                web UI in this console (default command; --port, --no-browser, --reload)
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
