# Getting started

## 1. Install

You need **Git** and **KiCad 10**.

**Windows**

1. Install [Git for Windows](https://git-scm.com/download/win) (it includes Git LFS, which stores 3D models) and
   [KiCad 10](https://www.kicad.org/download/). Open KiCad once, so it creates its settings.
2. Get KiLO:
   ```sh
   git clone https://github.com/ryedwards/kicad-library-organizer.git
   ```
   (Or **Code → Download ZIP** on GitHub. A clone is better: KiLO can then update itself.)
3. Double-click **`kilo.cmd`** in the folder. The first run installs [uv](https://docs.astral.sh/uv/) and
   KiLO's packages, which takes about a minute. uv brings its own Python; you don't need Python or Node.js.

KiLO opens in its own window and puts a green **K** in the system tray (maybe under the **^** arrow).
Closing the window doesn't quit KiLO; the tray icon brings it back, and right-clicking it has **Quit KiLO**.

**macOS / Linux**

```sh
git clone https://github.com/ryedwards/kicad-library-organizer.git
cd kicad-library-organizer
./kilo.sh
```

KiLO runs in that terminal (Ctrl+C stops it) and opens in your browser at http://localhost:8765.

## 2. Get a library

The welcome checklist offers three ways:

- **Start a new library.** Pick a **name**: it becomes the prefix of everything KiCad sees, so `ACME`
  gives `ACME_Resistors`, `ACME_Capacitors` and the `${ACME_LIB_DIR}` path variable. Schematics store
  these names, so choose it once: short, uppercase, and different from your other libraries.
  - **Add starter parts** adds 11 common JLC Basic resistors and capacitors (0402/0603), with KiCad's own
    symbols and footprints, so you have something to place right away.
  - **Add the Library rules check** adds a GitHub Actions workflow for when you share the library
    (see [Working as a team](teams.md)).
  - The new folder goes next to the KiLO folder unless you give a full path, and becomes a git repository
    with a first commit.
- **Clone my team's library** from its git URL. If GitHub asks you to sign in, a window opens.
- **Open a folder I already have.**

You can switch any time: click the library name at the top of the sidebar.

## 3. Connect KiCad

Click **Connect KiCad**. KiLO backs up your KiCad settings, then adds the library's symbol, footprint and
design-block libraries and its path variable. **Restart KiCad** and the libraries are in the symbol chooser
and footprint browser.

**KiCad & Settings** can undo it (**Disconnect**) or restore any backup. It can also switch KiCad's own
libraries off (**library-only mode**), so only checked parts can be placed.

## 4. Add your first part

**New part** takes an LCSC part number (`C2040`) or an MPN. KiLO:

1. fetches the part from LCSC,
2. builds a symbol and an IPC-style footprint (courtyard, fab layer, cleaned-up silkscreen), or offers a
   KiCad generator footprint when its land pattern matches,
3. places the 3D model,
4. fills in the MPN, manufacturer, datasheet, Specs and supplier numbers,
5. files it in a category with the next free IPN, such as `MCU-00001`.

Check it on the part page: symbol, footprint and 3D views side by side, and a **health checklist**. Most
problems on it have a one-click fix.

For resistors and capacitors use **Passives**: choose values (or an E-series range) and a size, and it makes one part per
value, JLC Basic parts first.

## 5. Use it in KiCad

In the schematic editor, add a symbol and search for the value, MPN or IPN. Every field is filled in and
the footprint is already assigned. **Projects & BOM** in KiLO shows how much of a design uses library
parts, exports JLC BOM/CPL files, and **Re-link** swaps a design's old symbols for library parts.

## 6. Commit

**Git & sharing** lists what changed, part by part, with before/after views. Commit there. To share the
library, push it to GitHub: see [Working as a team](teams.md).

## Next

- [Concepts](concepts.md): what an atomic part is, and how the library is laid out
- [Using KiLO](using-kilo.md): the rest of the app
- [Supplier API keys](suppliers.md): DigiKey and Mouser stock, prices and part numbers
