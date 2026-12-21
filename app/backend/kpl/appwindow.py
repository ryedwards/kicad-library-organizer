"""KPL's own application window (Windows): the web UI in a native window instead of a browser tab.

Uses pywebview with Microsoft Edge WebView2, which is part of Windows 10/11. The window must own the
main thread, so the web server runs on a background thread (see tray.run).

Closing the window hides it: KPL keeps running in the tray (click the K icon to bring it back).
Quit KPL from the tray menu or Settings. Size and position are remembered between runs.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import threading

from . import config

APP = "KPL Library Manager"
APP_ID = "KPL.LibraryManager"  # taskbar identity: KPL's window groups under its own icon, not Python's
STATE = config.CACHE_DIR / "window.json"
log = logging.getLogger("kpl.window")

_window = None
_quitting = threading.Event()


def available() -> tuple[bool, str]:
    """Can KPL open its own window here? (Windows with WebView2; otherwise it falls back to the browser.)"""
    if os.name != "nt":
        return False, "the app window is Windows-only"
    try:
        import webview  # noqa: F401
        from webview.platforms import winforms
    except Exception as e:  # noqa: BLE001 - missing package, or .NET not loadable
        return False, f"pywebview unavailable ({e})"
    if not winforms.is_chromium:
        return False, "Microsoft Edge WebView2 Runtime isn't installed"
    return True, ""


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(win) -> None:
    try:
        d = _load_state()
        if not d.get("maximized"):
            d.update(width=win.width, height=win.height, x=win.x, y=win.y)
        STATE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:  # noqa: BLE001 - never let this break closing
        log.exception("couldn't save window position")


def _set_flag(**kw) -> None:
    d = _load_state()
    d.update(kw)
    try:
        STATE.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def show() -> bool:
    """Bring the window to the front (from the tray, or when KPL is started a second time)."""
    if not _window:
        return False
    _window.show()
    _window.restore()
    _window.on_top = True  # reliable way to come to the front past Windows' focus rules
    _window.on_top = False
    return True


def close() -> None:
    """Really close the window (Quit): ends run()."""
    _quitting.set()
    if _window:
        _window.destroy()


def pick_folder(initial: str = "") -> str:
    """Native folder picker owned by the KPL window. '' when cancelled."""
    import webview
    r = _window.create_file_dialog(webview.FileDialog.FOLDER, directory=initial) if _window else None
    return (r[0] if isinstance(r, (list, tuple)) else r) or ""


def run(url: str, hidden: bool = False, on_first_hide=None) -> None:
    """Open the KPL window and run its event loop on this (the main) thread until close()."""
    global _window
    import webview

    try:  # own taskbar group + icon instead of Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # noqa: BLE001
        pass
    webview.settings["ALLOW_DOWNLOADS"] = True  # JLC BOM/CPL exports -> Save As dialog
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # datasheets, GitHub links
    st = _load_state()
    geo = {k: st[k] for k in ("width", "height", "x", "y") if isinstance(st.get(k), int)}
    geo.setdefault("width", 1440)
    geo.setdefault("height", 920)
    win = webview.create_window(APP, url, min_size=(960, 640), hidden=hidden, maximized=bool(st.get("maximized")),
                                text_select=True, background_color="#18181b", **geo)
    _window = win
    told = {"hidden": bool(st.get("told_hidden"))}

    def on_closing():
        if _quitting.is_set():
            _save_state(win)
            return True
        _save_state(win)
        threading.Thread(target=win.hide, daemon=True).start()  # close = hide; KPL stays in the tray
        if not told["hidden"] and on_first_hide:
            told["hidden"] = True
            _set_flag(told_hidden=True)
            on_first_hide()
        return False  # cancel the close

    win.events.closing += on_closing
    win.events.maximized += lambda: _set_flag(maximized=True)
    win.events.restored += lambda: _set_flag(maximized=False)
    storage = config.CACHE_DIR / "webview"  # keeps theme and other UI settings between runs
    storage.mkdir(parents=True, exist_ok=True)
    icon = config.REPO_ROOT / "app" / "kpl.ico"
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(storage),
                  icon=str(icon) if icon.exists() else None)
    _window = None
