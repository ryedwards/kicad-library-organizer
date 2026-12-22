"""KiLO web API + static frontend."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import Body, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import blocks, bom, config, git_ops, health, importer, kicad_lib, kicad_setup, parts, suppliers
from .cad_sources import stock
from .kicad import render
from .kicad.footprints import footprint_info
from .kicad.sexpr import Doc
from .lcsc_cad import api as lcsc_api
from .lcsc_cad.convert import convert as lcsc_convert
from . import merge
from .library import get_library
from .projects import find_projects

app = FastAPI(title="KiLO", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

SVG = "image/svg+xml"


def _err(e: Exception, code: int = 400):
    raise HTTPException(code, str(e))


# --------------------------------------------------------------------- library
_shutdown_hook = None
_mode = "console"


def set_shutdown_hook(fn, mode: str = "tray") -> None:
    """Called by the launcher (tray / console) so the UI and `kpl stop` can quit the app."""
    global _shutdown_hook, _mode
    _shutdown_hook, _mode = fn, mode


_show_hook = None  # bring KiLO's own window to the front (app-window mode)
_folder_picker = None  # native folder dialog owned by KiLO's window


def set_window_hooks(show, pick_folder) -> None:
    global _show_hook, _folder_picker
    _show_hook, _folder_picker = show, pick_folder


@app.get("/api/ping")
def ping():
    return {"app": "kilo", "lib_dir": str(config.LIB_DIR)}


@app.get("/api/app")
def app_info():
    from . import tray
    import os
    return {"mode": _mode, "window": _show_hook is not None, "can_quit": _shutdown_hook is not None, "windows": os.name == "nt",
            "autostart": tray.autostart_enabled() if os.name == "nt" else False, "log": str(tray.LOG)}


@app.get("/api/app/update")
def app_update_status(refresh: bool = False):
    from . import appupdate
    return {**appupdate.status(refresh), "can_relaunch": _relaunch_hook is not None}


@app.post("/api/app/update")
def app_update(x_kilo: str | None = Header(default=None)):
    """Pull the latest KiLO, then restart into it (tray/window mode) or ask for a restart (console)."""
    _need_kilo_header(x_kilo)
    from . import appupdate
    try:
        r = appupdate.apply()
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:  # noqa: BLE001
        _err(e, 500)
    relaunching = _relaunch_hook is not None
    if relaunching:
        import threading
        threading.Timer(0.5, _relaunch_hook).start()
    return {**r, "relaunching": relaunching}


@app.post("/api/app/quit")
def app_quit(x_kilo: str | None = Header(default=None)):
    # custom header -> browsers must preflight, so other web pages can't trigger this
    if x_kilo != "1":
        raise HTTPException(403, "missing X-KiLO header")
    if not _shutdown_hook:
        raise HTTPException(409, "not started by a KiLO launcher")
    import threading
    threading.Timer(0.3, _shutdown_hook).start()
    return {"ok": True}


@app.post("/api/app/show")
def app_show(x_kilo: str | None = Header(default=None)):
    """Bring KiLO's window to the front. Used when KiLO is started while it's already running."""
    if x_kilo != "1":
        raise HTTPException(403, "missing X-KiLO header")
    if not (_show_hook and _show_hook()):
        raise HTTPException(409, "KiLO isn't running in its own window")
    return {"ok": True}


@app.put("/api/app/autostart")
def app_autostart(body: dict = Body(...), x_kilo: str | None = Header(default=None)):
    from . import tray
    if x_kilo != "1":
        raise HTTPException(403, "missing X-KiLO header")
    try:
        tray.set_autostart(bool(body.get("on")))
    except Exception as e:  # noqa: BLE001
        _err(e, 500)
    return app_info()


# --------------------------------------------------------------------- which library
_relaunch_hook = None
# Was there a library when this process started? If not (first run), choosing one - even at the default
# location - needs a relaunch, because settings such as kpl.yaml are read once and cached.
_LIBRARY_AT_START = (config.LIB_DIR / "symbols").is_dir()


def set_relaunch_hook(fn) -> None:
    """Called by the launcher: stop this server and start a fresh process on the same port.
    A fresh process is needed because the library path is read once at import (config.LIB_DIR)."""
    global _relaunch_hook
    _relaunch_hook = fn


def _need_kilo_header(x_kilo: str | None) -> None:
    # custom header -> browsers must preflight, so other web pages can't trigger this
    if x_kilo != "1":
        raise HTTPException(403, "missing X-KiLO header")


@app.get("/api/library")
def library_current():
    env = config.library_env_override()
    return {"current": config.library_info(config.LIB_DIR),
            "recent": [config.library_info(p) for p in config.recent_libraries()[1:]],
            "locked_by": env, "can_relaunch": _relaunch_hook is not None}


@app.post("/api/library/check")
def library_check(body: dict = Body(...)):
    return config.library_info(str(body.get("path", "")).strip().strip('"'))


@app.post("/api/library/browse")
def library_browse(x_kilo: str | None = Header(default=None)):
    """Native folder picker on this machine (the browser can't hand over a folder path)."""
    _need_kilo_header(x_kilo)
    if _folder_picker:  # KiLO's own window: a proper dialog on top of it
        return {"path": _folder_picker(str(config.LIB_DIR.parent))}
    import threading
    out: dict = {}

    def pick():
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            out["path"] = filedialog.askdirectory(parent=root, title="Choose a library folder",
                                                  initialdir=str(config.LIB_DIR.parent), mustexist=True) or ""
            root.destroy()
        except Exception as e:  # noqa: BLE001 - no Tk on this Python, or no display
            out["error"] = str(e)

    t = threading.Thread(target=pick, daemon=True)  # Tk wants its own thread, not the event loop's
    t.start()
    t.join(600)
    if "error" in out:
        raise HTTPException(501, f"Folder picker unavailable ({out['error']}). Paste the path instead.")
    return {"path": out.get("path", "")}


@app.post("/api/library/switch")
def library_switch(body: dict = Body(...), x_kilo: str | None = Header(default=None)):
    _need_kilo_header(x_kilo)
    env = config.library_env_override()
    if env:
        raise HTTPException(409, f"The {env} environment variable pins the library. Remove it to switch here.")
    info = config.library_info(str(body.get("path", "")).strip().strip('"'))
    if not info["valid"]:
        _err(ValueError(info["problem"] or "Not a KiLO library."))
    if info["current"] and _LIBRARY_AT_START:
        return {"switched": False, "relaunching": False, "library": info, "kicad": None}
    new = Path(info["path"])
    # KiCad follows only if it was pointed at KiLO already; library-only mode stays as it was
    kicad = None
    if body.get("kicad", True):
        try:
            st = kicad_setup.status()
            if st["env_var"]:
                kicad = {**kicad_setup.connect(kpl_only=None, lib_root=new), "running": st["kicad_running"]}
        except Exception as e:  # noqa: BLE001 - the switch itself still counts
            kicad = {"error": str(e)}
    config.set_library(new)
    relaunching = _relaunch_hook is not None
    if relaunching:
        import threading
        threading.Timer(0.5, _relaunch_hook).start()
    return {"switched": True, "relaunching": relaunching, "library": info, "kicad": kicad}


@app.post("/api/library/clone")
def library_clone(body: dict = Body(default={}), x_kilo: str | None = Header(default=None)):
    """git clone a library next to the app (where KiLO looks first), ready to switch to."""
    _need_kilo_header(x_kilo)
    import os
    import shutil
    import subprocess
    url = str(body.get("url") or config.DEFAULT_LIBRARY_URL).strip()
    if not url or url.startswith("-"):
        raise HTTPException(400, "Enter the library's git URL.")
    if not shutil.which("git"):
        raise HTTPException(409, "Git isn't installed. Install Git for Windows (https://git-scm.com), then try again.")
    name = str(body.get("folder") or "").strip() or url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    if not re.fullmatch(r"[\w.-]+", name) or name in (".", ".."):
        raise HTTPException(400, f"Not a usable folder name: {name!r}")
    dest = config.REPO_ROOT.parent / name
    if dest.exists() and any(dest.iterdir()):
        info = config.library_info(dest)
        if info["valid"]:
            return {**info, "cloned": False}  # already here: just use it
        raise HTTPException(409, f"{dest} already exists and isn't a KiLO library. Choose another folder name.")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # no hidden password prompt; Git Credential Manager still pops up
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    try:
        r = subprocess.run(["git", "clone", "--", url, str(dest)], capture_output=True, text=True, env=env, timeout=1800, **kw)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "git clone took longer than 30 minutes and was stopped.")
    if r.returncode:
        msg = (r.stderr or r.stdout).strip().splitlines()
        raise HTTPException(400, "git clone failed: " + (msg[-1] if msg else f"exit code {r.returncode}"))
    # 3D models are in Git LFS; fetch them if clone didn't (git-lfs not set up globally)
    subprocess.run(["git", "lfs", "pull"], cwd=dest, capture_output=True, env=env, timeout=1800, **kw)
    info = config.library_info(dest)
    if not info["valid"]:
        raise HTTPException(400, f"Cloned into {dest}, but it isn't a KiLO library ({info['problem']}).")
    return {**info, "cloned": True}


