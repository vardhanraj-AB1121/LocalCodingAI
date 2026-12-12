"""Local-only persistence of aggregated benchmark metrics (no prompts/responses)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "data" / "sqlite" / "model_performance.db"


@contextmanager
def _connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("""CREATE TABLE IF NOT EXISTS benchmarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL, model TEXT NOT NULL, profile TEXT NOT NULL,
            repeats INTEGER NOT NULL, results_json TEXT NOT NULL
        )""")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def save(result: dict) -> dict:
    summary = {key: result[key] for key in (
        "model", "profile", "repeats", "context_tokens", "max_output_tokens",
        "mean_wall_seconds", "mean_output_tokens_per_second",
        "mean_first_run_load_seconds", "output_tokens", "prompt_tokens",
        "gpu_before_mib", "gpu_after_mib",
    )}
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        cur = db.execute("INSERT INTO benchmarks (created_at, model, profile, repeats, results_json) VALUES (?,?,?,?,?)",
                         (created_at, result["model"], result["profile"], result["repeats"], json.dumps(summary)))
        db.execute("DELETE FROM benchmarks WHERE id NOT IN (SELECT id FROM benchmarks ORDER BY id DESC LIMIT 100)")
        result_id = int(cur.lastrowid)
    return {"id": result_id, "created_at": created_at, **summary}


def history(limit: int = 25) -> list[dict]:
    with _connect() as db:
        rows = db.execute("SELECT id, created_at, results_json FROM benchmarks ORDER BY id DESC LIMIT ?",
                          (max(1, min(limit, 100)),)).fetchall()
    out = []
    for row in rows:
        try:
            out.append({"id": row["id"], "created_at": row["created_at"], **json.loads(row["results_json"])})
        except (ValueError, TypeError):
            continue
    return out
