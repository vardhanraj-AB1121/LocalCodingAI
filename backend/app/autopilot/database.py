"""Stage 9 data is stored separately from Stage 3 and Stage 8 databases."""
from __future__ import annotations
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "autopilot_runs.db"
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
    db.execute("""CREATE TABLE IF NOT EXISTS autopilot_runs (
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


def save(run: dict) -> dict:
    run["updated_at"] = now()
    with _LOCK, connect() as db:
        db.execute("""INSERT INTO autopilot_runs (id, project, status, updated_at, payload)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET project=excluded.project,
              status=excluded.status, updated_at=excluded.updated_at,
              payload=excluded.payload""",
            (run["id"], run["project"], run["status"], run["updated_at"],
             json.dumps(run, ensure_ascii=False)))
    return run


def get(run_id: str) -> dict:
    if not _ID.fullmatch(run_id):
        raise ValueError("Invalid run ID")
    with connect() as db:
        row = db.execute("SELECT payload FROM autopilot_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise LookupError("Autopilot run not found")
    return json.loads(row["payload"])


def list_runs() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM autopilot_runs ORDER BY updated_at DESC LIMIT 40").fetchall()
    return [{key: r[key] for key in ("id", "project", "instruction", "status", "updated_at")}
            for r in (json.loads(row["payload"]) for row in rows)]
