"""Start a new, empty KiLO library: the folder layout, kpl.yaml, git, and the library-rules check.

The library's name prefixes everything KiCad sees: name "ACME" makes ACME_Resistors, ACME_Capacitors...,
the ${ACME_LIB_DIR} path variable and 3dmodels/ACME.3dshapes. Those names are stored in every schematic
and board that uses the parts, so pick it once: short, uppercase, and different from your other libraries.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

NAME_RE = re.compile(r"[A-Z][A-Z0-9]{1,9}")
APP_REPO = "ryedwards/kicad-library-organizer"   # the library-rules check runs this app's `kilo lint`

# Common values that cover most digital boards. Every one is a JLC Basic part with KiCad's own
# symbol and IPC footprint, so the starter library carries no third-party CAD terms.
STARTER = [
    ("RES", "0402", ["0", "22", "100", "1k", "4.7k", "5.1k", "10k", "100k"]),
    ("CAP", "0402", ["100n", "1u"]),
    ("CAP", "0603", ["10u"]),
]

_NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def check_name(name: str) -> str:
    name = (name or "").strip().upper()
    if not NAME_RE.fullmatch(name):
        raise ValueError("The library name is its prefix in KiCad (ACME_Resistors…): 2–10 letters or digits, "
                         "starting with a letter, e.g. ACME.")
    return name


def _yaml(name: str, title: str) -> str:
    src = Path(__file__).with_name("default_kpl.yaml").read_text(encoding="utf-8")
    src = src.replace("KPL_", f"{name}_")
    src = re.sub(r"(?m)^  name: KPL$", f"  name: {name}", src)
    src = re.sub(r"(?m)^  env_var: KPL_LIB_DIR$", f"  env_var: {name}_LIB_DIR", src)
    src = re.sub(r"(?m)^  version: .*$", "  version: 0.1.0", src)
    head = (f"# {title}: a KiLO parts library (https://github.com/{APP_REPO})\n"
            f"# Every symbol in symbols/{name}_*.kicad_sym is an atomic part named by its IPN.\n")
    return head + "\n".join(src.splitlines()[2:]) + "\n"


def _readme(name: str, title: str) -> str:
    return f"""# {title}

