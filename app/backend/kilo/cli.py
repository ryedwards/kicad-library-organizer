"""kilo command line: serve | shortcut | seed | setup-kicad | import | lint | bom"""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path


def _kpl_at(url: str) -> bool:
    """True if a KiLO server already answers at url."""
    import httpx
    try:
        return httpx.get(url + "/api/ping", timeout=1.0).json().get("app") in ("kilo", "kpl")
    except Exception:
        return False


def _port_free(host: str, port: int) -> bool:
    import socket
    with socket.socket() as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


UI_TOP_FILES = ("index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json")


def ui_fingerprint(fe: Path) -> str:
    """Hash of the web UI's sources (line endings normalized). Same as app/frontend/scripts/stamp.mjs,
    which writes it to dist/.source-hash after every `npm run build`."""
    import hashlib
    files = sorted({p.relative_to(fe).as_posix() for p in (fe / "src").rglob("*") if p.is_file()}
                   | {n for n in UI_TOP_FILES if (fe / n).exists()})
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode("latin-1") + b"\0")
        h.update((fe / f).read_bytes().replace(b"\r\n", b"\n"))
        h.update(b"\0")
    return h.hexdigest()


def ui_build_current() -> bool:
    from . import config
    stamp = config.FRONTEND_DIST / ".source-hash"
    fe = config.FRONTEND_DIST.parent
    return (config.FRONTEND_DIST / "index.html").exists() and stamp.exists() \
        and stamp.read_text(encoding="utf-8").strip() == ui_fingerprint(fe)


def _ensure_frontend(force: bool = False, quiet: bool = False) -> None:
    """Rebuild the web UI only if its sources changed since the committed build (needs Node/npm then).
    A normal clone or pull comes with a current build, so Node isn't needed to run KiLO."""
    import shutil
    import subprocess
    from . import config
    fe = config.FRONTEND_DIST.parent
    if not (fe / "package.json").exists():
        return
    index = config.FRONTEND_DIST / "index.html"
    if not force and ui_build_current():
        return
    npm = shutil.which("npm")
    if not npm:
        msg = "Node.js/npm not found - " + ("using the existing (older) UI build." if index.exists()
                                           else "the web UI can't be built. Install Node.js LTS.")
        print(msg)
        return
    print("Building the KiLO web UI (one-time after updates)...")
    kw = {}
    if quiet:  # no console windows popping up from the tray; output goes to the log
        kw = {"stdout": sys.stdout, "stderr": subprocess.STDOUT, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    if not (fe / "node_modules").exists():
        subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=fe, check=True, **kw)
    subprocess.run([npm, "run", "build"], cwd=fe, check=True, **kw)


def cmd_serve(a):
    import uvicorn
    host, port = a.host, a.port
    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    if _kpl_at(url):
        print(f"KiLO is already running on {url} - opening it.")
        if not a.no_browser:
            webbrowser.open(url)
        return
    if not _port_free(host, port):
        for p in range(port + 1, port + 20):
            if _port_free(host, p):
                print(f"Port {port} is busy, using {p}.")
                port = p
                break
        url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    if not a.no_build:
        try:
            _ensure_frontend(force=a.build)
        except Exception as e:  # never block the server on a failed UI build
            print(f"UI build failed ({e}); serving the previous build if there is one.")
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"KiLO on {url}  (close this window or press Ctrl+C to stop)")
    if a.reload:
        uvicorn.run("kilo.server:app", host=host, port=port, reload=True, log_level="warning")
        return
    from . import server as srv
    s = uvicorn.Server(uvicorn.Config("kilo.server:app", host=host, port=port, log_level="warning"))
    relaunch = {"on": False}

    def do_relaunch():  # library switched: config.LIB_DIR is fixed per process, so run a fresh one here
        relaunch["on"] = True
        s.should_exit = True

    srv.set_shutdown_hook(lambda: setattr(s, "should_exit", True), mode="console")
    srv.set_relaunch_hook(do_relaunch)
    s.run()
    if relaunch["on"]:
        import subprocess
        print("Library switched - restarting KiLO.")
        sys.exit(subprocess.call([sys.executable, "-m", "kilo", "serve", "--host", host, "--port", str(port),
                                  "--no-browser", "--no-build"]))


