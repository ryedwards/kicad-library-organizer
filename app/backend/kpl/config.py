"""Paths and settings."""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(os.environ.get("KPL_REPO", Path(__file__).resolve().parents[3]))
LOCAL_SETTINGS = REPO_ROOT / "kpl.local.json"      # gitignored, per machine
DEFAULT_LIBRARY = "kpl-budget-library"


def _find_library() -> Path:
    """The part library is its own (private) git repo.  Where it is, first match wins:
    KPL_LIBRARY env var -> kpl.local.json {"library": ...} -> ../kpl-budget-library next to the app."""
    v = os.environ.get("KPL_LIBRARY") or os.environ.get("KPL_LIB_DIR_OVERRIDE")
    if v:
        return Path(v)
    if LOCAL_SETTINGS.exists():
        try:
            import json
            lib = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8")).get("library")
            if lib:
                return Path(lib) if Path(lib).is_absolute() else (REPO_ROOT / lib).resolve()
        except ValueError:
            pass
    return REPO_ROOT.parent / DEFAULT_LIBRARY


def set_library(path: str | Path) -> Path:
    """Remember the library location for this machine (takes effect on restart)."""
    import json
    p = Path(path).expanduser().resolve()
    d = {}
    if LOCAL_SETTINGS.exists():
        try:
            d = json.loads(LOCAL_SETTINGS.read_text(encoding="utf-8"))
        except ValueError:
            d = {}
    d["library"] = str(p)
    LOCAL_SETTINGS.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return p


LIB_DIR = _find_library()
CACHE_DIR = Path(os.environ.get("KPL_CACHE_DIR", REPO_ROOT / ".cache"))
FRONTEND_DIST = REPO_ROOT / "app" / "frontend" / "dist"
PROJECTS_ROOT = Path(os.environ.get("KPL_PROJECTS_ROOT", REPO_ROOT.parent))

SYMBOLS_DIR = LIB_DIR / "symbols"
FOOTPRINTS_DIR = LIB_DIR / "footprints"
MODELS_DIR = LIB_DIR / "3dmodels" / "KPL.3dshapes"
BLOCKS_DIR = LIB_DIR / "blocks"
ENV_VAR = "KPL_LIB_DIR"
MODEL_PREFIX = "${KPL_LIB_DIR}/3dmodels/KPL.3dshapes/"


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
    path = LIB_DIR / "kpl.yaml"
    with open(path if path.exists() else Path(__file__).with_name("default_kpl.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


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


def secret(name: str) -> str:
    """API credential lookup: process env -> repo .env -> Windows user env (registry)."""
    return secret_with_source(name)[0]


def secret_with_source(name: str) -> tuple[str, str]:
    """(value, where it came from) - the source is shown in Settings, never the value."""
    v = os.environ.get(name)
    if v:
        return v, "process environment"
    envf = REPO_ROOT / ".env"
    if envf.exists():
        for line in envf.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, val = line.partition("=")
                if k.strip() == name:
                    return val.strip().strip('"').strip("'"), ".env in repo root"
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                return str(winreg.QueryValueEx(k, name)[0]), "Windows user environment"
        except OSError:
            pass
    return "", ""