A KiCad parts library managed with [KiLO](https://github.com/{APP_REPO}). Every part has one IPN
(e.g. `RES-00001`) that ties its symbol, footprint, 3D model, MPN and supplier part numbers together.

In KiCad the libraries are `{name}_Resistors`, `{name}_Capacitors` and so on, under the
`${{{name}_LIB_DIR}}` path variable. KiLO sets them up: open this folder in KiLO and click **Connect KiCad**.

## Adding parts

Add parts in KiLO (**New part**, **Passives**, **Import inbox**) and share them from **Git & sharing**.
If this repo has the **Library rules** check, a pull request can't merge while a part it adds breaks a rule
(missing footprint, 3D model or MPN, pins that don't match pads, a reused IPN…). The same rules run locally
with `kilo lint`.

## Layout

```
kpl.yaml        library name, categories, required fields
symbols/        {name}_<category>.kicad_sym; each symbol is one part, named by its IPN
footprints/     {name}_<category>.pretty
3dmodels/       {name}.3dshapes
blocks/         design blocks
merges.yaml     retired IPNs (merged or moved); never reused
```
"""


def _workflow(name: str) -> str:
    return f"""name: Library rules

# Pull requests into main: "Library rules" fails if a part the PR adds or changes breaks a rule, so it can be
# made a required check (Settings -> Rules). Pushes: a health report for the whole library, never blocking.
# The rules are KiLO's (`kilo lint`), checked out from its public repo.

on:
  pull_request:
    branches: [main]
  push:
    branches: ['**']
  workflow_dispatch:

jobs:
  rules:
    name: Library rules
    runs-on: ubuntu-latest
    env:
      KILO_LIBRARY: ${{{{ github.workspace }}}}
    steps:
      - uses: actions/checkout@v4
        with:
          lfs: true
          fetch-depth: 0
      - uses: actions/checkout@v4
        with:
          repository: {APP_REPO}
          path: .kilo-app
      - uses: astral-sh/setup-uv@v6
      - name: Install KiLO
        working-directory: .kilo-app/app/backend
        run: uv sync
      - name: Library rules for everything this PR adds or changes
        if: github.event_name == 'pull_request'
        working-directory: .kilo-app/app/backend
        run: uv run kilo lint --strict --github --changed-since origin/${{{{ github.base_ref }}}}
      - name: Whole-library health report (informational)
        if: github.event_name != 'pull_request'
        working-directory: .kilo-app/app/backend
        run: uv run kilo lint --github
"""


GITIGNORE = """# KiCad caches and per-user files
fp-info-cache
*.kicad_prl
*-backups/
# the KiLO app checked out by CI
.kilo-app/
.DS_Store
Thumbs.db
"""

GITATTR_TEXT = """*.kicad_sym text eol=lf
*.kicad_mod text eol=lf
*.kicad_sch text eol=lf
*.kicad_block text eol=lf
*.yaml text eol=lf
"""
GITATTR_LFS = """*.step filter=lfs diff=lfs merge=lfs -text
*.stp filter=lfs diff=lfs merge=lfs -text
*.wrl filter=lfs diff=lfs merge=lfs -text
*.pdf filter=lfs diff=lfs merge=lfs -text
"""


def _git(dest: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=dest, capture_output=True, text=True, timeout=120, **_NO_WINDOW)


def _has_lfs() -> bool:
    try:
        return subprocess.run(["git", "lfs", "version"], capture_output=True, timeout=10, **_NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _kilo(dest: Path, *args: str, timeout: int = 900) -> subprocess.CompletedProcess:
    """Run a kilo command against the new library (config is fixed per process, so in a child process)."""
    import sys
    env = {**os.environ, "KILO_LIBRARY": str(dest), "PYTHONIOENCODING": "utf-8"}
    env.pop("KPL_LIBRARY", None)
    return subprocess.run([sys.executable, "-m", "kilo", *args], cwd=Path(__file__).resolve().parents[1], env=env,
                          capture_output=True, text=True, timeout=timeout, **_NO_WINDOW)


def create(dest: str | Path, name: str, title: str = "", git: bool = True, ci: bool = True,
           starter: bool = False) -> dict:
    """Make a new library in `dest` (must be missing or empty). Returns what was done."""
    name = check_name(name)
    title = (title or "").strip() or f"{name} parts library"
    dest = Path(dest).expanduser()
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} isn't empty. Pick a new folder, or an empty one.")
    for d in ("symbols", "footprints", f"3dmodels/{name}.3dshapes", "blocks", "datasheets"):
        (dest / d).mkdir(parents=True, exist_ok=True)
    for d in ("footprints", f"3dmodels/{name}.3dshapes", "blocks", "datasheets"):
        (dest / d / ".gitkeep").touch()
    (dest / "kpl.yaml").write_text(_yaml(name, title), encoding="utf-8")
    (dest / "merges.yaml").write_text("# KiLO merge log, maintained by the app.\nretired: {}\ndistinct: []\n", encoding="utf-8")
    (dest / "README.md").write_text(_readme(name, title), encoding="utf-8")
    (dest / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    lfs = git and _has_lfs()
    (dest / ".gitattributes").write_text((GITATTR_LFS if lfs else "") + GITATTR_TEXT, encoding="utf-8")
    if ci:
        (dest / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (dest / ".github" / "workflows" / "library-rules.yml").write_text(_workflow(name), encoding="utf-8")
    out: dict = {"path": str(dest.resolve()), "name": name, "env_var": f"{name}_LIB_DIR", "lfs": lfs,
                 "power": False, "starter": None, "git": None}

    # power rails and flags from KiCad's own library (<name>_Power), so schematics need no stock symbols
    r = _kilo(dest, "seed", timeout=120)
    out["power"] = r.returncode == 0
    if starter:
        out["starter"] = add_starter(dest)

    if git and shutil.which("git"):
        r = _git(dest, "init", "-b", "main")
        if r.returncode:
            r = _git(dest, "init")
        if lfs:
            _git(dest, "lfs", "install", "--local")
        _git(dest, "add", "-A")
        c = _git(dest, "commit", "-m", f"New KiLO library: {title}")
        out["git"] = "committed" if c.returncode == 0 else (
            "initialized (not committed: set your git name and email, then commit)"
            if "user.email" in (c.stderr + c.stdout) or "identity" in (c.stderr + c.stdout) else
            f"initialized (commit failed: {(c.stderr or c.stdout).strip().splitlines()[-1:]})")
    return out


def add_starter(dest: str | Path) -> dict:
    """Common JLC Basic resistors and capacitors (KiCad symbols + footprints). Needs KiCad and the internet."""
    made, failed = 0, []
    for kind, pkg, values in STARTER:
        r = _kilo(Path(dest), "passives", kind, pkg, *values)
        if r.returncode:
            failed.append(f"{kind} {pkg}: {(r.stderr or r.stdout).strip().splitlines()[-1:] or ['failed']}")
        made += len(re.findall(r"(?m)^\s*created ", r.stdout))
    return {"created": made, "failed": failed}
