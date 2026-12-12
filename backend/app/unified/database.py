"""Local, isolated SQLite storage for unified conversations and autonomous runs."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "unified_runs.db"
LOCK = RLock()
ID = re.compile(r"^[a-f0-9]{32}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=20000")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS conversations (
        id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL,
        updated TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, role TEXT NOT NULL,
        text TEXT NOT NULL, run_id TEXT, created TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_unified_messages ON messages(conversation_id, created);
    CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, project TEXT NOT NULL,
        status TEXT NOT NULL, updated TEXT NOT NULL, payload TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_unified_runs ON runs(conversation_id, updated);
    """)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def require_id(value: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise LookupError("Invalid identifier")
    return value


def new_conversation(project: str, title: str, id_: str) -> dict:
    with LOCK, connection() as db:
        db.execute("INSERT INTO conversations VALUES (?,?,?,?)", (id_, project, title[:100], now()))
    return get_conversation(id_)


def list_conversations() -> list[dict]:
    with connection() as db:
        rows = db.execute("SELECT * FROM conversations ORDER BY updated DESC LIMIT 75").fetchall()
    return [dict(row) for row in rows]


def get_conversation(id_: str) -> dict:
    with connection() as db:
        row = db.execute("SELECT * FROM conversations WHERE id=?", (require_id(id_),)).fetchone()
    if row is None:
        raise LookupError("Conversation not found")
    return dict(row)


def messages(id_: str) -> list[dict]:
    get_conversation(id_)
    with connection() as db:
        rows = db.execute("SELECT id,role,text,run_id,created FROM messages WHERE conversation_id=? ORDER BY created,id LIMIT 250", (id_,)).fetchall()
    return [dict(x) for x in rows]


def append_message(id_: str, message_id: str, role: str, text: str, run_id: str | None = None):
    if role not in ("user", "assistant"):
        raise ValueError("Invalid message role")
    with LOCK, connection() as db:
        db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?)", (message_id, require_id(id_), role, text[:16000], run_id, now()))
        db.execute("UPDATE conversations SET updated=? WHERE id=?", (now(), id_))
        if role == 'user':
            row = db.execute("SELECT title FROM conversations WHERE id=?", (id_,)).fetchone()
            if row and row['title'] == 'New conversation':
                db.execute("UPDATE conversations SET title=? WHERE id=?", (text[:85], id_))


def save_run(run: dict) -> None:
    run["updated"] = now()
    with LOCK, connection() as db:
        db.execute("""INSERT INTO runs VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        status=excluded.status,updated=excluded.updated,payload=excluded.payload""",
        (run["id"], run["conversation_id"], run["project"], run["status"], run["updated"], json.dumps(run, ensure_ascii=False)))
        db.execute("UPDATE conversations SET updated=? WHERE id=?", (run["updated"], run["conversation_id"]))


def get_run(id_: str) -> dict:
    with connection() as db:
        row = db.execute("SELECT payload FROM runs WHERE id=?", (require_id(id_),)).fetchone()
    if row is None:
        raise LookupError("Run not found")
    return json.loads(row["payload"])


def conversation_runs(id_: str) -> list[dict]:
    with connection() as db:
        rows = db.execute("SELECT payload FROM runs WHERE conversation_id=? ORDER BY updated DESC LIMIT 30", (require_id(id_),)).fetchall()
    return [json.loads(x["payload"]) for x in rows]
