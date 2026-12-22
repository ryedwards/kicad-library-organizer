"""Paths and settings."""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(os.environ.get("KILO_REPO") or os.environ.get("KPL_REPO") or Path(__file__).resolve().parents[3])
LOCAL_SETTINGS = REPO_ROOT / "kilo.local.json"     # gitignored, per machine
_OLD_LOCAL_SETTINGS = REPO_ROOT / "kpl.local.json"  # before the KiLO rename: moved over on first use
if not LOCAL_SETTINGS.exists() and _OLD_LOCAL_SETTINGS.exists():
    try:
        _OLD_LOCAL_SETTINGS.rename(LOCAL_SETTINGS)
    except OSError:
        LOCAL_SETTINGS = _OLD_LOCAL_SETTINGS
DEFAULT_LIBRARY = "kpl-budget-library"
# offered on first run ("Get the team library"); KILO_LIBRARY_URL overrides it
DEFAULT_LIBRARY_URL = os.environ.get("KILO_LIBRARY_URL") or os.environ.get("KPL_LIBRARY_URL", "")


def _find_library() -> Path:
    """The part library is its own (private) git repo.  Where it is, first match wins:
    KILO_LIBRARY env var -> kilo.local.json {"library": ...} -> ../kpl-budget-library next to the app."""
    k = library_env_override()
    if k:
        return Path(os.environ[k])
    if LOCAL_SETTINGS.exists():
        try:
            import json
            lib = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8")).get("library")
            if lib:
                return Path(lib) if Path(lib).is_absolute() else (REPO_ROOT / lib).resolve()
        except ValueError:
            pass
    return REPO_ROOT.parent / DEFAULT_LIBRARY


MAX_RECENT = 8


def _local() -> dict:
    import json
    if LOCAL_SETTINGS.exists():
        try:
            d = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except ValueError:
            pass
    return {}


def library_env_override() -> str | None:
    """The env var that pins the library, if any (then kilo.local.json is ignored). KPL_* are the pre-rename names."""
    for k in ("KILO_LIBRARY", "KPL_LIBRARY", "KPL_LIB_DIR_OVERRIDE"):
        if os.environ.get(k):
            return k
    return None


def set_library(path: str | Path) -> Path:
    """Remember the library location for this machine (takes effect on restart).
    The previous one moves to the recent list so switching back is one click."""
    import json
    p = Path(path).expanduser().resolve()
    d = _local()
    recent = [str(p), d.get("library") or "", str(LIB_DIR), *d.get("recent_libraries", [])]
    seen: list[str] = []
    for r in recent:
        if r and str(Path(r).resolve()) not in seen:
            seen.append(str(Path(r).resolve()))
    d["library"] = str(p)
    d["recent_libraries"] = seen[:MAX_RECENT]
    LOCAL_SETTINGS.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return p


def recent_libraries() -> list[str]:
    """Libraries used on this machine, current first."""
    out: list[str] = []
    for r in [str(LIB_DIR), *_local().get("recent_libraries", [])]:
        if r and Path(r).resolve() not in [Path(s).resolve() for s in out]:
            out.append(r)
    return out[:MAX_RECENT]


def forget_library(path: str | Path) -> None:
    import json
    d = _local()
    tgt = Path(path).expanduser().resolve()
    d["recent_libraries"] = [r for r in d.get("recent_libraries", []) if Path(r).resolve() != tgt]
    LOCAL_SETTINGS.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")


