"""Back up the separate Stage 11 SQLite database consistently (including WAL)."""
from pathlib import Path
import sqlite3
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "sqlite" / "builder_runs.db"
DEST = ROOT / "data" / "backups" / "stage11"


def main():
    if not SOURCE.is_file():
        print("No Stage 11 database exists yet. Create a builder run first.")
        return
    DEST.mkdir(parents=True, exist_ok=True)
    output = DEST / f"builder_runs_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    with sqlite3.connect(SOURCE) as source, sqlite3.connect(output) as target:
        source.backup(target)
    print("Stage 11 backup:", output)


if __name__ == "__main__":
    main()
