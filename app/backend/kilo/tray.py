"""KiLO on Windows: its own app window + a system-tray icon, with no console window.

Tray icon menu: Open KiLO - Open in browser - Open library folder - Open log - Restart server -
Start with Windows - Quit.  The tray is written directly against the Win32 API (ctypes).

Threads: KiLO's window (appwindow, pywebview) owns the main thread; the web server (uvicorn) runs
on a background thread; the tray icon + its Win32 message loop run on a daemon thread.
Without WebView2, KiLO falls back to a browser tab and the server runs on the main thread.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from ctypes import wintypes as w
from pathlib import Path

from . import config

APP = "KiLO"
OLD_APP = "KPL Library Manager"  # shortcut name before the KiLO rename
STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
STARTUP_LNK = STARTUP / f"{APP}.lnk"
LOG = config.CACHE_DIR / "kilo.log"

# --------------------------------------------------------------------------- Win32
user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
shell32 = ctypes.WinDLL("shell32", use_last_error=True) if os.name == "nt" else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM) if os.name == "nt" else None

WM_DESTROY, WM_CLOSE, WM_COMMAND, WM_NULL, WM_APP = 0x0002, 0x0010, 0x0111, 0x0000, 0x8000
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205
WM_TRAY = WM_APP + 1
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x800
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x2, 0x80, 0x100
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
SM_CXSMICON, SM_CYSMICON = 49, 50
ERROR_ALREADY_EXISTS = 183


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT), ("hIcon", w.HICON), ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256),
        ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
        ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", w.HICON),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC if WNDPROC else ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON), ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HICON),
    ]


def _protos():
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user32.CreateWindowExW.restype = w.HWND
    user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.LoadImageW.restype = w.HANDLE
    user32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
    user32.CreatePopupMenu.restype = w.HMENU
    user32.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
    user32.SetMenuDefaultItem.argtypes = [w.HMENU, w.UINT, w.UINT]
    user32.TrackPopupMenu.argtypes = [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID]
    user32.DestroyMenu.argtypes = [w.HMENU]
    user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user32.SetForegroundWindow.argtypes = [w.HWND]
    user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.RegisterWindowMessageW.argtypes = [w.LPCWSTR]
    shell32.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    kernel32.GetModuleHandleW.restype = w.HMODULE
    kernel32.CreateMutexW.restype = w.HANDLE
    kernel32.CreateMutexW.argtypes = [w.LPVOID, w.BOOL, w.LPCWSTR]
    kernel32.CloseHandle.argtypes = [w.HANDLE]


class TrayIcon:
    """Minimal Shell_NotifyIcon wrapper. items: list of (id, label, enabled, checked) or None for a separator."""

    def __init__(self, icon_path: Path, tip: str, menu, on_command, on_default):
        self.icon_path, self.tip = icon_path, tip
        self.menu, self.on_command, self.on_default = menu, on_command, on_default
        self.hwnd = None
        self._ready = threading.Event()

    # -- public, thread-safe
    def start(self):
        self._thread = threading.Thread(target=self._run, name="kpl-tray", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self):
        """Remove the icon and end the message loop (waits, so no 'ghost' icon is left behind)."""
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(3)

    def notify(self, title: str, text: str):
        if self.hwnd:
            nid = self._nid(NIF_INFO)
            nid.szInfoTitle, nid.szInfo = title[:63], text[:255]
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def set_tip(self, tip: str):
        self.tip = tip
        if self.hwnd:
            nid = self._nid(NIF_TIP)
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    # -- internals (tray thread)
    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID, nid.uFlags = self.hwnd, 1, flags
        nid.uCallbackMessage, nid.hIcon = WM_TRAY, self.hicon
        nid.szTip = self.tip[:127]
        return nid

    def _add(self):
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)))

    def _show_menu(self):
        h = user32.CreatePopupMenu()
        for item in self.menu():
            if item is None:
                user32.AppendMenuW(h, MF_SEPARATOR, 0, None)
                continue
            id_, label, enabled, checked = item
            user32.AppendMenuW(h, MF_STRING | (0 if enabled else MF_GRAYED) | (MF_CHECKED if checked else 0), id_, label)
        user32.SetMenuDefaultItem(h, 1, 0)
        pt = w.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(h, TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(h)
        if cmd:
            threading.Thread(target=self.on_command, args=(cmd,), daemon=True).start()

    def _run(self):
        _protos()
        hinst = kernel32.GetModuleHandleW(None)
        taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAY:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    threading.Thread(target=self.on_default, daemon=True).start()
                elif lparam == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if msg == taskbar_created:  # Explorer restarted -> icon is gone, add it back
                self._add()
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(wndproc)  # keep a reference for the lifetime of the window
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._wndproc, hinst, "KiLOTrayWindow"
        user32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, "KiLOTrayWindow", APP, 0, 0, 0, 0, 0, None, None, hinst, None)
        self.hicon = user32.LoadImageW(None, str(self.icon_path), IMAGE_ICON, user32.GetSystemMetrics(SM_CXSMICON),
                                       user32.GetSystemMetrics(SM_CYSMICON), LR_LOADFROMFILE)
        if not self.hicon:  # missing/unreadable .ico: a stock icon beats an invisible, unclickable tray slot
            user32.LoadIconW.restype = w.HICON
            self.hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
        self._add()
        self._ready.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


# --------------------------------------------------------------------------- shortcuts
def pythonw() -> Path:
    exe = Path(sys.executable)
    cand = exe.with_name("pythonw.exe")
    return cand if cand.exists() else exe


def make_shortcut(lnk: Path, args: str, minimized: bool = False) -> None:
    """Create a .lnk that starts KiLO in the tray (no console window)."""
    icon = config.REPO_ROOT / "app" / "kilo.ico"
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$l = $ws.CreateShortcut('{lnk}'); $l.TargetPath = '{pythonw()}'; $l.Arguments = '{args}'; "
        f"$l.WorkingDirectory = '{config.REPO_ROOT / 'app' / 'backend'}'; $l.IconLocation = '{icon}'; "
        f"$l.WindowStyle = {7 if minimized else 1}; $l.Description = '{APP}'; $l.Save()"
    )
    lnk.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(r.stderr.strip())


def desktop_dir() -> Path:
    """The real Desktop folder (OneDrive often moves it away from ~/Desktop)."""
    buf = ctypes.create_unicode_buffer(260)
    if shell32 and shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:  # CSIDL_DESKTOPDIRECTORY
        return Path(buf.value)
    return Path.home() / "Desktop"


def shortcut_paths() -> list[Path]:
    return [desktop_dir() / f"{APP}.lnk", Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs" / f"{APP}.lnk"]


def shortcuts_exist() -> bool:
    return all(p.exists() for p in shortcut_paths())


def make_shortcuts() -> list[str]:
    """Desktop + Start-menu shortcuts that start KiLO in the tray."""
    for lnk in shortcut_paths():
        make_shortcut(lnk, "-m kilo tray")
    return [str(p) for p in shortcut_paths()]


def migrate_shortcuts() -> None:
    """Replace shortcuts made before the KiLO rename (they start `-m kpl`, which no longer exists)."""
    if os.name != "nt":
        return
    old = [p.with_name(f"{OLD_APP}.lnk") for p in shortcut_paths()]
    if any(p.exists() for p in old):
        for p in old:
            p.unlink(missing_ok=True)
        make_shortcuts()
    old_start = STARTUP / f"{OLD_APP}.lnk"
    if old_start.exists():
        old_start.unlink(missing_ok=True)
        set_autostart(True)
    # shortcuts made right after the rename pointed at app/kpl.ico, which no longer exists (blank icon)
    stale = [p for p in shortcut_paths() + [STARTUP_LNK] if p.exists() and b"kpl.ico" in p.read_bytes().replace(b"\0", b"")]
    if any(p != STARTUP_LNK for p in stale):
        make_shortcuts()
    if STARTUP_LNK in stale:
        set_autostart(True)


def autostart_enabled() -> bool:
    return STARTUP_LNK.exists()


def set_autostart(on: bool) -> None:
    if on:
        make_shortcut(STARTUP_LNK, "-m kilo tray --quiet")
    elif STARTUP_LNK.exists():
        STARTUP_LNK.unlink()


# --------------------------------------------------------------------------- app
def _show_running(url: str) -> None:
    """KiLO is already running: bring its window to the front, or open it in the browser."""
    import httpx
    try:
        if httpx.post(url + "/api/app/show", headers={"X-KiLO": "1"}, timeout=5).status_code == 200:
            return
    except Exception:  # noqa: BLE001
        pass
    webbrowser.open(url)


def run(port: int = 8765, quiet: bool = False, open_browser: bool = True) -> None:
    """Start KiLO: its window (or a browser tab) plus the tray icon.
    quiet: start hidden in the tray, no notification (used at Windows sign-in)."""
    if os.name != "nt":
        print("The tray icon is Windows-only; running in this terminal instead (Ctrl+C to stop).")
        from .cli import main
        main(["serve", "--port", str(port)] + (["--no-browser"] if quiet else []))
        return
    import uvicorn
    from . import appwindow
    from . import server as srv
    from .cli import _ensure_frontend, _kpl_at, _port_free

    # pythonw has no console: send output to a log file
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None or not sys.stdout.isatty():
        log = open(LOG, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log

    url = f"http://localhost:{port}"
    if _kpl_at(url):  # already running (tray or console) -> just show it
        if not quiet:
            _show_running(url)
        return
    _protos()
    mutex = kernel32.CreateMutexW(None, False, "Local\\KiLOTray")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return  # another instance is starting up
    try:
        migrate_shortcuts()
    except Exception:  # noqa: BLE001 - never block startup over a shortcut
        pass
    while not _port_free("127.0.0.1", port):
        port += 1
    url = f"http://localhost:{port}"
    try:
        _ensure_frontend(quiet=True)
    except Exception as e:  # noqa: BLE001
        print(f"UI build failed: {e}")

    use_window, why_not = appwindow.available()
    if not use_window:
        print(f"Opening KiLO in the browser: {why_not}")
    state = {"server": None, "restart": False, "quit": False, "relaunch": False}

    def stop_server():
        if state["server"]:
            state["server"].should_exit = True

    def quit_app():
        state["quit"] = True
        stop_server()
        if use_window:
            appwindow.close()

    def relaunch():  # library switched: config.LIB_DIR is fixed per process, so start a fresh one
        state["relaunch"] = True
        quit_app()

    def open_kpl():
        if not (use_window and appwindow.show()):
            webbrowser.open(url)

    def on_command(cmd: int):
        if cmd == 1:
            open_kpl()
        elif cmd == 6:
            webbrowser.open(url)
        elif cmd == 2:
            os.startfile(config.LIB_DIR)  # noqa: S606
        elif cmd == 3:
            os.startfile(LOG)  # noqa: S606
        elif cmd == 4:
            state["restart"] = True
            stop_server()
        elif cmd == 5:
            try:
                set_autostart(not autostart_enabled())
                tray.notify(APP, "Will start when you sign in to Windows." if autostart_enabled()
                            else "Won't start automatically any more.")
            except Exception as e:  # noqa: BLE001
                tray.notify(APP, f"Couldn't change startup setting: {e}")
        elif cmd == 9:
            quit_app()

    def menu():
        return [
            (1, "Open KiLO", True, False),
            (6, "Open in browser", True, False),
            (2, "Open library folder", True, False),
            (3, "Open log", LOG.exists(), False),
            None,
            (4, "Restart server", True, False),
            (5, "Start with Windows", True, autostart_enabled()),
            None,
            (9, "Quit KiLO", True, False),
        ]

    def serve():
        """The web server; restarts in place for "Restart server"."""
        while not state["quit"]:
            state["restart"] = False
            cfg = uvicorn.Config("kilo.server:app", host="127.0.0.1", port=port, log_level="warning", log_config=None)
            state["server"] = uvicorn.Server(cfg)
            print(f"KiLO server on {url}")
            state["server"].run()
            if not state["restart"]:
                break
            tray.notify(APP, "Server restarted.")
        if use_window and not state["quit"]:  # server stopped on its own (crash): don't leave a dead window
            quit_app()

    tray = TrayIcon(config.REPO_ROOT / "app" / "kilo.ico", f"{APP}\n{url}", menu, on_command, open_kpl)
    tray.start()
    srv.set_shutdown_hook(quit_app)  # "Quit" from the web UI / `kpl stop`
    srv.set_relaunch_hook(relaunch)  # library switched from the web UI
    if use_window:
        srv.set_window_hooks(appwindow.show, appwindow.pick_folder)
        server_thread = threading.Thread(target=serve, name="kpl-server", daemon=True)
        server_thread.start()
        for _ in range(150):  # open the window once the server answers (max ~15 s)
            if _kpl_at(url) or not server_thread.is_alive():
                break
            threading.Event().wait(0.1)
        try:
            appwindow.run(url, hidden=quiet, on_first_hide=lambda: tray.notify(
                APP, "KiLO is still running here. Click the K icon to open it; right-click to quit."))
        except Exception as e:  # noqa: BLE001 - window failed to open: keep KiLO usable in the browser
            print(f"KiLO window failed ({e}); opening the browser instead.")
            use_window = False
            srv.set_window_hooks(None, None)
            webbrowser.open(url)
            server_thread.join()
        if not state["quit"]:
            quit_app()
        server_thread.join(10)
    else:
        if not quiet:
            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
            threading.Timer(1.0, lambda: tray.notify(APP, f"Running in the background at {url}. "
                                                          "Right-click the K icon to open or quit.")).start()
        serve()
    tray.stop()
    kernel32.CloseHandle(mutex)  # let the new instance take it
    if state["relaunch"]:
        print("Relaunching KiLO (library switched or app updated).")
        # the window closed with the old process, so the new one opens its own (no --quiet)
        from . import appupdate
        args = [str(pythonw()), "-m", "kilo", "tray", "--port", str(port)] + ([] if use_window else ["--quiet"])
        uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv.exe")
        if appupdate.SYNC_ON_RELAUNCH and Path(uv).exists():
            # KiLO updated with new packages: wait for this process to exit, install them, then start
            args = ["cmd", "/c", f'ping -n 4 127.0.0.1 >nul & "{uv}" sync --quiet & ' + subprocess.list2cmdline(args)]
        subprocess.Popen(args, cwd=str(Path(__file__).resolve().parents[1]), close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0))
