"""Display SQLite table names and row counts without exposing conversation text."""
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "data" / "sqlite" / "localcodingai.db"
if not source.exists():
    raise SystemExit(f"Missing database: {source}. Start the FastAPI backend first.")
with sqlite3.connect(str(source)) as db:
    for name in ("conversations", "messages", "preferences", "project_notes"):
        count = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"{name}: {count}")
