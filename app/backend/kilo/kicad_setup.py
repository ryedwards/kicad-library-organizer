"""Connect KiLO to KiCad: env var + global library tables (+ optional library-only mode).

Every change is preceded by a timestamped backup of the touched files in
<kicad config>/kilo-backups/, and is reversible (disconnect / restore).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import config
from .kicad.sexpr import Doc, dumps

TABLES = {
    "sym": ("sym-lib-table", "sym_lib_table"),
    "fp": ("fp-lib-table", "fp_lib_table"),
    "block": ("design-block-lib-table", "design_block_lib_table"),
}
STOCK_NAMES = {"KiCad"}  # KiCad 10 nests stock libs in a "Table" entry with this nickname


BACKUP_DIRS = ("kilo-backups", "kpl-backups")  # new backups go in the first; older ones are still listed

def kicad_running() -> bool:
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
        else:
            out = subprocess.run(["ps", "-A"], capture_output=True, text=True, timeout=10).stdout.lower()
    except Exception:  # noqa: BLE001
        return False
    return any(n in out for n in ("kicad.exe", "eeschema.exe", "pcbnew.exe", "kicad-cli") if n != "kicad-cli")


def config_dirs() -> list[Path]:
    base = config.kicad_config_dir().parent
    return sorted([p for p in base.glob("[0-9]*.[0-9]*") if p.is_dir()], reverse=True)


def _entries(doc: Doc) -> list:
    return list(doc.top.children("lib"))


def _entry_info(n) -> dict:
    get = lambda k: (n.child(k).arg(0, "") if n.child(k) else "")
    return {"name": get("name"), "type": get("type"), "uri": get("uri"),
            "disabled": n.child("disabled") is not None or "disabled" in n.atoms()}


def _env_var_of(root: Path) -> str:
    """The path variable a library uses (its kpl.yaml), not necessarily the running one's: switching libraries
    connects KiCad to the new one from the old process."""
    if Path(root).resolve() == config.LIB_DIR.resolve():
        return config.ENV_VAR
    m = config._lib_meta(Path(root))
    return str(m.get("env_var") or f"{m.get('name') or 'KPL'}_LIB_DIR")


def kpl_libs(lib_root: Path | None = None) -> dict[str, list[tuple[str, str]]]:
    root = lib_root or config.LIB_DIR
    var = "${" + _env_var_of(root) + "}"
    out = {"sym": [], "fp": [], "block": []}
    for f in sorted((root / "symbols").glob("*.kicad_sym")):
        out["sym"].append((f.stem, f"{var}/symbols/{f.name}"))
    for d in sorted((root / "footprints").glob("*.pretty")):
        out["fp"].append((d.stem, f"{var}/footprints/{d.name}"))
    for d in sorted((root / "blocks").glob("*.kicad_blocks")):
        out["block"].append((d.stem, f"{var}/blocks/{d.name}"))
    return out


def status(cfg_dir: Path | None = None) -> dict:
    cfg_dir = Path(cfg_dir or config.kicad_config_dir())
    res = {"config_dir": str(cfg_dir), "exists": cfg_dir.exists(), "kicad_running": kicad_running(),
           "env_var": None, "env_name": config.ENV_VAR, "env_ok": False, "tables": {}, "backups": []}
    common = cfg_dir / "kicad_common.json"
    if common.exists():
        d = json.loads(common.read_text(encoding="utf-8"))
        val = ((d.get("environment") or {}).get("vars") or {}).get(config.ENV_VAR)
        res["env_var"] = val
        res["env_ok"] = bool(val) and Path(val).resolve() == config.LIB_DIR.resolve()
    want = kpl_libs()
    for key, (fname, _) in TABLES.items():
        f = cfg_dir / fname
        info = {"exists": f.exists(), "kpl": [], "missing": [], "stock": [], "other": []}
        if f.exists():
            ents = [_entry_info(n) for n in _entries(Doc.load(f))]
            names = {e["name"] for e in ents}
            info["kpl"] = [e["name"] for e in ents if _ours(e)]
            info["stock"] = [e for e in ents if e["name"] in STOCK_NAMES or "${KICAD" in e["uri"]]
            info["other"] = [e["name"] for e in ents if not _ours(e) and e not in info["stock"]]
            info["missing"] = [n for n, _ in want[key] if n not in names]
        res["tables"][key] = info
    sym = res["tables"].get("sym", {})
    res["connected"] = res["env_ok"] and bool(sym.get("kpl")) and not any(t["missing"] for t in res["tables"].values())
    res["kpl_only"] = all(all(e["disabled"] for e in t.get("stock", [])) for t in res["tables"].values())
    res["backups"] = sorted({p.name for d in BACKUP_DIRS for p in ((cfg_dir / d).iterdir() if (cfg_dir / d).is_dir() else [])},
                            reverse=True)[:20]
    return res


def backup(cfg_dir: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = cfg_dir / BACKUP_DIRS[0] / stamp
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("kicad_common.json", *[t[0] for t in TABLES.values()]):
        if (cfg_dir / f).exists():
            shutil.copy2(cfg_dir / f, dst / f)
    return dst


def _set_env(cfg_dir: Path, value: str | None, var: str | None = None) -> None:
    var = var or config.ENV_VAR
    common = cfg_dir / "kicad_common.json"
    d = json.loads(common.read_text(encoding="utf-8")) if common.exists() else {}
    env = d.setdefault("environment", {})
    vars_ = env.get("vars") or {}
    if value is None:
        vars_.pop(var, None)
    else:
        vars_[var] = value
    env["vars"] = vars_
    common.write_text(json.dumps(d, indent=2), encoding="utf-8")


def _ours(e: dict) -> bool:
    """A library-table entry that points into the parts library (its path uses the library's env var)."""
    return any("${" + v + "}" in (e.get("uri") or "") for v in config.known_env_vars())


def _write_table(cfg_dir: Path, key: str, libs: list[tuple[str, str]], kpl_only: bool | None) -> None:
    fname, head = TABLES[key]
    f = cfg_dir / fname
    if not f.exists():
        f.write_text(f"({head}\n\t(version 7)\n)\n", encoding="utf-8")
    doc = Doc.load(f)
    for n in _entries(doc):
        if _ours(_entry_info(n)):
            doc.delete(n)
    doc.commit()
    if kpl_only is not None:
        for n in _entries(doc):
            e = _entry_info(n)
            if e["name"] in STOCK_NAMES or "${KICAD" in e["uri"]:
                dis = n.child("disabled")
                if kpl_only and dis is None and "disabled" not in n.atoms():
                    doc._edits.append((n.end - 1, n.end - 1, " (disabled)"))
                elif not kpl_only and dis is not None:
                    s0 = dis.start
                    while s0 > 0 and doc.text[s0 - 1] in " \t\r\n":
                        s0 -= 1
                    doc._edits.append((s0, dis.end, ""))
        doc.commit()
    for name, uri in libs:
        lib_name = config.load_config().get("library", {}).get("name") or "Library"
        descr = f"{lib_name} - " + name.removeprefix(f"{lib_name}_").replace("_", " ")
        doc.insert_before_close(doc.top, dumps(["lib", ["name", name], ["type", "KiCad"], ["uri", uri],
                                                ["options", ""], ["descr", descr]]).replace("\n\t", " ").replace("\n)", ")"))
    doc.save(f)


def connect(cfg_dir: Path | None = None, kpl_only: bool | None = False, lib_root: Path | None = None) -> dict:
    """Point KiCad at a KiLO library (default: the current one).  kpl_only=None keeps the stock libs as they are."""
    cfg_dir = Path(cfg_dir or config.kicad_config_dir())
    if not cfg_dir.exists():
        raise FileNotFoundError(f"KiCad config dir not found: {cfg_dir} (run KiCad once first)")
    root = Path(lib_root or config.LIB_DIR).resolve()
    b = backup(cfg_dir)
    _set_env(cfg_dir, str(root).replace("\\", "/"), _env_var_of(root))
    want = kpl_libs(root)
    for key in TABLES:
        _write_table(cfg_dir, key, want[key], kpl_only)
    if lib_root is not None and root != config.LIB_DIR.resolve():
        return {"backup": str(b)}  # status() judges against the running library, which is about to change
    return {"backup": str(b), **status(cfg_dir)}


def sync(cfg_dir: Path | None = None) -> dict | None:
    """Re-write KiLO entries (e.g. after a new category lib was created) if connected."""
    cfg_dir = Path(cfg_dir or config.kicad_config_dir())
    st = status(cfg_dir)
    if not st["env_ok"]:
        return None
    want = kpl_libs()
    if not any(t["missing"] for t in st["tables"].values()):
        return st
    backup(cfg_dir)
    for key in TABLES:
        _write_table(cfg_dir, key, want[key], None)
    return status(cfg_dir)


def disconnect(cfg_dir: Path | None = None) -> dict:
    cfg_dir = Path(cfg_dir or config.kicad_config_dir())
    b = backup(cfg_dir)
    for key in TABLES:
        _write_table(cfg_dir, key, [], False)
    _set_env(cfg_dir, None)
    return {"backup": str(b), **status(cfg_dir)}


def restore(name: str, cfg_dir: Path | None = None) -> dict:
    cfg_dir = Path(cfg_dir or config.kicad_config_dir())
    src = next((cfg_dir / d / name for d in BACKUP_DIRS if (cfg_dir / d / name).is_dir()), cfg_dir / BACKUP_DIRS[0] / name)
    if not src.is_dir():
        raise FileNotFoundError(name)
    backup(cfg_dir)
    for f in src.iterdir():
        shutil.copy2(f, cfg_dir / f.name)
    return status(cfg_dir)