def cmd_tray(a):
    from . import tray
    tray.run(port=a.port, quiet=a.quiet)


def cmd_stop(a):
    import httpx
    url = f"http://localhost:{a.port}"
    if not _kpl_at(url):
        print(f"KiLO is not running on {url}.")
        return
    r = httpx.post(url + "/api/app/quit", headers={"X-KiLO": "1"}, timeout=5)
    print("KiLO stopped." if r.status_code == 200 else f"Couldn't stop KiLO: {r.text}")


def cmd_shortcut(a):
    """Create Desktop and Start-menu shortcuts that start KiLO in the system tray (Windows)."""
    import os
    from . import config
    if os.name != "nt":
        sys.exit(f"Shortcuts are Windows-only; run {config.REPO_ROOT / 'kilo.sh'} instead.")
    from . import tray
    made = tray.make_shortcuts()
    if a.autostart:
        tray.set_autostart(True)
        made.append(str(tray.STARTUP_LNK))
    print("Created:\n" + "\n".join(made))


def cmd_seed(a):
    """Seed generic symbols (power rails/flags) into KPL_Power from KiCad stock."""
    from . import config
    from .cad_sources import stock
    from .kicad.symbols import SymbolLib
    share = config.kicad_share()
    if not share:
        sys.exit("KiCad stock libraries not found")
    src = SymbolLib(share / "symbols" / "power.kicad_sym")
    power = sorted(config.generic_libs())[0] if config.generic_libs() else f"{config.LIB_PREFIX}Power"
    dst = SymbolLib(config.SYMBOLS_DIR / f"{power}.kicad_sym")
    have = set(dst.names())
    n = 0
    for name in src.names():
        if name in have:
            continue
        dst.add_symbol_text(src.symbol_text(name))
        n += 1
    dst.save()
    print(f"{power}: added {n} power symbols ({len(have) + n} total)")


def cmd_setup(a):
    from . import kicad_setup
    cfg = Path(a.config_dir) if a.config_dir else None
    if a.disconnect:
        r = kicad_setup.disconnect(cfg)
    else:
        if kicad_setup.kicad_running():
            print("WARNING: KiCad is running - restart it after setup so it reloads the library tables.")
        r = kicad_setup.connect(cfg, kpl_only=a.kpl_only)
    print(f"config: {r['config_dir']}\nbackup: {r.get('backup')}\n{config.ENV_VAR}: {r['env_var']}")
    for k, t in r["tables"].items():
        print(f"  {k:5} library entries: {len(t['kpl'])}  stock disabled: {all(e['disabled'] for e in t['stock'])}")
    print("connected" if r["connected"] else "NOT fully connected", "| library only" if r["kpl_only"] else "")


def cmd_import(a):
    from . import importer
    r = importer.scan(Path(a.root) if a.root else None)
    print(f"Scanned {len(r['projects'])} projects -> {r['candidates']} part candidates in the Import Inbox")
    for p in r["projects"]:
        print("  ", p)


def cmd_library(a):
    from . import config
    if not a.path:
        ok = (config.LIB_DIR / "symbols").is_dir()
        print(f"{config.LIB_DIR}{'' if ok else '   (not found - clone your library repo there, or: kilo library <path>)'}")
        return
    p = Path(a.path).expanduser().resolve()
    if not (p / "symbols").is_dir():
        sys.exit(f"{p} doesn't look like a KiLO library (no symbols/ folder)")
    config.set_library(p)
    print(f"Library set to {p} (saved in {config.LOCAL_SETTINGS.name}). Restart KiLO, then run: kilo setup-kicad")


