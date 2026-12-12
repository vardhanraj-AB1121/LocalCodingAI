"""Stage 13 SQLite persistence; independent of older stage databases.

One snapshot per project, append-only path change events, and user-editable notes.
No code contents, Ollama responses, prompts, or secrets are stored here.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "project_context.db"
_LOCK = RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=15000")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS snapshots (
          project TEXT PRIMARY KEY, revision INTEGER NOT NULL, indexed_at TEXT NOT NULL,
          partial INTEGER NOT NULL, files_json TEXT NOT NULL, symbols_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS changes (
          id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
          revision INTEGER NOT NULL, at TEXT NOT NULL, path TEXT NOT NULL,
          kind TEXT NOT NULL, old_sha TEXT, new_sha TEXT
        );
        CREATE INDEX IF NOT EXISTS changes_project_idx ON changes(project, id DESC);
        CREATE TABLE IF NOT EXISTS notes (
          id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
          kind TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS notes_project_idx ON notes(project, id DESC);
    """)
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def snapshot(project: str) -> dict | None:
    with _LOCK, connect() as db:
        row = db.execute("SELECT * FROM snapshots WHERE project = ?", (project,)).fetchone()
    if row is None:
        return None
    return {"project": row["project"], "revision": row["revision"],
            "indexed_at": row["indexed_at"], "partial": bool(row["partial"]),
            "files": json.loads(row["files_json"]), "symbols": json.loads(row["symbols_json"])}


def save_snapshot(project: str, files: list[dict], symbols: list[dict], partial: bool) -> dict:
    """Atomic revision update and change audit. If current scan is partial, never infer removals."""
    with _LOCK, connect() as db:
        prior = db.execute("SELECT revision, files_json, partial FROM snapshots WHERE project=?", (project,)).fetchone()
        revision = (prior["revision"] + 1) if prior else 1
        previous = {item["path"]: item["sha256"] for item in json.loads(prior["files_json"])} if prior else {}
        latest = {item["path"]: item["sha256"] for item in files}
        events: list[tuple[str, str, str | None, str | None]] = []
        for path, sha in latest.items():
            before = previous.get(path)
            if before != sha:
                events.append((path, "added" if before is None else "modified", before, sha))
        if not partial:
            for path, sha in previous.items():
                if path not in latest:
                    events.append((path, "removed", sha, None))
        elif prior:
            # Keep previously known files to avoid false deletions when scan budget is exhausted.
            known = {item["path"]: item for item in json.loads(prior["files_json"])}
            known.update({item["path"]: item for item in files})
            files = sorted(known.values(), key=lambda row: row["path"])
        timestamp = now()
        db.execute("""INSERT INTO snapshots(project,revision,indexed_at,partial,files_json,symbols_json)
                      VALUES(?,?,?,?,?,?) ON CONFLICT(project) DO UPDATE SET
                      revision=excluded.revision,indexed_at=excluded.indexed_at,
                      partial=excluded.partial,files_json=excluded.files_json,symbols_json=excluded.symbols_json""",
                   (project, revision, timestamp, int(partial), json.dumps(files), json.dumps(symbols)))
        db.executemany("""INSERT INTO changes(project,revision,at,path,kind,old_sha,new_sha)
                        VALUES(?,?,?,?,?,?,?)""",
                       ((project, revision, timestamp, *event) for event in events))
    return {"project": project, "revision": revision, "indexed_at": timestamp,
            "partial": partial, "files": len(files), "symbols": len(symbols),
            "changes": len(events), "added": sum(e[1] == "added" for e in events),
            "modified": sum(e[1] == "modified" for e in events),
            "removed": sum(e[1] == "removed" for e in events)}


def changes(project: str, limit: int = 60) -> list[dict]:
    with _LOCK, connect() as db:
        rows = db.execute("""SELECT id,revision,at,path,kind FROM changes WHERE project=?
                             ORDER BY id DESC LIMIT ?""", (project, min(limit, 100))).fetchall()
    return [dict(row) for row in rows]


def list_notes(project: str) -> list[dict]:
    with _LOCK, connect() as db:
        rows = db.execute("""SELECT * FROM notes WHERE project=? ORDER BY id DESC LIMIT 100""",
                          (project,)).fetchall()
    return [dict(row) for row in rows]


def insert_note(project: str, kind: str, title: str, content: str) -> dict:
    timestamp = now()
    with _LOCK, connect() as db:
        count = db.execute("SELECT count(*) FROM notes WHERE project=?", (project,)).fetchone()[0]
        if count >= 100:
            raise ValueError("100 notes per project limit reached; remove obsolete notes first")
        cur = db.execute("""INSERT INTO notes(project,kind,title,content,created_at,updated_at)
                            VALUES(?,?,?,?,?,?)""", (project, kind, title, content, timestamp, timestamp))
        note_id = cur.lastrowid
    return {"id": note_id, "project": project, "kind": kind, "title": title,
            "content": content, "created_at": timestamp, "updated_at": timestamp}


def remove_note(project: str, note_id: int) -> bool:
    with _LOCK, connect() as db:
        cur = db.execute("DELETE FROM notes WHERE project=? AND id=?", (project, note_id))
        return cur.rowcount == 1