def _kicad_lib_names() -> list[str]:
    """Library-name prefixes already in KiCad's tables (KPL from KPL_Resistors), so a new library avoids them."""
    try:
        st = kicad_setup.status()
        names = {n for t in st.get("tables", {}).values() for n in t.get("other", [])}  # KiLO's own get replaced
    except Exception:  # noqa: BLE001
        names = set()
    return sorted({n.split("_", 1)[0] for n in names if "_" in n})


@app.post("/api/library/new")
def library_new(body: dict = Body(...), x_kilo: str | None = Header(default=None)):
    """Start a new, empty library (next to the app unless a full path is given), ready to switch to."""
    _need_kilo_header(x_kilo)
    from . import newlib
    folder = str(body.get("folder") or "").strip().strip('"')
    try:
        name = newlib.check_name(str(body.get("name", "")))
        dest = Path(folder) if folder and Path(folder).is_absolute() else config.REPO_ROOT.parent / (folder or f"{name.lower()}-library")
        if not Path(folder).is_absolute() and folder and not re.fullmatch(r"[\w.-]+", folder):
            raise ValueError(f"Not a usable folder name: {folder!r}")
        r = newlib.create(dest, name, str(body.get("title", "")), git=True, ci=bool(body.get("ci", True)),
                          starter=bool(body.get("starter", False)))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**config.library_info(r["path"]), "created": r}