def cmd_lint(a):
    """Library rules. With --changed-since, only what the PR touched (parts, footprints, 3D models) is judged."""
    import os
    from . import health
    from .library import get_library
    from .merge import retired
    lib = get_library()
    parts = lib.parts()
    only = files = None
    if a.changed_since:
        from .git_ops import changed_files, changed_parts
        only = changed_parts(a.changed_since)
        files = changed_files(a.changed_since)
        print(f"Checking {len(only)} part(s) added/changed since {a.changed_since}: {', '.join(sorted(only)) or '-'}\n")
    problems: list[tuple[str, str, str, str]] = []  # (who, severity, message, file)
    gone = retired()
    for p in sorted(parts, key=lambda p: p.ipn):
        if only is not None and p.ipn not in only:
            continue
        issues = [i for i in p.issues if i["severity"] in (("error", "warn") if a.warnings else ("error",))]
        if p.ipn in gone:
            issues.append({"severity": "error", "message": f"IPN was retired (merged into {gone[p.ipn]['merged_into']}) and must not be reused"})
        for i in issues:
            problems.append((p.ipn, i["severity"], i["message"], f"symbols/{p.lib}.kicad_sym"))
    used = {p.footprint_ref for p in parts}
    for ref, fi in sorted(lib.footprints().items()):
        f = f"footprints/{ref.split(':')[0]}.pretty/{ref.split(':')[1]}.kicad_mod"
        if ref in used or (files is not None and f not in files):
            continue  # used footprints are judged through their parts
        msg = "no courtyard" if not fi.has_courtyard else ("courtyard doesn't cover all pads" if fi.courtyard_ok is False else "")
        if msg:
            problems.append((ref, "error", f"{msg} (footprint not used by any part)", f))
    errors = sum(1 for x in problems if x[1] == "error")
    for who, sev, msg, f in problems:
        print(f"{who:12} {sev:5} {msg}")
        if a.github:  # inline annotations on the PR's files
            print(f"::{'error' if sev == 'error' else 'warning'} file={f},title={who}::{msg}")
    s = health.summary(parts)
    print(f"\n{s['parts']} parts, score {s['score']}/100, {s['with_errors']} with errors")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if a.github and summary:
        with open(summary, "a", encoding="utf-8") as fh:
            scope = f"parts and footprints changed since `{a.changed_since}`" if a.changed_since else "the whole library"
            if not a.strict:
                fh.write(f"## Library health: {errors} error(s)\n\nChecked {scope}. Informational: PRs into main are gated "
                         f"only on what they change.\n\n")
            elif errors:
                fh.write(f"## ❌ Library rules failed: {errors} error(s)\n\nChecked {scope}. Fix these (KiLO shows how) and push again.\n\n")
            else:
                fh.write(f"## ✅ Library rules passed\n\nChecked {scope}.\n\n")
            if problems:
                fh.write("| Part / footprint | Severity | Problem |\n|---|---|---|\n")
                for who, sev, msg, _ in problems:
                    fh.write(f"| `{who}` | {sev} | {msg.replace('|', '/')} |\n")
            fh.write(f"\nWhole library: {s['parts']} parts, score {s['score']}/100, {s['with_errors']} with errors.\n")
    sys.exit(1 if errors and a.strict else 0)


def cmd_fix_courtyards(a):
    from . import courtyard
    from .library import get_library
    lib = get_library()
    n = 0
    for ref in sorted(lib.footprints()):
        path = lib.footprint_path(ref)
        out, what, cy = courtyard.fix(path.read_text(encoding="utf-8", newline=""))
        if not what:
            continue
        n += 1
        users = ", ".join(lib.where_footprint_used(ref)) or "unused"
        print(f"{what:8} {ref}  ({cy['start'][0]:g},{cy['start'][1]:g})-({cy['end'][0]:g},{cy['end'][1]:g}) "
              f"+{cy['clearance']:g}mm  [{users}]")
        if a.apply:
            path.write_text(out, encoding="utf-8", newline="")
    print(f"\n{n} footprint(s) {'fixed' if a.apply else 'to fix (dry run, --apply to write)'}")


