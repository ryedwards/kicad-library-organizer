# KiLO — Library Organizer for KiCad

KiLO manages a curated, git-backed KiCad 10 library of **atomic parts** and design blocks: one app to add, check, fix and share them.
(*Kilo* is NATO for **K**, hence the logo.)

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
sibling folder (`../kpl-budget-library`), or wherever `kilo library <path>` points it.

The library names its own KiCad libraries: this one uses `KPL_Resistors`, `KPL_Diodes` and so on, and the
`KPL_LIB_DIR` path variable, set in its `kpl.yaml`. (KPL is the app's name from before it became KiLO.)
Those names are stored in every schematic and board that uses the parts, so they stay as they are.

```
app/backend/   Python (FastAPI) – `kilo` CLI + API
app/frontend/  React web UI
kilo.cmd       Windows launcher (own window + system tray);  kilo.sh for macOS/Linux
```

## Getting started

**Windows:** you need [Git for Windows](https://git-scm.com/download/win) and [KiCad 10](https://www.kicad.org/download/). Then:

```sh
git clone https://github.com/ryedwards/kicad-library-organizer.git
```

and double-click **`kilo.cmd`** in the cloned folder. KiLO opens in its own window. That's it:

- The first run sets itself up in about a minute. It installs [uv](https://docs.astral.sh/uv/), which brings its own Python, and KiLO's packages. You don't need Python or Node.js.
- KiLO opens with a short checklist. Every step is a button:
  1. **Get the parts library:** clone your team's library (it goes next to the app), or open a folder you already have.
  2. **Connect KiCad:** adds the `KPL_*` libraries and the `KPL_LIB_DIR` path to KiCad. Your KiCad settings are backed up first.
  3. **Add shortcuts** (optional): Desktop and Start-menu shortcuts.
- Restart KiCad. The `KPL_*` libraries now show up in the symbol chooser and footprint browser.

**macOS/Linux:** run `./kilo.sh`. It installs uv if needed and runs KiLO in the terminal.

**Switching libraries:** click the library name at the top of the sidebar, or **Settings → Library → Switch library…**. Pick a recent library, paste or browse to a folder, or clone one from a git URL. KiLO restarts on the new library and re-points KiCad (if KiCad was connected). The choice is saved per computer in `kilo.local.json`. The command-line equivalent is `kilo library <path>`. A `KILO_LIBRARY` environment variable overrides both (the older `KPL_LIBRARY` still works).

To get library updates: `git pull` in the library folder, or **Git & sharing → Pull**. New parts appear in KiCad right away.

To undo the KiCad connection: **Settings → Disconnect**, or restore a backup there. Backups are kept in `<kicad config>/kilo-backups/`.

## The app

On Windows, KiLO runs in **its own window**, using Microsoft Edge WebView2, which comes with Windows 10/11. It also keeps a green **K** icon in the **system tray** (possibly under the taskbar's **^** overflow arrow):
- **Closing the window doesn't quit KiLO.** It keeps running in the tray, so nothing is lost if you close it by accident. Click the **K** icon to bring the window back.
- **Right-click** the icon for: Open in browser, Open library folder, Open log, Restart server, Start with Windows, **Quit KiLO**.
- You can also quit from **Settings → KiLO app**, or with `uv run kilo stop`.
- Starting KiLO again while it's running just brings its window to the front.
- The window remembers its size and position. Exports (JLC BOM/CPL) ask where to save; datasheet and GitHub links open in your normal browser.
- If WebView2 isn't available, KiLO opens in your browser instead.

On macOS/Linux, KiLO opens in your browser.

If something goes wrong, run `kilo.cmd --console` to see messages as they happen (extra options pass through, e.g. `kilo.cmd --console --port 9000`). In tray mode, output goes to `.cache/kilo.log`.

The launcher:
- Serves KiLO on http://localhost:8765, which you can also open in any browser.
- If port 8765 is taken by another app, it picks the next free port.

The backend is a FastAPI app (`app/backend/kilo/server.py`) served by uvicorn; the UI is React (`app/frontend`). The built UI (`app/frontend/dist`) is committed, so running KiLO never needs Node.js. **If you change the UI**, run `npm run build` in `app/frontend` and commit `dist/` too. The `App tests` check fails otherwise. For UI development, run `npm run dev` in `app/frontend`; it proxies `/api` to the backend.

| Page | What it does |
|---|---|
| Dashboard | Library health score; counts of parts missing a footprint, 3D model, datasheet, MPN or supplier PN |
| Parts | Searchable table. Each part shows red/amber badges for symbol, footprint, 3D, data and supplier problems |
| Part detail | Symbol, footprint and 3D views (rendered image plus an interactive STEP viewer); field editor; health checklist with fix-its; live stock and price |
| 3D model panel | Fetch LCSC's model (renamed pads such as `SH` vs `SH1`/`SH2` are lined up by position), upload a manufacturer's STEP file, nudge or rotate it into place, replace or remove it |
| New part | Takes an LCSC # or MPN. KiLO's own EasyEDA converter builds a KLC-style symbol and IPC footprint (courtyard, fab layer, silk cleanup) and places the 3D model from its geometry. A KiCad generator footprint is offered when its land pattern matches |
| Passives | Bulk-create atomic resistors and capacitors from E-series ranges, preferring JLC Basic parts |
| Import inbox | Gathers the parts used in existing designs and turns them into library parts |
| Projects & BOM | Library compliance per project, live-priced BOM, JLC BOM/CPL export, re-link to library parts |
| Design blocks | Reusable circuit snippets, created from schematic sheets |
| Git & sharing | Per-part change list with before/after symbol diffs; commit, pull and push; branches and PRs; invite collaborators |
| KiCad & settings | Connect or disconnect KiCad, library-only mode (KiCad's own libraries switched off), backups, supplier API status |

**Health checks that don't apply** (no 3D model on a mounting hole, say): click **ignore** on the check, or
**This part doesn't need a 3D model** in the 3D panel. The waiver is saved in the part itself (a hidden
`KPL_Ignore` field), so everyone using the library sees it, and **check again** undoes it.

**Wrong category?** Click the category badge on a part (for example `KPL_Misc ▾`) and pick another. The part
gets a new IPN in that category's library; the old IPN is retired in `merges.yaml`, never reused, and resolves
to the new one, so designs that use it keep working (**Projects → Re-link** updates them). Parts filed under
Miscellaneous that look like they belong elsewhere get a health warning with a one-click move.

**Same part at every supplier?** A part's LCSC, DigiKey and Mouser numbers are often different
manufacturer parts, and "10k" everywhere can still hide a 5% resistor or a 6.3 V capacitor. The health
checks compare every listing with the LCSC part (plus any Tolerance / Voltage / Power / Dielectric fields):
a different value or size, or a worse tolerance, voltage, power, dielectric, tempco or current rating,
is an error. A listing that's a different MPN and not a recorded alternate is a warning, with one click to add
it as an alternate. Checks read KiLO's supplier cache; **Re-check suppliers** on the part (or
`kilo crosscheck --refresh`) fetches fresh listings.

**Specs:** each part can carry its key ratings on one line, from LCSC's parameter table, e.g.
`10kΩ 62.5mW 50V Thick Film Resistor ±100ppm/℃ ±1% -55℃~+155℃`. The parts search looks in every field,
so `±0.1% 0603` or `C0G 50V` finds matching parts. New parts get Specs automatically; `kilo specs` fills it in for existing ones.

### Supplier API keys (optional)

LCSC/JLC needs no key. DigiKey and Mouser keys add their stock, prices, datasheets and part numbers to
**Find & fill** and the R/C pickers. Both are free.

**DigiKey** (Product Information API v4):
1. Sign in at [developer.digikey.com](https://developer.digikey.com) with a DigiKey account.
2. Create an **organization**, then **Create Production App** in it. Don't use a sandbox app: those return dummy data.
3. Tick **Product Information v4** for the app. No callback URL is needed.
4. Copy the app's **Client ID** and **Client Secret**.

**Mouser** (Search API):
1. Sign in to, or create, a My Mouser account at [mouser.com](https://www.mouser.com).
2. Request a **Search API** key at [mouser.com/api-search](https://www.mouser.com/api-search/). It arrives by email once approved.
3. Use the **Search API** key. Mouser's Order API key is a different key and won't work for part lookups.

Paste them in **Settings → Supplier APIs → set up**. KiLO tests each key straight away and shows
green when it works. The portals rename their menus now and then; the steps stay the same.

**Keeping keys safe**
- Keys pasted in the app go into **Windows Credential Manager** (macOS: Keychain; Linux: the Secret Service keyring), stored under the name `KiLO`. That's encrypted to your login and outside the app and library folders, so they can't be committed by accident. KiLO never displays a saved key again.
- The keys are **yours**: don't put them in the library repo, a shared drive, a ticket or chat. Everyone on the team gets their own.
- If a key leaks, revoke it at the supplier (DigiKey: reset the app's secret; Mouser: request a new key) and paste the new one.
- To remove one: **Settings → remove saved key**, or delete the `KiLO` entries in Credential Manager.
- Already have the keys as Windows environment variables? **Settings → move to KiLO** copies them into
  Credential Manager, checks they read back, then deletes the variables.

For scripts and CI, environment variables still work and take priority over a saved key:

```
DIGIKEY_CLIENT_ID=...
DIGIKEY_CLIENT_SECRET=...
MOUSER_API_KEY=...        # Mouser *Search* API key (not the Order API key)
```

(A `.env` file in the app folder is no longer read: it kept keys in plain text inside the app's folder.)

### Command line

Everything the app does in bulk is also a command. Run them from `app/backend` with uv, which uses the app's own Python:

```sh
cd app/backend
uv run kilo specs            # e.g. preview the Specs fill; add --apply to write
```

The commands marked `--apply` only show what they would change until you add it.

```
kilo [serve]                web UI in this console (default command; --port, --no-browser, --reload)
kilo library [path]         show / set where the library repo is (per machine, kilo.local.json)
kilo tray                   run in its own window + system tray, no console (Windows)
kilo stop                   stop a running KiLO (tray or console)
kilo shortcut [--autostart] Desktop + Start-menu shortcuts (Windows)
kilo setup-kicad            connect to KiCad   (--library-only, --disconnect, --config-dir)
kilo import [root]          harvest parts from KiCad projects into the Import Inbox
kilo lint [--strict]        library rules check (the library repo's CI runs this on every PR; --changed-since REF)
kilo recategorize IPN PREFIX  move a part to another category, e.g. MSC-00001 MCU (new IPN; old one resolves to it)
kilo crosscheck [IPN...]    flag supplier listings that don't meet the part's spec (--refresh to fetch fresh)
kilo specs [IPN...]         fill the Specs field from LCSC (--apply; --category RES, --all, --overwrite)
kilo tidy-fields            standardize part fields: supplier slots, legacy names, field order (--apply)
kilo pick-passives          choose LCSC parts for generic resistors/capacitors, JLC Basic first (--apply)
kilo pick-distributors      add DigiKey / Mouser PNs to generic resistors/capacitors (--apply)
kilo fix-courtyards         add missing courtyards, redraw ones smaller than the pads (--apply)
kilo regen-footprints       rebuild EasyEDA-converted footprints with KiLO's LCSC converter (--apply)
kilo bom <project> [--qty N --live]
kilo seed                   (re)create the generic power symbols
```

`kpl` still works as another name for `kilo`, for scripts written before the rename.

## Contributing

- **Parts** go to the library repo by PR; its **Library rules** check (which runs this app's `kilo lint`) blocks merges that break a rule. See its README.
- **App changes** come here by PR; the **App tests** check must pass and the owner approves (CODEOWNERS).

## CAD provenance and licensing

Parts converted from LCSC record `Source = JLCEDA/EasyEDA Official Library (…) - LCSC C…`. EasyEDA's library terms require attribution, and their commercial-use grant is worded for use *within* EasyEDA/JLCEDA. Decide for yourself whether that is acceptable for your use. Every such part is labeled, so it can be replaced later with a KiCad-generator footprint or a manufacturer model. Footprints and STEP models taken from KiCad's own generators are CC-BY-SA 4.0 with the KiCad library exception.

Because of those EasyEDA terms, the parts library is kept in a separate, **private** repo.
