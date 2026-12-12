"""Separate SQLite database; no migration of existing stages."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "selfrepair_runs.db"
_LOCK = RLock()
_ID = re.compile(r"^[a-f0-9]{32}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=15000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("""CREATE TABLE IF NOT EXISTS selfrepair_runs (
        id TEXT PRIMARY KEY, project TEXT NOT NULL, status TEXT NOT NULL,
        updated_at TEXT NOT NULL, payload TEXT NOT NULL)""")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save(run: dict) -> dict:
    run["updated_at"] = now()
    with _LOCK, connect() as db:
        db.execute("""INSERT INTO selfrepair_runs (id,project,status,updated_at,payload)
            VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            project=excluded.project,status=excluded.status,
            updated_at=excluded.updated_at,payload=excluded.payload""",
            (run["id"], run["project"], run["status"], run["updated_at"],
             json.dumps(run, ensure_ascii=False)))
    return run


def get(run_id: str) -> dict:
    if not _ID.fullmatch(run_id):
        raise ValueError("Invalid repair run ID")
    with connect() as db:
        row = db.execute("SELECT payload FROM selfrepair_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise LookupError("Repair run not found")
    return json.loads(row["payload"])


def list_runs() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM selfrepair_runs ORDER BY updated_at DESC LIMIT 35").fetchall()
    return [{key: run.get(key) for key in ("id", "project", "status", "instruction", "updated_at")}
            for run in (json.loads(row["payload"]) for row in rows)]
