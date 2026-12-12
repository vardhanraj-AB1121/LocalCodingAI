"""Separate Stage 8 SQLite tasks; no migration of existing conversation DB."""
from __future__ import annotations
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "agent_tasks.db"
_LOCK = RLock()
_ID = re.compile(r"^[a-f0-9]{32}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=15000")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS agent_tasks (
         id TEXT PRIMARY KEY, project TEXT NOT NULL, status TEXT NOT NULL,
         updated_at TEXT NOT NULL, payload TEXT NOT NULL)""")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def save(task: dict):
    task["updated_at"] = now()
    with _LOCK, connect() as db:
        db.execute("""INSERT INTO agent_tasks (id, project, status, updated_at, payload)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET project=excluded.project,
              status=excluded.status, updated_at=excluded.updated_at,
              payload=excluded.payload""",
            (task["id"], task["project"], task["status"], task["updated_at"],
             json.dumps(task, ensure_ascii=False)))


def get(task_id: str) -> dict:
    if not _ID.fullmatch(task_id):
        raise ValueError("Invalid task ID")
    with connect() as db:
        row = db.execute("SELECT payload FROM agent_tasks WHERE id=?", (task_id,)).fetchone()
    if row is None:
        raise LookupError("Task not found")
    return json.loads(row["payload"])


def list_tasks() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM agent_tasks ORDER BY updated_at DESC LIMIT 40").fetchall()
    return [{k: t[k] for k in ("id", "project", "instruction", "status", "updated_at")}
            for t in [json.loads(row["payload"]) for row in rows]]
