"""Audit Stage 9 autopilot outcomes from its existing SQLite database (read-only).

Only aggregate counts and durations are emitted. Never exports task prompts,
project source, approval fingerprints, file diffs or API tokens.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from datetime import datetime
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT / "data" / "sqlite" / "autopilot_runs.db"


def summarize_runs(records: list[dict]) -> dict:
    states = Counter(str(r.get("status") or "unknown") for r in records)
    finished = sum(states[s] for s in ("verified", "needs_review", "cancelled"))
    verified = states["verified"]
    durations = []
    edit_count = 0
    for run in records:
        if isinstance(run.get("applied_bytes"), int):
            edit_count += int(run["applied_bytes"])
        try:
            start = datetime.fromisoformat(run["created_at"])
            end = datetime.fromisoformat(run["updated_at"])
            if start.tzinfo and end.tzinfo and end >= start and run.get("status") in {"verified", "needs_review", "cancelled"}:
                durations.append((end - start).total_seconds())
        except (KeyError, TypeError, ValueError):
            pass
    return {
        "total_runs": len(records),
        "status_counts": dict(sorted(states.items())),
        "finished_runs": finished,
        "verified_runs": verified,
        "observed_verification_rate": round(verified / finished, 4) if finished else None,
        "mean_finished_duration_seconds": round(sum(durations) / len(durations), 2) if durations else None,
        "total_applied_bytes": edit_count,
        "note": "Stage 9 verification means a selected Docker preset passed, not proof that a complete application works."
    }


def load_runs(path: Path = DEFAULT_DB) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"Stage 9 database not found: {path}")
    # Read-only mode; this never creates or alters the database.
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        rows = db.execute("SELECT payload FROM autopilot_runs ORDER BY updated_at DESC").fetchall()
    records = []
    for (raw,) in rows:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            records.append(parsed)
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    try:
        result = summarize_runs(load_runs(args.database))
    except (FileNotFoundError, sqlite3.DatabaseError, ValueError) as exc:
        print(f"Cannot read Stage 9 history: {exc}")
        return 2
    print(json.dumps(result, indent=2))
    if args.save:
        path = PROJECT / "stage10" / "results" / "autopilot_audit.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("Saved:", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