def library_info(path: str | Path) -> dict:
    """What's in a folder, judged without loading it: is it a KiLO library, its name, rough size."""
    import re
    p = Path(path).expanduser()
    info = {"path": str(p), "exists": p.is_dir(), "valid": False, "name": None, "parts": 0,
            "symbol_libs": 0, "footprints": 0, "has_config": False, "git": False, "current": False,
            "problem": None}
    if not p.is_dir():
        info["problem"] = "Folder not found."
        return info
    p = p.resolve()
    info["path"] = str(p)
    info["current"] = p == LIB_DIR.resolve() if LIB_DIR.exists() else False
    info["git"] = (p / ".git").exists()
    if not (p / "symbols").is_dir():
        info["problem"] = "No symbols/ folder here, so this isn't a parts library KiLO can open."
        return info
    info["valid"] = True
    yml = p / "kpl.yaml"
    info["has_config"] = yml.exists()
    if yml.exists():
        try:
            info["name"] = ((yaml.safe_load(yml.read_text(encoding="utf-8")) or {}).get("library") or {}).get("name")
        except Exception:  # noqa: BLE001 - a broken kpl.yaml still counts as a library
            pass
    top = re.compile(r'^\t\(symbol "[A-Z]+-\d+"', re.M)  # parts are named by IPN; power/generic symbols aren't
    for f in (p / "symbols").glob("*.kicad_sym"):
        info["symbol_libs"] += 1
        try:
            info["parts"] += len(top.findall(f.read_text(encoding="utf-8")))
        except OSError:
            pass
    info["footprints"] = sum(1 for _ in (p / "footprints").glob("*.pretty/*.kicad_mod"))
    return info


LIB_DIR = _find_library()
CACHE_DIR = Path(os.environ.get("KPL_CACHE_DIR", REPO_ROOT / ".cache"))
FRONTEND_DIST = REPO_ROOT / "app" / "frontend" / "dist"
PROJECTS_ROOT = Path(os.environ.get("KPL_PROJECTS_ROOT", REPO_ROOT.parent))

SYMBOLS_DIR = LIB_DIR / "symbols"
FOOTPRINTS_DIR = LIB_DIR / "footprints"


def _lib_meta(root: Path) -> dict:
    """The `library:` section of a library's kpl.yaml (name, env_var), without the rest of the config."""
    try:
        d = yaml.safe_load((root / "kpl.yaml").read_text(encoding="utf-8")) or {}
        return d.get("library") or {}
    except (OSError, yaml.YAMLError):
        return {}


# A library names its own KiCad libraries: name "KPL" -> KPL_Resistors, ${KPL_LIB_DIR}, KPL.3dshapes, KPL_Ignore.
# (Those names end up in every schematic that uses the parts, so they're fixed when the library is created.)
_META = _lib_meta(LIB_DIR)
LIB_NAME = str(_META.get("name") or "KPL")
LIB_PREFIX = LIB_NAME + "_"
ENV_VAR = str(_META.get("env_var") or f"{LIB_NAME}_LIB_DIR")
MODELS_DIR = LIB_DIR / "3dmodels" / f"{LIB_NAME}.3dshapes"
BLOCKS_DIR = LIB_DIR / "blocks"
MODEL_PREFIX = "${" + ENV_VAR + "}/3dmodels/" + f"{LIB_NAME}.3dshapes/"
IGNORE_FIELD = f"{LIB_NAME}_Ignore"


def known_env_vars() -> set[str]:
    """Path variables KiLO may have written into KiCad: this library's and recently used ones'.
    KiCad entries using any of them are KiLO's (so switching libraries replaces them, not stacks them)."""
    out = {ENV_VAR, "KPL_LIB_DIR"}
    for r in _local().get("recent_libraries", []):
        m = _lib_meta(Path(r))
        out.add(str(m.get("env_var") or f"{m.get('name') or 'KPL'}_LIB_DIR"))
    return out


def _find_kicad_home() -> Path | None:
    cands = []
    if os.environ.get("KICAD_HOME"):
        cands.append(Path(os.environ["KICAD_HOME"]))
    la = os.environ.get("LOCALAPPDATA")
    for ver in ("10.0", "9.0"):
        if la:
            cands.append(Path(la) / "Programs" / "KiCad" / ver)
        cands.append(Path("C:/Program Files/KiCad") / ver)
    cands += [Path("/usr"), Path("/Applications/KiCad/KiCad.app/Contents")]
    for c in cands:
        if (c / "bin" / "kicad-cli.exe").exists() or (c / "bin" / "kicad-cli").exists():
            return c
    return None


@lru_cache
def kicad_home() -> Path | None:
    return _find_kicad_home()


@lru_cache
def kicad_cli() -> str | None:
    h = kicad_home()
    if h:
        for n in ("kicad-cli.exe", "kicad-cli"):
            if (h / "bin" / n).exists():
                return str(h / "bin" / n)
        mac = h / "MacOS" / "kicad-cli"
        if mac.exists():
            return str(mac)
    return shutil.which("kicad-cli")


