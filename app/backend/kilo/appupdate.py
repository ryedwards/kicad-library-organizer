"""Is there a newer KiLO? The app is a git clone, so updating is a fast-forward pull of its own repo
(plus `uv sync` when its dependencies changed), then a restart.

Checks are cached for a few hours, so opening Settings doesn't hit GitHub every time.
"""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from . import config

CHECK_EVERY = 6 * 3600
SYNC_ON_RELAUNCH = False   # set by apply() when packages changed: the restart runs `uv sync` first
_NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
_last: dict = {}


def version() -> str:
    import tomllib
    try:
        with open(config.REPO_ROOT / "app" / "backend" / "pyproject.toml", "rb") as f:
            return tomllib.load(f)["project"]["version"]
    except (OSError, KeyError, ValueError):
        return "?"


def _git(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=config.REPO_ROOT, capture_output=True, text=True, timeout=timeout,
                          env={**__import__("os").environ, "GIT_TERMINAL_PROMPT": "0"}, **_NO_WINDOW)


def status(refresh: bool = False) -> dict:
    """{version, commit, branch, behind, ahead, dirty, changes: [subjects], can_update, problem}."""
    global _last
    if _last and not refresh and time.time() - _last.get("checked", 0) < CHECK_EVERY:
        return _last
    out = {"version": version(), "commit": "", "branch": "", "behind": 0, "ahead": 0, "dirty": False,
           "changes": [], "can_update": False, "problem": None, "checked": time.time()}
    if not shutil.which("git") or not (config.REPO_ROOT / ".git").exists():
        out["problem"] = "This copy of KiLO isn't a git clone, so it can't update itself. Download the new version instead."
        _last = out
        return out
    out["commit"] = _git("rev-parse", "--short", "HEAD").stdout.strip()
    out["branch"] = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not _git("rev-parse", "--abbrev-ref", "@{u}").stdout.strip():
        out["problem"] = f"Branch {out['branch']} doesn't track a remote branch, so there's nothing to update from."
        _last = out
        return out
    try:
        f = _git("fetch", "--quiet", timeout=120)
    except subprocess.TimeoutExpired:
        f = None
    if not f or f.returncode:
        out["problem"] = "Couldn't reach GitHub to check for updates" + (f": {f.stderr.strip().splitlines()[-1]}"
                                                                          if f and f.stderr.strip() else ".")
    counts = _git("rev-list", "--left-right", "--count", "HEAD...@{u}").stdout.split()
    if len(counts) == 2:
        out["ahead"], out["behind"] = int(counts[0]), int(counts[1])
    if out["behind"]:
        out["changes"] = _git("log", "--format=%s", "-n", "15", "HEAD..@{u}").stdout.strip().splitlines()
    out["dirty"] = bool(_git("status", "--porcelain", "--untracked-files=no").stdout.strip())
    out["can_update"] = out["behind"] > 0 and not out["dirty"]
    if out["behind"] and out["dirty"]:
        out["problem"] = "KiLO's own files have local changes, so it won't update over them. Commit or undo them first."
    _last = out
    return out


def apply() -> dict:
    """Fast-forward to the latest version. The caller restarts KiLO afterwards."""
    st = status(refresh=True)
    if not st["can_update"]:
        raise ValueError(st["problem"] or "KiLO is up to date.")
    before = _git("rev-parse", "HEAD").stdout.strip()
    r = _git("pull", "--ff-only", "--quiet", timeout=300)
    if r.returncode:
        raise RuntimeError("git pull failed: " + ((r.stderr or r.stdout).strip().splitlines() or ["?"])[-1])
    changed = _git("diff", "--name-only", before, "HEAD").stdout.split()
    # new packages can't be installed while this Python runs (Windows locks its files): the restart does it
    deps = any(Path(c).name in ("pyproject.toml", "uv.lock") for c in changed)
    global _last, SYNC_ON_RELAUNCH
    SYNC_ON_RELAUNCH = deps
    _last = {}
    return {"from": before[:7], "to": _git("rev-parse", "--short", "HEAD").stdout.strip(), "files": len(changed),
            "packages_changed": deps}
