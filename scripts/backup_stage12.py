"""Online backup of Stage 12 task history (does not touch other databases)."""
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "sqlite" / "selfrepair_runs.db"
TARGET = ROOT / "data" / "backups" / "stage12"


def main():
    if not SOURCE.is_file():
        print("No Stage 12 database exists yet; nothing to back up.")
        return
    TARGET.mkdir(parents=True, exist_ok=True)
    path = TARGET / f"selfrepair_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    with sqlite3.connect(SOURCE) as origin, sqlite3.connect(path) as backup:
        origin.backup(backup)
    print("Stage 12 history backed up:", path)
    print("File replacement backups remain in data\\file_backups")


if __name__ == "__main__":
    main()
