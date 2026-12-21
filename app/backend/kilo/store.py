"""Local SQLite store (gitignored): supplier cache, import inbox, settings."""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from . import config

_local = threading.local()


def db() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(config.CACHE_DIR / "kilo.db", timeout=30)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS kv (ns TEXT, k TEXT, v TEXT, ts REAL, PRIMARY KEY (ns, k))")
        c.execute("CREATE TABLE IF NOT EXISTS inbox (id TEXT PRIMARY KEY, data TEXT, status TEXT, ts REAL)")
        c.commit()
        _local.conn = c
    return c


def get(ns: str, k: str, ttl: float | None = None):
    row = db().execute("SELECT v, ts FROM kv WHERE ns=? AND k=?", (ns, k)).fetchone()
    if not row:
        return None
    if ttl is not None and time.time() - row[1] > ttl:
        return None
    return json.loads(row[0])


def put(ns: str, k: str, v) -> None:
    db().execute("INSERT OR REPLACE INTO kv VALUES (?,?,?,?)", (ns, k, json.dumps(v), time.time()))
    db().commit()


def delete_ns(ns: str) -> None:
    db().execute("DELETE FROM kv WHERE ns=?", (ns,))
    db().commit()


def inbox_put(id_: str, data: dict, status: str = "new") -> None:
    db().execute("INSERT OR REPLACE INTO inbox VALUES (?,?,?,?)", (id_, json.dumps(data), status, time.time()))
    db().commit()


def inbox_list(status: str | None = None) -> list[dict]:
    q = "SELECT id, data, status FROM inbox" + (" WHERE status=?" if status else "") + " ORDER BY id"
    rows = db().execute(q, (status,) if status else ()).fetchall()
    return [{"id": r[0], **json.loads(r[1]), "status": r[2]} for r in rows]


def inbox_get(id_: str) -> dict | None:
    r = db().execute("SELECT id, data, status FROM inbox WHERE id=?", (id_,)).fetchone()
    return {"id": r[0], **json.loads(r[1]), "status": r[2]} if r else None


def inbox_set_status(id_: str, status: str) -> None:
    db().execute("UPDATE inbox SET status=? WHERE id=?", (status, id_))
    db().commit()


def inbox_clear() -> None:
    db().execute("DELETE FROM inbox")
    db().commit()
