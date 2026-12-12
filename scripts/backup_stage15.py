"""Opt-in, offline, consistent SQLite-only backup. No secrets, code or env files.

Run after stopping FastAPI and Next.js, from D:\\LocalCodingAI.
Does not modify source databases. Archives up to 40 databases / 200 MiB total.
"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAX_FILES = 40
MAX_BYTES = 200 * 1024 * 1024
EXTENSIONS = {".db", ".sqlite", ".sqlite3"}


def discover_databases(root: Path) -> list[Path]:
    folder = root / "data" / "sqlite"
    if not folder.is_dir() or folder.is_symlink():
        return []
    result: list[Path] = []
    for child in sorted(folder.rglob("*")):
        if child.is_symlink() or not child.is_file() or child.suffix.lower() not in EXTENSIONS:
            continue
        if any(parent.is_symlink() for parent in child.parents if parent != folder and folder in parent.parents):
            continue
        result.append(child)
        if len(result) > MAX_FILES:
            raise RuntimeError("More than 40 databases; review backup scope manually.")
    return result


def create_backup(root: Path = ROOT) -> Path:
    candidates = discover_databases(root)
    if not candidates:
        raise RuntimeError("No SQLite databases in data/sqlite; nothing to back up.")
    if sum(p.stat().st_size for p in candidates) > MAX_BYTES:
        raise RuntimeError("SQLite source files exceed 200 MiB; backup cancelled.")
    output = root / "data" / "backups" / "stage15"
    output.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        raise RuntimeError("Backup folder must not be a symlink.")
    name = "sqlite_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".zip"
    final_path = output / name
    fd, temp = tempfile.mkstemp(dir=output, prefix=".sqlite-stage15-", suffix=".zip")
    os.close(fd)
    records = []
    try:
        with tempfile.TemporaryDirectory(prefix="stage15-db-") as staging:
            with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=False) as archive:
                for idx, database in enumerate(candidates):
                    relative = database.relative_to(root / "data" / "sqlite").as_posix()
                    snapshot = Path(staging) / f"{idx}.db"
                    # SQLite's online-backup API gives a transactionally consistent snapshot.
                    source_uri = database.resolve().as_uri() + "?mode=ro"
                    # sqlite3.Connection's context manager commits/rolls back,
                    # but DOES NOT close the connection. On Windows this can lock
                    # the temporary .db file until garbage collection runs.
                    with closing(sqlite3.connect(source_uri, uri=True, timeout=4.0)) as src:
                        with closing(sqlite3.connect(snapshot, timeout=4.0)) as dest:
                            src.backup(dest, pages=64, sleep=0.04)
                    if snapshot.stat().st_size > MAX_BYTES:
                        raise RuntimeError("Backup snapshot exceeds size limit")
                    archive.write(snapshot, f"sqlite/{relative}")
                    records.append({"path": f"sqlite/{relative}", "bytes": snapshot.stat().st_size})
                archive.writestr("manifest.json", json.dumps({
                    "created_utc": datetime.now(timezone.utc).isoformat(),
                    "contents": records, "scope": "SQLite-only (no source code or env files)",
                }, indent=2))
        os.replace(temp, final_path)
        return final_path
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


if __name__ == "__main__":
    try:
        destination = create_backup()
        print("Local SQLite backup created:", destination)
        print("This archive contains database contents (potentially private data). Keep it private.")
    except (RuntimeError, OSError, sqlite3.Error, ValueError) as error:
        raise SystemExit(f"Backup failed safely: {error}") from error