@app.get("/api/setup")
def setup_status():
    """First-run checklist: library, git, KiCad, shortcuts."""
    import os
    import shutil
    import subprocess
    git = shutil.which("git")
    lfs = False
    if git:
        try:
            lfs = subprocess.run(["git", "lfs", "version"], capture_output=True, timeout=10,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
        except Exception:  # noqa: BLE001
            pass
    kicad = {"cli": bool(config.kicad_cli()), "version": config.kicad_version(), "config": False, "connected": False}
    try:
        st = kicad_setup.status()
        kicad.update(config=st["exists"], connected=st["connected"], running=st["kicad_running"])
    except Exception:  # noqa: BLE001
        pass
    shortcuts = None
    if os.name == "nt":
        from . import tray
        shortcuts = tray.shortcuts_exist()
    return {"library": config.library_info(config.LIB_DIR), "default_library_url": config.DEFAULT_LIBRARY_URL,
            "kicad_names_taken": _kicad_lib_names(),
            "clone_parent": str(config.REPO_ROOT.parent), "git": bool(git), "git_lfs": lfs, "kicad": kicad,
            "shortcuts": shortcuts, "locked_by": config.library_env_override()}


@app.post("/api/app/shortcuts")
def app_shortcuts(x_kilo: str | None = Header(default=None)):
    _need_kilo_header(x_kilo)
    import os
    if os.name != "nt":
        raise HTTPException(400, "Shortcuts are Windows-only.")
    from . import tray
    try:
        return {"created": tray.make_shortcuts()}
    except Exception as e:  # noqa: BLE001
        _err(e, 500)


@app.post("/api/library/forget")
def library_forget(body: dict = Body(...)):
    config.forget_library(body["path"])
    return library_current()


@app.get("/api/summary")
def summary():
    lib = get_library()
    ps = lib.parts()
    cats = {c["prefix"]: {**c, "count": 0} for c in config.categories()}
    for p in ps:
        if p.category in cats:
            cats[p.category]["count"] += 1
    return {"library": config.load_config()["library"], "lib_dir": str(config.LIB_DIR),
            "health": health.summary(ps), "categories": list(cats.values()),
            "symbol_libs": lib.symbol_libs(), "footprint_libs": lib.footprint_libs(),
            "footprints": len(lib.footprints()), "models": len(list(lib.models_dir.glob("*"))),
            "generic_symbols": len(lib.generic_symbols()), "suppliers": suppliers.status(),
            "kicad_cli": bool(config.kicad_cli()), "kicad_version": config.kicad_version()}


@app.get("/api/parts")
def list_parts():
    out = []
    for p in get_library().parts():
        d = p.to_dict()
        d["missing"] = health.missing_areas(p)
        d["has_3d"] = bool(p.models) and all(m["exists"] for m in p.models)
        out.append(d)
    out.sort(key=lambda d: d["ipn"])
    return out


@app.get("/api/parts/{ipn}")
def part_detail(ipn: str):
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    d = p.to_dict(full=True)
    d["missing"] = health.missing_areas(p)
    d["footprint_used_by"] = lib.where_footprint_used(p.footprint_ref) if p.footprint_ref else []
    d["where_used"] = where_used(ipn)
    return d


@app.put("/api/parts/{ipn}/fields")
def update_fields(ipn: str, fields: dict = Body(...)):
    try:
        get_library().update_fields(ipn, fields)
    except KeyError:
        raise HTTPException(404, ipn)
    return part_detail(ipn)


@app.post("/api/parts/{ipn}/category")
def part_change_category(ipn: str, body: dict = Body(...)):
    """Move a part to another category: new IPN there, old one retired (resolves to the new one)."""
    from . import recategorize
    try:
        new = recategorize.apply(ipn, str(body.get("prefix", "")).upper())
    except KeyError:
        raise HTTPException(404, ipn)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ipn": new, "old": ipn}


@app.post("/api/parts/{ipn}/crosscheck")
def part_crosscheck(ipn: str):
    """Fetch this part's LCSC / DigiKey / Mouser listings fresh and compare them (Re-check suppliers)."""
    from . import crosscheck
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    r = crosscheck.refresh(p.category, p.fields)
    lib.refresh(force=True)  # health reads the now-fresh cache
    return {**part_detail(ipn), "crosscheck": r["listings"]}


@app.put("/api/parts/{ipn}/ignore/{code}")
def ignore_check(ipn: str, code: str, body: dict = Body(default={})):
    """Waive (ignore: true) or restore (false) one health check for this part, e.g. no_3d on a mounting hole."""
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    if code not in health.FIX or code == "duplicate":
        raise HTTPException(400, f"'{code}' isn't a check that can be ignored")
    codes = [c for c in health.ignored_codes(p.fields) if c != code]
    if body.get("ignore", True):
        codes.append(code)
    lib.update_fields(ipn, {health.IGNORE_FIELD: ", ".join(codes) if codes else None})
    return part_detail(ipn)


@app.delete("/api/parts/{ipn}")
def delete_part(ipn: str):
    try:
        get_library().delete_part(ipn)
    except KeyError:
        raise HTTPException(404, ipn)
    return {"ok": True}


@app.post("/api/parts")
def create_part(spec: dict = Body(...)):
    try:
        ipn = parts.create(spec)
    except (parts.PartError, ValueError, KeyError, lcsc_api.LcscError) as e:
        _err(e)
    kicad_setup.sync()
    return {"ipn": ipn}


@app.put("/api/parts/{ipn}/footprint")
def set_footprint(ipn: str, src: dict = Body(...)):
    """Assign/replace a part's footprint from a source (kpl/stock/lcsc)."""
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    try:
        ref = parts._footprint_from_source(src, lib, lib.lib_for_category(p.category or "MSC"))
    except Exception as e:  # noqa: BLE001
        _err(e)
    lib.update_fields(ipn, {"Footprint": ref})
    kicad_setup.sync()
    return part_detail(ipn)


@app.get("/api/parts/{ipn}/autopick")
def autopick_plan(ipn: str, lcsc: str | None = None, force: bool = False):
    """Best orderable LCSC part for a generic R/C: JLC Basic, else Preferred, else most stock."""
    from . import autopick
    try:
        return autopick.plan(ipn, lcsc, force)
    except KeyError:
        raise HTTPException(404, ipn)


@app.post("/api/parts/{ipn}/autopick")
def autopick_apply(ipn: str, body: dict = Body(default={})):
    from . import autopick
    r = autopick.apply(ipn, body.get("lcsc"), bool(body.get("force")))
    if not r.get("applied"):
        raise HTTPException(409, r.get("reason") or r["status"])
    kicad_setup.sync()
    return r


@app.get("/api/parts/{ipn}/distipick")
def distipick_plan(ipn: str, force: bool = False, digikey: str | None = None, mouser: str | None = None):
    """DigiKey / Mouser numbers for a generic R/C: the in-spec part with the most stock."""
    from . import distipick
    pick = {k: v for k, v in (("digikey", digikey), ("mouser", mouser)) if v}
    try:
        return distipick.plan(ipn, ("digikey", "mouser"), pick or None, force)
    except KeyError:
        raise HTTPException(404, ipn)


@app.post("/api/parts/{ipn}/distipick")
def distipick_apply(ipn: str, body: dict = Body(default={})):
    from . import distipick
    r = distipick.apply(ipn, tuple(body.get("providers") or ("digikey", "mouser")), body.get("pick"), bool(body.get("force")))
    if not r.get("applied"):
        raise HTTPException(409, "nothing to apply")
    return r


@app.get("/api/duplicates")
def duplicates_list():
    lib = get_library()
    return {"groups": merge.duplicates(lib.parts()), "retired": merge.retired()}


@app.post("/api/duplicates/distinct")
def duplicates_distinct(body: dict = Body(...)):
    merge.mark_distinct(body["ipns"])
    get_library().refresh(force=True)
    return {"ok": True}


@app.get("/api/merge")
def merge_plan(ipns: str, keep: str | None = None):
    try:
        return merge.plan([i for i in ipns.split(",") if i], keep)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.post("/api/merge")
def merge_apply(body: dict = Body(...)):
    try:
        return merge.apply(body["ipns"], body["keep"], body.get("choices"), body.get("values"), body.get("symbol"),
                           body.get("footprint"), bool(body.get("add_alts", True)), bool(body.get("remove_orphans", True)))
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.post("/api/parts/{ipn}/courtyard")
def part_courtyard(ipn: str):
    lib = get_library()
    p = lib.part(ipn)
    if not p or not p.footprint_ref:
        raise HTTPException(404, ipn)
    try:
        what = lib.fix_courtyard(p.footprint_ref)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return {"footprint": p.footprint_ref, "result": what, "also_used_by": [i for i in lib.where_footprint_used(p.footprint_ref) if i != ipn]}


@app.get("/api/parts/{ipn}/pinmap")
def pinmap_get(ipn: str):
    from . import pinmap
    p = get_library().part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    return pinmap.pinmap(p)


@app.post("/api/parts/{ipn}/pinmap")
def pinmap_apply(ipn: str, body: dict = Body(...)):
    from . import pinmap
    try:
        n = pinmap.renumber(ipn, body.get("renames") or {})
    except KeyError:
        raise HTTPException(404, ipn)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"changed": n}