def cmd_regen_footprints(a):
    from . import regen
    refs = a.refs or [c["ref"] for c in regen.candidates()]
    for ref in refs:
        try:
            r = regen.apply(ref, force=a.force) if a.apply else regen.plan(ref)
        except Exception as e:  # noqa: BLE001
            print(f"error    {ref}: {e}")
            continue
        if r["status"] == "skip":
            print(f"skip     {ref}: {r['reason']}")
            continue
        lay = "same pads" if r["same_layout"] else f"layout changed (max shift {r['max_pad_shift']})" if r["max_pad_shift"] else "layout changed"
        bad = {k: v["pins_without_pad"] for k, v in r["checks"].items() if v["pins_without_pad"]}
        state = "applied" if r.get("applied") else r["status"]
        print(f"{state:8} {ref}  LCSC {r['code']}  pads {r['old']['pads']}->{r['new']['pads']}  {lay}"
              f"  3D {'yes' if r['new']['3d'] else 'no'}{'  pins without pad: ' + str(bad) if bad else ''}")
    if not a.apply:
        print("\n(dry run: --apply writes the 'ok' ones; --force also writes pin mismatches)")


def cmd_tidy_fields(a):
    from . import tidy
    r = tidy.tidy(apply=a.apply)
    for ipn, notes in sorted(r["report"].items()):
        interesting = [n for n in notes if not n.startswith("add empty")]
        if a.verbose or interesting:
            print(f"{ipn:12} " + "; ".join(notes if a.verbose else interesting))
    verb = "Updated" if a.apply else "Would update"
    print(f"\n{verb} {r['changed']} of {r['parts']} parts." + ("" if a.apply else "  Run with --apply to write."))


def cmd_update(a):
    from . import appupdate
    st = appupdate.status(refresh=True)
    print(f"KiLO {st['version']} ({st['commit']} on {st['branch']})")
    if st["problem"]:
        print(st["problem"])
    if not st["behind"]:
        print("Up to date.")
        return
    print(f"{st['behind']} new change(s):" + "".join(f"\n  - {c}" for c in st["changes"]))
    if a.check or not st["can_update"]:
        return
    r = appupdate.apply()
    print(f"Updated {r['from']} -> {r['to']}." + (" Packages changed: they install when KiLO next starts." if r["packages_changed"] else ""))
    print("Restart KiLO to use the new version (tray: right-click the K icon -> Quit KiLO, then start it again).")


def cmd_passives(a):
    from . import kicad_setup, parts
    vals = (parts.series_values(a.series, parts.parse_value(a.range[0]), parts.parse_value(a.range[1]))
            if a.series else [parts.parse_value(v) for v in a.values])
    r = parts.generate_passives(a.kind.upper(), a.package, vals, not a.any)
    for c in r["created"]:
        print(f"  created {c['ipn']}  {c['mpn']}")
    for s in r["skipped"]:
        print(f"  skipped {s['value']:g}: {s['lcsc']} is already in the library")
    for f in r["failed"]:
        print(f"  failed  {f['value']:g}: {f['error']}")
    try:
        kicad_setup.sync()
    except Exception:  # noqa: BLE001
        pass
    if r["failed"] and not r["created"]:
        sys.exit(1)


