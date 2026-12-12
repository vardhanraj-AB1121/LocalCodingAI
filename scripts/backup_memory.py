"""Make a consistent SQLite backup even when the database uses WAL mode."""
from datetime import datetime
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "sqlite" / "localcodingai.db"
DEST_DIR = ROOT / "data" / "backups"


def main() -> int:
    if not SOURCE.is_file():
        print(f"Database not found: {SOURCE}")
        return 1
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    destination = DEST_DIR / f"localcodingai_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(str(SOURCE)) as src:
        with sqlite3.connect(str(destination)) as dst:
            src.backup(dst)
    print(f"Backup created: {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