@app.post("/api/parts/distipick")
def distipick_bulk(body: dict = Body(default={})):
    from . import distipick
    return {"results": distipick.run_all(body.get("ipns") or None, bool(body.get("apply")),
                                         tuple(body.get("providers") or ("digikey", "mouser")), bool(body.get("force")))}


@app.post("/api/parts/{ipn}/merge-into")
def merge_into(ipn: str, body: dict = Body(...)):
    """Delete this part in favor of an identical one; import links move over."""
    from . import autopick
    try:
        autopick.merge(ipn, body["keep"])
    except KeyError as e:
        raise HTTPException(404, str(e))
    return {"ok": True, "keep": body["keep"]}


@app.post("/api/parts/autopick")
def autopick_bulk(body: dict = Body(default={})):
    from . import autopick
    res = autopick.run_all(body.get("ipns") or None, bool(body.get("apply")), bool(body.get("merge_duplicates")))
    if body.get("apply"):
        kicad_setup.sync()
    return {"results": res}


@app.put("/api/parts/{ipn}/symbol")
def set_symbol(ipn: str, src: dict = Body(...)):
    lib = get_library()
    p = lib.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    try:
        cat = config.category_by_prefix(p.category or "MSC")
        text, name = parts._symbol_from_source(src, cat["ref"])
        lib.replace_symbol(ipn, text, name)
    except Exception as e:  # noqa: BLE001
        _err(e)
    return part_detail(ipn)


@app.post("/api/parts/{ipn}/model")
def fetch_model(ipn: str, src: dict = Body(...)):
    """Fix-it: attach 3D model from LCSC (re-converting footprint 3D placement) or a stock model."""
    lib = get_library()
    p = lib.part(ipn)
    if not p or not p.footprint_ref:
        raise HTTPException(404, ipn)
    from .kicad.footprints import Footprint, Model
    path = lib.footprint_path(p.footprint_ref)
    if not path:
        raise HTTPException(400, "footprint not in the library")
    fp = Footprint(path)
    if src.get("source") == "lcsc":
        code = src.get("lcsc") or p.fields.get("LCSC")
        conv = lcsc_convert(code, fetch_3d=True)
        if not conv.model:
            raise HTTPException(400, "LCSC has no 3D model for this part")
        cmp = stock.compare_layouts(path.read_text(encoding="utf-8", newline=""), conv.footprint["text"])
        if cmp.get("rotation") is None:  # nothing to line the model up with
            raise HTTPException(400, f"LCSC {code}'s footprint can't be lined up with {p.footprint_ref}: {cmp.get('reason')}. "
                                     "Upload the manufacturer's STEP model instead.")
        if not cmp.get("same_package") and not src.get("force"):
            # 409 = the UI offers "Attach anyway": the alignment exists, the 3D view shows whether it fits
            why = cmp.get("reason") or f"pads up to {cmp['max_pos_err']} mm apart"
            raise HTTPException(409, f"LCSC {code}'s footprint doesn't line up with {p.footprint_ref} ({why}), "
                                     "so its 3D model may sit in the wrong place. Attach it anyway and check the 3D view, "
                                     "or upload the manufacturer's STEP model.")
        lib.add_model(conv.model["filename"], lcsc_api.step_model(conv.model["uuid"]))
        pl = conv.model["placement"] or {}
        # same body, possibly a different land pattern: re-center the model on our pads
        off, rot = stock.transfer_placement(cmp, tuple(pl.get("offset", (0, 0, 0))), tuple(pl.get("rotate", (0, 0, 0))))
        fp.set_models([Model(conv.model["path"], off, rot)])
    elif src.get("source") == "adjust":
        cur = fp.info().models
        if not cur:
            raise HTTPException(400, "no model to adjust")
        m = cur[0]
        m.offset = tuple(float(v) for v in src.get("offset", m.offset))
        m.rotate = tuple(float(v) for v in src.get("rotate", m.rotate))
        fp.set_models([m] + cur[1:])
    elif src.get("source") == "remove":
        fp.set_models([])
    else:
        raise HTTPException(400, "unknown source")
    fp.save()
    get_library().refresh(force=True)
    return part_detail(ipn)


MODEL_EXTS = (".step", ".stp", ".wrl")


@app.post("/api/parts/{ipn}/model/upload")
async def upload_model(ipn: str, request: Request, filename: str):
    """Attach a 3D model file (e.g. the manufacturer's STEP). Body: the file's bytes.
    The model starts centered on the pads, sitting on the board; fine-tune with "adjust placement"."""
    data = await request.body()
    return await run_in_threadpool(_attach_uploaded_model, ipn, filename, data)


def _initial_model_offset(fp_text: str, bbox) -> tuple[float, float, float]:
    """Where an uploaded model starts: its box centered on the footprint's body outline (F.Fab, else the
    courtyard, else the pads); height as the file has it (vendor models usually sit on the board already),
    unless the model is entirely under the board or floating well above it. "Adjust placement" fine-tunes."""
    from . import courtyard
    if not bbox:
        return (0.0, 0.0, 0.0)
    root = Doc(fp_text).top
    ref_box = courtyard.fab_bbox(root) or courtyard.courtyard_bbox(root) or courtyard.pads_bbox(root)
    if not ref_box:
        return (0.0, 0.0, 0.0)
    fx, fy = (ref_box[0] + ref_box[2]) / 2, (ref_box[1] + ref_box[3]) / 2
    cx, cy = (bbox[0] + bbox[3]) / 2, (bbox[1] + bbox[4]) / 2
    zmin, zmax = bbox[2], bbox[5]
    dz = -zmin if (zmax <= 0.05 or zmin >= 2.0) else 0.0
    # model y is up, footprint y is down
    return tuple(round(v, 4) + 0.0 for v in (fx - cx, -fy - cy, dz))


