"""Safely back up Stage 8 and Stage 9 SQLite task databases (including WAL data)."""
from datetime import datetime
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    ROOT / "data" / "sqlite" / "agent_tasks.db",
    ROOT / "data" / "sqlite" / "autopilot_runs.db",
]


def main():
    destination = ROOT / "data" / "backups" / "stage9"
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for source in SOURCES:
        if not source.is_file():
            print("Skipped (not created yet):", source)
            continue
        target = destination / f"{source.stem}_{stamp}.db"
        with sqlite3.connect(source) as from_db, sqlite3.connect(target) as to_db:
            from_db.backup(to_db)
        print("Backed up:", target)


if __name__ == "__main__":
    main()