def cmd_new_library(a):
    from . import config, newlib
    try:
        r = newlib.create(a.path, a.name, a.title, git=not a.no_git, ci=not a.no_ci, starter=a.starter)
    except ValueError as e:
        sys.exit(str(e))
    print(f"New library {r['name']} at {r['path']}")
    print(f"  KiCad libraries: {r['name']}_Resistors, {r['name']}_Capacitors, ...  path variable: ${{{r['env_var']}}}")
    print(f"  power symbols: {'added' if r['power'] else 'skipped (KiCad not found)'}")
    if r["starter"]:
        print(f"  starter parts: {r['starter']['created']} created" + "".join(f"\n    {f}" for f in r["starter"]["failed"]))
    print(f"  git: {r['git'] or 'not set up'}")
    if a.use:
        config.set_library(r["path"])
        print("KiLO will use it from now on (restart KiLO if it's running).")
    else:
        print(f"Use it:  kilo library {r['path']}")


def cmd_recategorize(a):
    from . import recategorize
    print(f"{a.ipn} -> {recategorize.apply(a.ipn, a.prefix.upper())}  (old IPN retired in merges.yaml)")


def cmd_crosscheck(a):
    from concurrent.futures import ThreadPoolExecutor
    from . import crosscheck
    from .library import get_library
    lib = get_library()
    ps = [p for p in lib.parts() if (not a.ipn or p.ipn in a.ipn)
          and sum(bool((p.fields.get(f) or "").strip()) for f in crosscheck.SUPPLIER_FIELD.values()) >= 2]
    run = crosscheck.refresh if a.refresh else crosscheck.check
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda p: (p, run(p.category, p.fields)), ps))
    n = 0
    for p, r in res:
        for _, sev, msg, _ in r["issues"]:
            n += 1
            print(f"{p.ipn:11} {sev:5} {msg}")
    print(f"\n{n} findings in {len(ps)} parts listed at 2+ suppliers" + ("" if a.refresh else " (cached listings; --refresh to fetch)"))
    if a.refresh:
        lib.refresh(force=True)


def cmd_specs(a):
    from . import specs
    cats = None if a.all else tuple(c.upper() for c in (a.category or specs.DISCRETES))
    rows = specs.plan(cats, a.ipn or None, overwrite=a.overwrite)
    for r in rows:
        if a.verbose or r["status"] in ("fill", "update", "no data", "no LCSC #"):
            print(f"{r['ipn']:11} {r['status']:9} {r['value'] or r['current']}")
    n = {k: sum(1 for r in rows if r["status"] == k) for k in ("fill", "update", "same", "kept", "no data", "no LCSC #")}
    print("\n" + ", ".join(f"{v} {k}" for k, v in n.items() if v) + f" ({len(rows)} parts)")
    if a.apply:
        print(f"Wrote Specs on {specs.populate(rows)} parts.")
    else:
        print("Dry run. --apply to write" + ("" if a.overwrite else ", --overwrite to also replace existing Specs") + ".")


def cmd_pick_passives(a):
    from . import autopick
    res = autopick.run_all(a.ipn or None, a.apply, a.merge_duplicates)
    for r in res:
        c = r.get("choice") or {}
        done = " (applied)" if r.get("applied") else (f" (merged into {r['merged_into']})" if r.get("merged_into") else "")
        print(f"{r['ipn']:11} {str(r.get('value') or ''):9} {r['status']:9} {c.get('lcsc', ''):9} {c.get('mpn', ''):22} {r.get('reason', '')}{done}")
    if not a.apply:
        print("\nDry run. --apply to write, --merge-duplicates to also fold duplicates into the existing part.")


def cmd_pick_distributors(a):
    from . import distipick
    provs = tuple(a.only or ("digikey", "mouser"))
    res = distipick.run_all(a.ipn or None, a.apply, provs, a.force)
    for r in res:
        if r.get("status") == "skip":
            continue
        cells = []
        for prov in provs:
            d = r["providers"].get(prov, {})
            c = d.get("choice")
            cells.append(f"{prov}: {c['pn']} ({c['mpn']}, {c['stock']:,})" if c else f"{prov}: {d.get('error') or d.get('reason', '-')}")
        print(f"{r['ipn']:11} {str(r.get('value') or ''):9} " + " | ".join(cells) + ("  (applied)" if r.get("applied") else ""))
    if not a.apply:
        print("\nDry run. --apply to write. --force to re-pick parts that already have a number.")