@lru_cache
def kicad_share() -> Path | None:
    h = kicad_home()
    for c in ([h / "share" / "kicad", h / "SharedSupport"] if h else []):
        if c.exists():
            return c
    p = Path("/usr/share/kicad")
    return p if p.exists() else None


def kicad_version() -> str:
    h = kicad_home()
    return h.name if h and h.name[:1].isdigit() else "10.0"


def kicad_config_dir(version: str | None = None) -> Path:
    version = version or kicad_version()
    if os.name == "nt":
        return Path(os.environ["APPDATA"]) / "kicad" / version
    if os.uname().sysname == "Darwin":
        return Path.home() / "Library" / "Preferences" / "kicad" / version
    return Path.home() / ".config" / "kicad" / version


def stock_env() -> dict[str, str]:
    """Env vars KiCad uses for stock content, so we can resolve paths."""
    share = kicad_share()
    if not share:
        return {}
    out = {}
    for v in ("10", "9", "8", "7", "6", ""):
        out[f"KICAD{v}_3DMODEL_DIR"] = str(share / "3dmodels")
        out[f"KICAD{v}_FOOTPRINT_DIR"] = str(share / "footprints")
        out[f"KICAD{v}_SYMBOL_DIR"] = str(share / "symbols")
    out["KISYS3DMOD"] = str(share / "3dmodels")
    return out


@lru_cache
def load_config() -> dict:
    # a library without its own kpl.yaml (or none at all, e.g. the app's unit tests) uses the template
    # sections a library's kpl.yaml leaves out also come from the template
    with open(Path(__file__).with_name("default_kpl.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    path = LIB_DIR / "kpl.yaml"
    if path.exists():
        own = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for k, v in own.items():
            cfg[k] = {**cfg[k], **v} if isinstance(v, dict) and isinstance(cfg.get(k), dict) else v
    return cfg


def categories() -> list[dict]:
    return load_config()["categories"]


def category_by_prefix(prefix: str) -> dict | None:
    return next((c for c in categories() if c["prefix"] == prefix), None)


def field_schema() -> list[dict]:
    return load_config()["fields"]


def generic_libs() -> set[str]:
    return set(load_config().get("generic_libs", []))


def expand_vars(path: str, extra: dict[str, str] | None = None) -> str:
    env = {ENV_VAR: str(LIB_DIR).replace("\\", "/")}
    env.update(stock_env())
    if extra:
        env.update(extra)
    out = path
    for k, v in env.items():
        out = out.replace("${" + k + "}", v).replace("$(" + k + ")", v)
    return out


USER_ENV = "Windows user environment variable"


def secret(name: str) -> str:
    """API credential lookup: environment variable (for scripts / CI, and overrides) -> saved in KiLO."""
    return secret_with_source(name)[0]


def secret_with_source(name: str) -> tuple[str, str]:
    """(value, where it came from) - the source is shown in Settings, never the value.

    Environment variables win, so scripts and CI can override. A Windows user variable is labelled as
    such (Settings can move it into KiLO), and one set after KiLO started is still found."""
    v = os.environ.get(name)
    if v:
        return v, USER_ENV if user_env_get(name) == v else "environment variable"
    from . import keystore
    if name in keystore.ALLOWED:
        v = keystore.get(name)
        if v:
            return v, "saved in KiLO (Windows Credential Manager)" if os.name == "nt" else "saved in KiLO (system keychain)"
    v = user_env_get(name)
    if v:
        return v, USER_ENV
    return "", ""


def user_env_get(name: str) -> str:
    """A variable from the Windows user environment (HKCU\\Environment), '' if unset or not on Windows."""
    if os.name != "nt":
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def user_env_delete(name: str) -> None:
    """Remove a Windows user environment variable, here and for programs started from now on."""
    import ctypes
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.DeleteValue(k, name)
    os.environ.pop(name, None)
    # tell Explorer etc. the environment changed (WM_SETTINGCHANGE, "Environment"), as System settings does
    try:
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)
    except Exception:  # noqa: BLE001
        pass
