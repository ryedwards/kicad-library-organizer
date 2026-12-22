"""git + GitHub (gh CLI) operations for the part-library repo (its own repo, separate from the app)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import config
from .kicad.sexpr import Doc

ROOT = config.LIB_DIR


class GitError(RuntimeError):
    pass


def _run(args: list[str], check: bool = True, timeout: int = 120, input_: str | None = None) -> str:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout, input=input_,
                       encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if check and r.returncode != 0:
        raise GitError((r.stderr or r.stdout).strip()[:3000] or f"{args[0]} failed")
    return r.stdout


def git(*a, **kw) -> str:
    return _run(["git", *a], **kw)


def gh(*a, **kw) -> str:
    if not shutil.which("gh"):
        raise GitError("GitHub CLI (gh) not installed")
    return _run(["gh", *a], **kw)


def is_repo() -> bool:
    return (ROOT / ".git").exists()


def info() -> dict:
    if not is_repo():
        return {"repo": False}
    branch = git("rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    remote = git("remote", "get-url", "origin", check=False).strip()
    ahead = behind = 0
    up = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False).strip()
    if up and "fatal" not in up:
        cnt = git("rev-list", "--left-right", "--count", f"HEAD...{up}", check=False).split()
        if len(cnt) == 2:
            ahead, behind = int(cnt[0]), int(cnt[1])
    has_commits = bool(git("rev-parse", "--verify", "HEAD", check=False).strip())
    gh_user = ""
    if shutil.which("gh"):
        gh_user = _run(["gh", "api", "user", "--jq", ".login"], check=False, timeout=20).strip()
    return {"repo": True, "name": config.LIB_DIR.name, "branch": branch, "remote": remote, "upstream": up if "fatal" not in up else "",
            "ahead": ahead, "behind": behind, "has_commits": has_commits, "gh_user": gh_user,
            "branches": [b.strip("* ").strip() for b in git("branch", "--format=%(refname:short)", check=False).splitlines() if b.strip()]}


def _head_text(path: str) -> str | None:
    r = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def _symbols_of(text: str | None) -> dict[str, str]:
    if not text:
        return {}
    try:
        d = Doc(text)
    except ValueError:
        return {}
    return {n.arg(0): d.slice(n) for n in d.top.children("symbol")}


def status() -> dict:
    """Working-tree changes, plus per-part detail for symbol libraries."""
    if not is_repo():
        return {"files": [], "parts": []}
    out = git("status", "--porcelain=v1", "-uall")
    files = []
    parts = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        st, path = line[:2], line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ")[1]
        files.append({"status": st.strip() or st, "path": path})
        if path.endswith(".kicad_sym") and path.startswith("symbols/") and Path(path).stem not in config.generic_libs():
            old = _symbols_of(_head_text(path))
            cur_p = ROOT / path
            new = _symbols_of(cur_p.read_text(encoding="utf-8")) if cur_p.exists() else {}
            for n in sorted(set(old) | set(new)):
                if n not in old:
                    parts.append({"ipn": n, "change": "added", "lib": Path(path).stem})
                elif n not in new:
                    parts.append({"ipn": n, "change": "removed", "lib": Path(path).stem})
                elif old[n] != new[n]:
                    parts.append({"ipn": n, "change": "modified", "lib": Path(path).stem})
    return {"files": files, "parts": parts}


def changed_files(base: str) -> set[str]:
    r = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], cwd=ROOT, capture_output=True, text=True)
    return set(r.stdout.split()) if r.returncode == 0 else set()


def changed_parts(base: str) -> set[str]:
    """IPNs whose symbol differs from `base` (a git ref), or whose footprint / 3D model files changed."""
    from .library import get_library
    lib = get_library()
    out: set[str] = set()
    cache: dict[str, tuple[dict[str, str], dict[str, str]]] = {}
    for p in lib.parts():
        path = f"symbols/{p.lib}.kicad_sym"
        if path not in cache:
            r = subprocess.run(["git", "show", f"{base}:{path}"], cwd=ROOT, capture_output=True)
            before = _symbols_of(r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None)
            now = _symbols_of((ROOT / path).read_text(encoding="utf-8")) if (ROOT / path).exists() else {}
            cache[path] = (before, now)
        before, now = cache[path]
        if before.get(p.ipn, "").strip() != now.get(p.ipn, "").strip():
            out.add(p.ipn)
    files = changed_files(base)
    for p in lib.parts():
        if p.footprint_ref:
            fl, fn = p.footprint_ref.split(":", 1)
            if f"footprints/{fl}.pretty/{fn}.kicad_mod" in files:
                out.add(p.ipn)
        for m in p.models:
            if any(f.endswith("/" + m["file"]) for f in files if f.startswith("3dmodels/")):
                out.add(p.ipn)
    return out


def head_symbol_text(lib: str, ipn: str) -> str | None:
    return _symbols_of(_head_text(f"symbols/{lib}.kicad_sym")).get(ipn)


def diff(path: str | None = None) -> str:
    args = ["diff", "HEAD", "--stat"] if path is None else ["diff", "HEAD", "--", path]
    return git(*args, check=False)


def commit(message: str, paths: list[str] | None = None) -> str:
    if not message.strip():
        raise GitError("commit message required")
    git("add", "-A", *(paths or ["."]))
    git("commit", "-m", message)
    return git("log", "-1", "--format=%h %s").strip()


def log(n: int = 30) -> list[dict]:
    if not is_repo() or not git("rev-parse", "--verify", "HEAD", check=False).strip():
        return []
    out = git("log", f"-{n}", "--format=%h%x1f%an%x1f%ar%x1f%s")
    return [dict(zip(("hash", "author", "when", "subject"), l.split("\x1f"))) for l in out.splitlines()]


def pull() -> str:
    return git("pull", "--rebase", "--autostash", timeout=300)


def push() -> str:
    br = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    return _run(["git", "push", "-u", "origin", br], timeout=600)


def checkout(branch: str, create: bool = False) -> str:
    if not re.fullmatch(r"[\w./-]+", branch):
        raise GitError("invalid branch name")
    return git("checkout", *(["-b"] if create else []), branch)


def prs(state: str = "open") -> list[dict]:
    out = gh("pr", "list", "--state", state, "--json", "number,title,author,headRefName,baseRefName,url,state,updatedAt,isDraft")
    return json.loads(out or "[]")


def pr_create(title: str, body: str = "", base: str = "main") -> str:
    push()
    return gh("pr", "create", "--title", title, "--body", body or "Library update from KiLO", "--base", base).strip()


def pr_view(number: int) -> dict:
    out = gh("pr", "view", str(number), "--json", "number,title,body,author,files,url,state,reviews,commits,mergeable")
    return json.loads(out)


def pr_checkout(number: int) -> str:
    return gh("pr", "checkout", str(number))


def pr_merge(number: int, method: str = "squash") -> str:
    if method not in ("squash", "merge", "rebase"):
        raise GitError("bad merge method")
    return gh("pr", "merge", str(number), f"--{method}", "--delete-branch")


def create_remote(name: str, private: bool = True) -> str:
    if not re.fullmatch(r"[\w.-]+", name):
        raise GitError("invalid repo name")
    return gh("repo", "create", name, "--private" if private else "--public", "--source", ".", "--remote", "origin", "--push",
              timeout=600)


def invite(username: str, permission: str = "push") -> str:
    if not re.fullmatch(r"[A-Za-z0-9-]+", username):
        raise GitError("invalid GitHub username")
    remote = git("remote", "get-url", "origin").strip()
    m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", remote)
    if not m:
        raise GitError("origin is not a GitHub repo")
    owner, repo = m.group(1), m.group(2)
    gh("api", "-X", "PUT", f"repos/{owner}/{repo}/collaborators/{username}", "-f", f"permission={permission}")
    return f"Invited {username} to {owner}/{repo} ({permission})"