def cmd_bom(a):
    from . import bom
    p = bom.project_by_name(a.project)
    b = bom.bom(p, a.qty, a.live)
    for l in b["lines"]:
        best = l.get("best") or {}
        print(f"{l['qty']:4} {(l['ipn'] or '-'):12} {l['mpn'][:28]:28} {l['lcsc']:10} {','.join(l['refs'])[:40]:40} "
              f"{best.get('provider', '')} {best.get('unit', '')}")
    print(f"\n{b['unique']} lines, {b['placements']} placements, JLC basic {b['jlc_basic']} / extended {b['jlc_extended']}"
          + (f", total ${b['total']} for {a.qty} boards" if a.live else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kilo", description="KiLO - Library Organizer for KiCad")
    from .appupdate import version
    ap.add_argument("--version", action="version", version=f"KiLO {version()}")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("update", help="update KiLO to the latest version (git pull of the app)")
    s.add_argument("--check", action="store_true", help="only say whether there's an update")
    s.set_defaults(fn=cmd_update)
    s = sp.add_parser("library", help="show or set where the part library repo is (per machine)")
    s.add_argument("path", nargs="?", help="folder of your clone of the library repo")
    s.set_defaults(fn=cmd_library)
    s = sp.add_parser("serve", help="run the web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--reload", action="store_true")
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--no-build", action="store_true", help="don't rebuild the web UI when sources changed")
    s.add_argument("--build", action="store_true", help="force a web UI rebuild")
    s.set_defaults(fn=cmd_serve)
    s = sp.add_parser("pick-passives", help="pick LCSC parts for generic R/C (JLC Basic, else most stock)")
    s.add_argument("ipn", nargs="*", help="parts to do (default: every R/C without an MPN)")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--merge-duplicates", action="store_true")
    s.set_defaults(fn=cmd_pick_passives)
    s = sp.add_parser("pick-distributors", help="DigiKey / Mouser PNs for generic R/C (in-spec part with the most stock)")
    s.add_argument("ipn", nargs="*", help="parts to do (default: every R/C missing a DigiKey or Mouser PN)")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--force", action="store_true", help="re-pick even if a number is already set")
    s.add_argument("--only", action="append", choices=["digikey", "mouser"])
    s.set_defaults(fn=cmd_pick_distributors)
    s = sp.add_parser("fix-courtyards", help="add missing courtyards, redraw ones smaller than the pads")
    s.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    s.set_defaults(fn=cmd_fix_courtyards)
    s = sp.add_parser("regen-footprints", help="rebuild EasyEDA-converted footprints with KiLO's LCSC converter")
    s.add_argument("refs", nargs="*", help="footprint refs (lib:name); default: every EasyEDA-made footprint")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--force", action="store_true", help="also write ones whose pads no longer match the symbol")
    s.set_defaults(fn=cmd_regen_footprints)
    s = sp.add_parser("new-library", help="start a new, empty parts library (folder, kpl.yaml, git, CI check)")
    s.add_argument("path", help="the new folder (must be missing or empty)")
    s.add_argument("name", help="short uppercase name; it prefixes the KiCad libraries (ACME -> ACME_Resistors)")
    s.add_argument("--title", default="", help='a human name, e.g. "ACME parts library"')
    s.add_argument("--starter", action="store_true", help="add common JLC Basic resistors and capacitors")
    s.add_argument("--no-git", action="store_true")
    s.add_argument("--no-ci", action="store_true", help="skip the GitHub Actions library-rules check")
    s.add_argument("--use", action="store_true", help="switch KiLO to it")
    s.set_defaults(fn=cmd_new_library)
    s = sp.add_parser("passives", help="make resistor/capacitor parts: kilo passives RES 0402 10k 4.7k (or --series E24 --range 10 1M)")
    s.add_argument("kind", choices=["RES", "CAP", "res", "cap"])
    s.add_argument("package", help="chip size, e.g. 0402")
    s.add_argument("values", nargs="*", help="values like 10k, 4.7k, 100n, 1u")
    s.add_argument("--series", help="E6/E12/E24/E96 with --range FROM TO")
    s.add_argument("--range", nargs=2, default=["10", "1M"], metavar=("FROM", "TO"))
    s.add_argument("--any", action="store_true", help="don't prefer JLC Basic parts")
    s.set_defaults(fn=cmd_passives)
    s = sp.add_parser("recategorize", help="move a part to another category (new IPN; the old one resolves to it)")
    s.add_argument("ipn")
    s.add_argument("prefix", help="the category's IPN prefix, e.g. MCU")
    s.set_defaults(fn=cmd_recategorize)
    s = sp.add_parser("crosscheck", help="flag parts whose LCSC / DigiKey / Mouser listings don't match (tolerance, voltage...)")
    s.add_argument("ipn", nargs="*", help="only these parts")
    s.add_argument("--refresh", action="store_true", help="fetch fresh listings from the suppliers (needs their API keys)")
    s.set_defaults(fn=cmd_crosscheck)
    s = sp.add_parser("specs", help="fill the Specs field (key ratings on one line) from LCSC's parameters")
    s.add_argument("ipn", nargs="*", help="only these parts")
    s.add_argument("--category", action="append", help="e.g. RES (repeatable; default: the discretes)")
    s.add_argument("--all", action="store_true", help="every category, ICs included")
    s.add_argument("--overwrite", action="store_true", help="replace Specs that are already filled in")
    s.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_specs)
    s = sp.add_parser("tidy-fields", help="standardize part fields (supplier slots, aliases, order)")
    s.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_tidy_fields)
    s = sp.add_parser("tray", help="run KiLO in the system tray, no console window (Windows)")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--quiet", action="store_true", help="don't open the browser or show a notification")
    s.set_defaults(fn=cmd_tray)
    s = sp.add_parser("stop", help="stop a running KiLO (tray or console)")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_stop)
    s = sp.add_parser("shortcut", help="create Desktop + Start-menu shortcuts (Windows)")
    s.add_argument("--autostart", action="store_true", help="also start KiLO in the tray when you sign in")
    s.set_defaults(fn=cmd_shortcut)
    s = sp.add_parser("seed", help="add generic power symbols (KPL_Power or your library's own)")
    s.set_defaults(fn=cmd_seed)
    s = sp.add_parser("setup-kicad", help="connect KiLO to KiCad (env var + library tables)")
    s.add_argument("--library-only", "--kpl-only", dest="kpl_only", action="store_true",
                   help="also switch off KiCad's own libraries, so designs use only library parts")
    s.add_argument("--disconnect", action="store_true")
    s.add_argument("--config-dir", help="KiCad config dir (default: detected)")
    s.set_defaults(fn=cmd_setup)
    s = sp.add_parser("import", help="harvest parts from KiCad projects into the Import Inbox")
    s.add_argument("root", nargs="?")
    s.set_defaults(fn=cmd_import)
    s = sp.add_parser("lint", help="check library health")
    s.add_argument("--strict", action="store_true", help="exit 1 on errors")
    s.add_argument("--warnings", action="store_true", help="also list warnings")
    s.add_argument("--changed-since", metavar="REF", help="only check parts added/changed since this git ref (for PRs)")
    s.add_argument("--github", action="store_true", help="emit GitHub annotations and a job summary")
    s.set_defaults(fn=cmd_lint)
    s = sp.add_parser("bom", help="print a project BOM")
    s.add_argument("project")
    s.add_argument("--qty", type=int, default=1)
    s.add_argument("--live", action="store_true", help="fetch live price/stock")
    s.set_defaults(fn=cmd_bom)
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
        argv = ["serve", *argv]  # plain `kilo` launches the app
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