def _attach_uploaded_model(ipn: str, filename: str, data: bytes):
    from .kicad.footprints import Footprint, Model
    from .lcsc_cad.model3d import step_bbox
    lib = get_library()
    p = lib.part(ipn)
    if not p or not p.footprint_ref:
        raise HTTPException(404, ipn)
    path = lib.footprint_path(p.footprint_ref)
    if not path:
        raise HTTPException(400, "footprint not in KiLO")
    ext = Path(filename).suffix.lower()
    if ext not in MODEL_EXTS:
        raise HTTPException(400, f"Choose a STEP (.step, .stp) or VRML (.wrl) file, not {filename!r}.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(413, "The file is over 100 MB.")
    is_step = ext in (".step", ".stp")
    if is_step and not data.lstrip()[:20].startswith(b"ISO-10303-21"):
        raise HTTPException(400, f"{filename} isn't a STEP file.")
    # one model per footprint, named after it; don't overwrite a different model of the same name
    base = re.sub(r"[^\w.-]", "_", path.stem)
    name = base + (".step" if is_step else ext)
    n = 2
    while (lib.models_dir / name).exists() and (lib.models_dir / name).read_bytes() != data:
        name, n = f"{base}_{n}" + (".step" if is_step else ext), n + 1
    ref = lib.add_model(name, data)
    offset = _initial_model_offset(path.read_text(encoding="utf-8"), step_bbox(data) if is_step else None)
    fp = Footprint(path)
    fp.set_models([Model(ref, offset, (0.0, 0.0, 0.0))])
    fp.save()
    lib.refresh(force=True)
    d = part_detail(ipn)
    d["model_note"] = f"Attached {name}. Check the 3D view; use adjust placement if it's off."
    return d


@app.get("/api/next-ipn/{prefix}")
def next_ipn(prefix: str):
    return {"ipn": get_library().next_ipn(prefix)}


# --------------------------------------------------------------------- rendering
@app.get("/api/render/symbol/{ipn}.svg")
def render_symbol(ipn: str, unit: int = 1):
    lib = get_library()
    p = lib.part(ipn)
    path = lib.symbol_lib_path(p.lib) if p else None
    if p is None:
        g = next((g for g in lib.generic_symbols() if g["name"] == ipn), None)
        if not g:
            raise HTTPException(404, ipn)
        path = lib.symbol_lib_path(g["lib"])
    try:
        return Response(render.symbol_svg_from_lib(path, ipn, unit), media_type=SVG)
    except render.RenderError as e:
        _err(e, 500)


@app.get("/api/render/footprint.svg")
def render_footprint(ref: str):
    path = get_library().footprint_path(ref)
    if not path:
        raise HTTPException(404, ref)
    try:
        return Response(render.footprint_svg(path.read_text(encoding="utf-8")), media_type=SVG)
    except render.RenderError as e:
        _err(e, 500)


@app.get("/api/render/footprint3d.png")
def render_footprint_3d(ref: str, side: str = "iso", size: int = 480):
    lib = get_library()
    path = lib.footprint_path(ref)
    if not path:
        raise HTTPException(404, ref)
    text = path.read_text(encoding="utf-8")
    files = [Path(config.expand_vars(m.path)) for m in footprint_info(Doc(text).top).models]
    try:
        return Response(render.footprint_3d_png(text, side, min(max(size, 128), 1200), files), media_type="image/png")
    except render.RenderError as e:
        _err(e, 500)


@app.get("/api/models/{name}")
def model_file(name: str):
    p = (config.MODELS_DIR / name).resolve()
    if not str(p).startswith(str(config.MODELS_DIR.resolve())) or not p.exists():
        raise HTTPException(404, name)
    return FileResponse(p, media_type="application/octet-stream")


@app.post("/api/render/symbol-text.svg")
def render_symbol_text(body: dict = Body(...)):
    try:
        return Response(render.symbol_svg(body["text"], body["name"], body.get("unit", 1)), media_type=SVG)
    except render.RenderError as e:
        _err(e, 500)


@app.post("/api/render/footprint-text.svg")
def render_footprint_text(body: dict = Body(...)):
    try:
        return Response(render.footprint_svg(body["text"]), media_type=SVG)
    except render.RenderError as e:
        _err(e, 500)


# --------------------------------------------------------------------- footprints / stock
@app.get("/api/footprints")
def kpl_footprints():
    lib = get_library()
    out = []
    for ref, fi in sorted(lib.footprints().items()):
        out.append({"ref": ref, "pads": len(fi.pads), "models": len(fi.models), "courtyard": fi.has_courtyard,
                    "used_by": lib.where_footprint_used(ref), "descr": fi.descr})
    return out


@app.get("/api/stock/footprints")
def stock_footprints(q: str = "", limit: int = 60):
    return stock.search_footprints(q, limit) if q.strip() else []


@app.get("/api/stock/symbols")
def stock_symbols(q: str = "", limit: int = 60):
    return stock.search_symbols(q, limit) if q.strip() else []


@app.get("/api/stock/footprint.svg")
def stock_footprint_svg(lib: str, name: str):
    try:
        return Response(render.footprint_svg(stock.footprint_text(lib, name)), media_type=SVG)
    except (OSError, render.RenderError) as e:
        _err(e, 404)


@app.get("/api/stock/symbol.svg")
def stock_symbol_svg(lib: str, name: str):
    try:
        return Response(render.symbol_svg(stock.symbol_text(lib, name), name), media_type=SVG)
    except (OSError, KeyError, render.RenderError) as e:
        _err(e, 404)


# --------------------------------------------------------------------- suppliers & LCSC CAD
@app.get("/api/suppliers/check")
def suppliers_check():
    """Live test of each supplier API (Settings page)."""
    return suppliers.check()


@app.put("/api/suppliers/keys")
def suppliers_save_keys(body: dict = Body(...), x_kilo: str | None = Header(default=None)):
    """Save (value) or remove (null / "") supplier API keys in the OS credential store. Values never come back."""
    from . import keystore
    _need_kilo_header(x_kilo)
    bad = [k for k in body if k not in keystore.ALLOWED]
    if bad:
        raise HTTPException(400, f"not a supplier key: {', '.join(bad)}")
    try:
        for k, v in body.items():
            keystore.put(k, v if isinstance(v, str) else None)
    except keystore.KeystoreError as e:
        raise HTTPException(500, str(e))
    return suppliers.check()


@app.post("/api/suppliers/keys/move")
def suppliers_move_keys(body: dict = Body(...), x_kilo: str | None = Header(default=None)):
    """Move a supplier's keys from Windows user environment variables into KiLO's credential store.
    Each key is saved and read back before its variable is deleted, so nothing is lost if saving fails."""
    from . import keystore
    _need_kilo_header(x_kilo)
    names = suppliers.KEYS.get(body.get("supplier", ""))
    if not names:
        raise HTTPException(400, "unknown supplier")
    moved, kept = [], []
    try:
        for k in names:
            v, src = config.secret_with_source(k)
            if src != config.USER_ENV:
                kept.append(k)
                continue
            keystore.put(k, v)
            if keystore.get(k) != v:
                raise keystore.KeystoreError(f"{k} didn't read back from the credential store; variable left in place")
            config.user_env_delete(k)
            moved.append(k)
    except keystore.KeystoreError as e:
        raise HTTPException(500, str(e))
    except OSError as e:
        raise HTTPException(500, f"saved in KiLO, but couldn't remove the environment variable: {e}")
    return {"moved": moved, "not_moved": kept, "check": suppliers.check()}


@app.get("/api/suppliers/status")
def supplier_status():
    return suppliers.status()


@app.get("/api/suppliers/search")
def supplier_search(q: str, limit: int = 8):
    return suppliers.search_all(q, limit)


@app.get("/api/suppliers/{provider}/{pn:path}")
def supplier_get(provider: str, pn: str):
    p = suppliers.providers().get(provider)
    if not p:
        raise HTTPException(404, provider)
    try:
        r = p.get(pn)
    except suppliers.ProviderError as e:
        _err(e, 502)
    if not r:
        raise HTTPException(404, pn)
    return r.to_dict()


@app.post("/api/parts/{ipn}/find")
def part_find(ipn: str, body: dict = Body(default={})):
    """Find & fill: look the part up by every clue it has (fields may be the unsaved form)."""
    from . import fill
    p = get_library().part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    return fill.find(body.get("fields") or p.fields, p.footprint_ref)


@app.get("/api/parts/{ipn}/live")
def part_live(ipn: str):
    p = get_library().part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    return suppliers.lookup_part(p.fields)


@app.get("/api/lcsc/{code}/convert")
def lcsc_preview(code: str, category: str | None = None, refresh: bool = False):
    try:
        c = lcsc_convert(code, category=category, refresh=refresh, fetch_3d=True)
    except (lcsc_api.LcscError, ValueError) as e:
        _err(e, 404)
    d = c.to_dict()
    try:
        det = suppliers.providers()["lcsc"].get(code)
    except Exception:  # noqa: BLE001
        det = None
    if det:
        d["supplier"] = det.to_dict()
        kc = det.extra.get("kpl_category")
        if kc and not category:
            d["fields"]["_category"] = kc
        for k, v in (("Datasheet", det.datasheet), ("Manufacturer", det.manufacturer), ("Lifecycle", det.lifecycle),
                     ("RoHS", det.rohs), ("JLC_Type", det.extra.get("jlc_type"))):
            if v:
                d["fields"][k] = v
        if det.description and len(det.description) > len(d["fields"].get("Description") or ""):
            d["fields"]["Description"] = det.description
    # KiCad-first: stock symbols that fit this part (named for the MPN, or the category default)
    try:
        from .kicad.footprints import footprint_info as _fpi
        from .kicad.sexpr import Doc as _Doc
        pads = _fpi(_Doc(c.footprint["text"]).top).pad_numbers
        cat = d["fields"].get("_category") or category
        d["kicad_symbols"] = [x for x in kicad_lib.suggest_symbols(cat, d["fields"].get("MPN", ""), "", "", pads)
                              if x.get("check", {}).get("exact") or
                              (x["why"].startswith("named") and x.get("check", {}).get("ok"))]
    except Exception:  # noqa: BLE001
        d["kicad_symbols"] = []
    existing = get_library().find_by("MPN", c.fields.get("MPN", "")) or get_library().find_by("LCSC", c.lcsc)
    d["existing"] = [p.ipn for p in existing]
    return d


@app.get("/api/lcsc/{code}/preview3d.png")
def lcsc_preview_3d(code: str, side: str = "iso"):
    c = lcsc_convert(code, fetch_3d=True)
    files = []
    # stage the model in a cache-side mirror of the library layout so ${KPL_LIB_DIR} resolves
    # without writing anything into library/ before the part is actually created
    stage = config.CACHE_DIR / "preview_lib"
    if c.model:
        dest = stage / config.MODELS_DIR.relative_to(config.LIB_DIR) / c.model["filename"]
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(lcsc_api.step_model(c.model["uuid"]))
        files = [dest]
    try:
        return Response(render.footprint_3d_png(c.footprint["text"], side, 480, files, lib_dir=stage), media_type="image/png")
    except render.RenderError as e:
        _err(e, 500)


# --------------------------------------------------------------------- passives
@app.get("/api/passives/candidates")
def passive_candidates(kind: str, value: str, package: str, prefer_basic: bool = True):
    v = parts.parse_value(value)
    if v is None:
        raise HTTPException(400, f"cannot parse value '{value}'")
    rows = parts.find_passive(kind, v, package, prefer_basic, limit=8)
    lib = get_library()
    for r in rows:
        r["existing"] = [p.ipn for p in lib.find_by("LCSC", f"C{r['lcsc']}")]
    return {"value": v, "rows": rows}


@app.post("/api/passives/generate")
def passive_generate(body: dict = Body(...)):
    """body: {kind, package, values:[str] | series:'E24', from:'10', to:'1M', prefer_basic}"""
    kind, pkg = body["kind"], body["package"]
    if body.get("series"):
        vals = parts.series_values(body["series"], parts.parse_value(body["from"]), parts.parse_value(body["to"]))
    else:
        vals = [parts.parse_value(v) for v in body.get("values", [])]
    r = parts.generate_passives(kind, pkg, vals, body.get("prefer_basic", True))
    kicad_setup.sync()
    return r


# --------------------------------------------------------------------- KiCad
@app.get("/api/kicad/status")
def kicad_status():
    return {"current": kicad_setup.status(), "versions": [p.name for p in kicad_setup.config_dirs()],
            "cli": config.kicad_cli(), "lib_dir": str(config.LIB_DIR)}


@app.post("/api/kicad/connect")
def kicad_connect(body: dict = Body(default={})):
    try:
        return kicad_setup.connect(kpl_only=bool(body.get("kpl_only")))
    except FileNotFoundError as e:
        _err(e)


@app.post("/api/kicad/disconnect")
def kicad_disconnect():
    return kicad_setup.disconnect()


@app.post("/api/kicad/restore")
def kicad_restore(body: dict = Body(...)):
    try:
        return kicad_setup.restore(body["name"])
    except FileNotFoundError as e:
        _err(e, 404)


# --------------------------------------------------------------------- git
def _git(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except git_ops.GitError as e:
        _err(e)


@app.get("/api/git/status")
def git_status():
    return {"info": git_ops.info(), **(git_ops.status() if git_ops.is_repo() else {"files": [], "parts": []}),
            "log": git_ops.log(15)}


@app.get("/api/git/part-diff/{ipn}")
def git_part_diff(ipn: str, lib: str):
    old = git_ops.head_symbol_text(lib, ipn)
    return {"old_svg": render.symbol_svg(old, ipn) if old else None}


@app.post("/api/git/commit")
def git_commit(body: dict = Body(...)):
    return {"result": _git(git_ops.commit, body.get("message", ""))}


@app.post("/api/git/pull")
def git_pull():
    r = _git(git_ops.pull)
    get_library().refresh(force=True)
    return {"result": r}


@app.post("/api/git/push")
def git_push():
    return {"result": _git(git_ops.push)}


@app.post("/api/git/branch")
def git_branch(body: dict = Body(...)):
    r = _git(git_ops.checkout, body["name"], bool(body.get("create")))
    get_library().refresh(force=True)
    return {"result": r}


@app.get("/api/git/prs")
def git_prs(state: str = "open"):
    return _git(git_ops.prs, state)


@app.post("/api/git/prs")
def git_pr_create(body: dict = Body(...)):
    return {"url": _git(git_ops.pr_create, body["title"], body.get("body", ""), body.get("base", "main"))}


@app.get("/api/git/prs/{number}")
def git_pr_view(number: int):
    return _git(git_ops.pr_view, number)


@app.post("/api/git/prs/{number}/checkout")
def git_pr_checkout(number: int):
    r = _git(git_ops.pr_checkout, number)
    get_library().refresh(force=True)
    return {"result": r}


@app.post("/api/git/prs/{number}/merge")
def git_pr_merge(number: int, body: dict = Body(default={})):
    return {"result": _git(git_ops.pr_merge, number, body.get("method", "squash"))}


@app.post("/api/git/remote")
def git_remote(body: dict = Body(...)):
    return {"result": _git(git_ops.create_remote, body["name"], body.get("private", True))}


@app.post("/api/git/invite")
def git_invite(body: dict = Body(...)):
    return {"result": _git(git_ops.invite, body["username"], body.get("permission", "push"))}


# --------------------------------------------------------------------- import inbox
@app.post("/api/import/scan")
def import_scan(body: dict = Body(default={})):
    return importer.scan(Path(body["root"]) if body.get("root") else None)


@app.get("/api/import/inbox")
def import_inbox(status: str | None = None):
    return importer.list_inbox(status)


@app.get("/api/import/inbox/{id_}")
def import_options(id_: str):
    try:
        return importer.options(id_)
    except KeyError:
        raise HTTPException(404, id_)


@app.post("/api/import/inbox/{id_}/accept")
def import_accept(id_: str, body: dict = Body(...)):
    try:
        ipn = importer.accept(id_, body["mode"], body.get("category"), body.get("lcsc"), body.get("fields"))
    except (parts.PartError, KeyError, ValueError, lcsc_api.LcscError) as e:
        _err(e)
    kicad_setup.sync()
    return {"ipn": ipn}


@app.post("/api/import/inbox/{id_}/reject")
def import_reject(id_: str):
    importer.reject(id_)
    return {"ok": True}


@app.post("/api/import/accept-all")
def import_accept_all(body: dict = Body(default={})):
    return importer.accept_all(body.get("mode", "auto"))


@app.get("/api/import/accept-all")
def import_accept_all_status():
    return importer.accept_all_status()


# --------------------------------------------------------------------- KiCad stock library browser
@app.get("/api/kicad-lib/symbol-libs")
def kl_symbol_libs():
    return kicad_lib.symbol_libs()


@app.get("/api/kicad-lib/footprint-libs")
def kl_footprint_libs():
    return kicad_lib.footprint_libs()


@app.get("/api/kicad-lib/symbols")
def kl_symbols(lib: str | None = None, q: str = "", limit: int = 400):
    return kicad_lib.list_symbols(lib, q, 5000 if lib and not q else limit)


@app.get("/api/kicad-lib/footprints")
def kl_footprints(lib: str | None = None, q: str = "", limit: int = 400):
    return kicad_lib.list_footprints(lib, q, 5000 if lib and not q else limit)


@app.get("/api/kicad-lib/symbol")
def kl_symbol(lib: str, name: str, ipn: str | None = None):
    try:
        d = dict(kicad_lib.symbol_details(lib, name))
    except (OSError, KeyError) as e:
        _err(e, 404)
    if ipn:  # check against the part's current footprint
        L = get_library()
        p = L.part(ipn)
        if p and p.footprint:
            d["check"] = kicad_lib.pin_check(d["pin_numbers"], p.footprint["pad_numbers"])
    return d


@app.get("/api/kicad-lib/footprint")
def kl_footprint(lib: str, name: str, ipn: str | None = None):
    try:
        d = dict(kicad_lib.footprint_details(lib, name))
    except (OSError, KeyError) as e:
        _err(e, 404)
    if ipn:
        L = get_library()
        p = L.part(ipn)
        if p:
            d["check"] = kicad_lib.pin_check({x["number"] for x in p.pins}, d["pad_numbers"])
            cur = L.footprint_path(p.footprint_ref) if p.footprint_ref else None
            if cur:
                d["compare"] = stock.compare_layouts(cur.read_text(encoding="utf-8"), stock.footprint_text(lib, name))
    return d


@app.get("/api/kicad-lib/footprint3d.png")
def kl_footprint_3d(lib: str, name: str, side: str = "iso"):
    try:
        text = stock.footprint_text(lib, name)
        files = []
        for m in kicad_lib.footprint_details(lib, name)["models"]:
            f = Path(config.expand_vars(m["path"]))
            files += [x for x in (f.with_suffix(".step"), f) if x.exists()][:1]
        return Response(render.footprint_3d_png(text, side, 420, files), media_type="image/png")
    except (OSError, render.RenderError) as e:
        _err(e, 404)


@app.get("/api/parts/{ipn}/suggest/symbols")
def part_suggest_symbols(ipn: str):
    p = get_library().part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    pads = set(p.footprint["pad_numbers"]) if p.footprint else None
    return kicad_lib.suggest_symbols(p.category, p.fields.get("MPN", ""), p.fields.get("Value", ""), "", pads)


@app.get("/api/parts/{ipn}/suggest/footprints")
def part_suggest_footprints(ipn: str):
    L = get_library()
    p = L.part(ipn)
    if not p:
        raise HTTPException(404, ipn)
    pins = {x["number"] for x in p.pins}
    cur = L.footprint_path(p.footprint_ref) if p.footprint_ref else None
    filters = []
    try:  # fp filters of the KiCad symbol this part is based on (kept as ki_fp_filters)
        filters = (p.fields.get("ki_fp_filters") or "").split()
    except Exception:  # noqa: BLE001
        pass
    from .health import _part_chip_sizes
    pkgs = "|".join(dict.fromkeys([p.fields.get("Package", ""), *_part_chip_sizes(p.fields).values()]))
    return kicad_lib.suggest_footprints(p.category, pkgs, pins, filters,
                                        cur.read_text(encoding="utf-8") if cur else None, p.footprint_ref or "")


@app.post("/api/parts/bulk-symbol")
def bulk_symbol(body: dict = Body(...)):
    """Assign one KiCad stock symbol to many parts. dry_run -> only the pin/pad checks."""
    L = get_library()
    lib_, name = body["lib"], body["name"]
    det = kicad_lib.symbol_details(lib_, name)
    results = []
    for ipn in body.get("ipns", []):
        p = L.part(ipn)
        if not p:
            results.append({"ipn": ipn, "status": "missing"})
            continue
        chk = kicad_lib.pin_check(det["pin_numbers"], p.footprint["pad_numbers"]) if p.footprint else None
        ok = chk is None or chk["exact"]
        r = {"ipn": ipn, "check": chk,
             "status": "ok" if ok else ("pin_mismatch" if chk and not chk["ok"] else "unconnected_pads")}
        if not body.get("dry_run") and (ok or body.get("force")):
            try:
                L.replace_symbol(ipn, stock.symbol_text(lib_, name), name)
                r["status"] = "applied"
            except Exception as e:  # noqa: BLE001
                r.update(status="error", error=str(e))
        results.append(r)
    return {"symbol": det["ref"], "results": results}


@app.get("/api/settings/category-symbols")
def category_symbols():
    return [{"prefix": c["prefix"], "name": c["name"], "symbol": c.get("symbol") or ""} for c in config.categories()]


@app.put("/api/settings/category-symbols/{prefix}")
def set_category_symbol(prefix: str, body: dict = Body(...)):
    ref = (body.get("symbol") or "").strip() or None
    if ref and not kicad_lib.is_stock_symbol(ref):
        raise HTTPException(400, f"{ref} is not a KiCad library symbol")
    try:
        kicad_lib.set_category_default_symbol(prefix, ref)
    except KeyError:
        raise HTTPException(404, prefix)
    return category_symbols()


# --------------------------------------------------------------------- projects / BOM
@app.get("/api/projects")
def projects(root: str | None = None):
    out = []
    for p in find_projects(Path(root) if root else None):
        out.append({"name": p.name, "dir": str(p.dir), "sheets": len(p.schematics), "pcb": bool(p.pcb)})
    return out


def _proj(name: str):
    try:
        return bom.project_by_name(name)
    except KeyError:
        raise HTTPException(404, name)


@app.get("/api/projects/{name}/audit")
def project_audit(name: str):
    return bom.audit(_proj(name))


@app.get("/api/projects/{name}/bom")
def project_bom(name: str, qty: int = 1, live: bool = False):
    return bom.bom(_proj(name), qty, live)


@app.get("/api/projects/{name}/jlc-bom.csv")
def project_jlc_bom(name: str):
    return PlainTextResponse(bom.jlc_bom_csv(_proj(name)), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_jlc_bom.csv"'})


@app.get("/api/projects/{name}/jlc-cpl.csv")
def project_jlc_cpl(name: str):
    try:
        csv_ = bom.jlc_cpl_csv(_proj(name))
    except FileNotFoundError as e:
        _err(e, 404)
    return PlainTextResponse(csv_, media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_jlc_cpl.csv"'})


@app.get("/api/projects/{name}/relink")
def project_relink_plan(name: str):
    return bom.relink_plan(_proj(name))


@app.post("/api/projects/{name}/relink")
def project_relink_apply(name: str):
    return bom.relink_apply(_proj(name))


_WU: dict = {"t": 0, "map": {}}


def where_used(ipn: str) -> list[dict]:
    """IPN -> [{project, refs}] across projects (cached 2 min)."""
    import time
    if time.time() - _WU["t"] > 120:
        m: dict = {}
        from .projects import instances
        for pr in find_projects():
            try:
                insts, _ = instances(pr)
            except Exception:  # noqa: BLE001
                continue
            for i in insts:
                name = merge.resolve(i.lib_id.partition(":")[2])
                if i.lib_id.startswith(config.LIB_PREFIX):
                    m.setdefault(name, {}).setdefault(pr.name, []).append(i.ref)
        _WU.update(t=time.time(), map=m)
    return [{"project": k, "refs": v} for k, v in _WU["map"].get(ipn, {}).items()]


# --------------------------------------------------------------------- blocks
@app.get("/api/blocks")
def list_blocks():
    return blocks.list_blocks()


@app.get("/api/blocks/{lib}/{name}.svg")
def block_svg(lib: str, name: str):
    try:
        return Response(blocks.block_svg(lib, name), media_type=SVG)
    except (FileNotFoundError, render.RenderError) as e:
        _err(e, 404)


@app.post("/api/blocks")
def create_block(body: dict = Body(...)):
    try:
        r = blocks.create_from_sheet(body["sheet"], body["name"], body.get("description", ""), body.get("keywords", ""))
    except (FileNotFoundError, FileExistsError, ValueError) as e:
        _err(e)
    kicad_setup.sync()
    return r


@app.get("/api/projects/{name}/sheets")
def project_sheets(name: str):
    p = _proj(name)
    return [str(s) for s in p.schematics]


# --------------------------------------------------------------------- generic symbols
@app.get("/api/generic")
def generic_symbols():
    return get_library().generic_symbols()


# --------------------------------------------------------------------- static frontend
if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = config.FRONTEND_DIST / path
        if path and f.is_file() and config.FRONTEND_DIST.resolve() in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(config.FRONTEND_DIST / "index.html")
