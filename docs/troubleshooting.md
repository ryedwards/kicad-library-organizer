# Troubleshooting

## See what KiLO is doing

- **Windows:** start it with `kilo.cmd --console` instead. Messages appear as they happen, and closing that window stops KiLO.
  Extra options pass through: `kilo.cmd --console --port 9000`.
- In tray mode, output goes to `.cache/kilo.log` in the KiLO folder (tray menu → **Open log**).
- **macOS/Linux:** `kilo.sh` already runs in the terminal.

## KiLO doesn't open, or opens and closes

- Is it already running? Starting it again only brings its window to the front. Look for the green **K** in the tray
  (maybe under the **^** arrow), or open http://localhost:8765.
- Port 8765 taken by another program: KiLO uses the next free port, and the console shows which.
  Or pick one: `kilo.cmd --console --port 9000`.
- No window, only a browser tab: KiLO's window uses Microsoft Edge WebView2, part of Windows 10/11. Without it, KiLO opens in your browser instead.
- uv failed to install: install it yourself (`winget install astral-sh.uv`), then run `kilo.cmd` again.

## The tray icon is missing or blank

The tray hides new icons under the **^** arrow; drag the **K** onto the taskbar to keep it visible. If the slot is
blank, restart KiLO (**Settings → Quit KiLO**, or `uv run kilo stop` in `app/backend`), then start it again.

## The window is off-screen

KiLO remembers its window position. If a monitor was unplugged, delete `.cache/window.json` in the KiLO folder and start it again.

## KiCad doesn't show the library

- **Restart KiCad** after connecting: it reads its library tables only at startup.
- **KiCad & Settings** shows the path variable and each table. **Connect KiCad** again if anything is red.
- KiCad was open while you connected? KiCad may have written its old tables back when it closed. Close KiCad, connect again, then start KiCad.
- Symbols show but footprints or 3D models don't: the path variable (`${KPL_LIB_DIR}` or your library's) has to point at the library folder. **Preferences → Configure Paths** in KiCad shows it.

## Undo the KiCad connection

**KiCad & Settings → Disconnect** removes KiLO's libraries and its path variable. Every change KiLO makes to KiCad's
settings is backed up first, in `kilo-backups` inside KiCad's configuration folder
(Windows: `%APPDATA%\kicad\10.0\kilo-backups`), and **Restore** on that page puts any backup back.

## Git

- **Clone or push asks for a password and fails:** sign in with the GitHub CLI (`gh auth login`), or let Git
  Credential Manager's window sign you in.
- **3D models are tiny text files:** Git LFS wasn't set up when you cloned. Run `git lfs install` and `git lfs pull` in the library folder.
- **Pull is refused:** you have uncommitted changes that conflict with the incoming ones. Commit them (**Git & sharing**) and pull again.

## Supplier data

- DigiKey or Mouser shows red in **Settings**: see [Supplier API keys](suppliers.md). A DigiKey *sandbox* app returns dummy data; use a production app.
- An environment variable overrides a key saved in KiLO; **Settings** says which one is in use.

## Updating says it can't

- "local changes": something in the KiLO folder was edited. `git status` there shows what; `git stash` or `git checkout -- <file>` clears it.
- "Couldn't reach GitHub": you're offline, or behind a proxy that blocks git.
- Downloaded as a ZIP: download the new version, or clone it instead so updates are one click.

## Still stuck?

Open an [issue](https://github.com/ryedwards/kicad-library-organizer/issues) with what you did, what happened, and the end of `.cache/kilo.log`.
