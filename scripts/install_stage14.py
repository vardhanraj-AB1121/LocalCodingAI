"""Idempotently register Stage 14 with main.py, preserving Stages 1–13.

Run: D:\\LocalCodingAI\\backend\\.venv\\Scripts\\python.exe D:\\LocalCodingAI\\scripts\\install_stage14.py
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "modelperformance" / "routes.py"
ANCHOR_IMPORT = "from app.projectcontext.routes import router as context_router"
ANCHOR_MOUNT = "app.include_router(context_router)"
NEW_IMPORT = "from app.modelperformance.routes import router as performance_router"
NEW_MOUNT = "app.include_router(performance_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract the ZIP into D:\\LocalCodingAI first. No changes made.")
    original = MAIN.read_text(encoding="utf-8-sig")
    if original.count(NEW_IMPORT) == 1 and original.count(NEW_MOUNT) == 1:
        print("Stage 14 already installed. No changes made.")
        return
    if NEW_IMPORT in original or NEW_MOUNT in original:
        sys.exit("ERROR: Partial/duplicate Stage 14 registration. No changes made; inspect main.py.")
    if original.count(ANCHOR_IMPORT) != 1 or original.count(ANCHOR_MOUNT) != 1:
        sys.exit("ERROR: Stage 13 registration anchors not found exactly once. No changes made.")
    updated = original.replace(ANCHOR_IMPORT, ANCHOR_IMPORT + "\n" + NEW_IMPORT, 1)
    updated = updated.replace(ANCHOR_MOUNT, ANCHOR_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(updated, str(MAIN), "exec")
    backups = ROOT / "data" / "backups" / "stage14"
    backups.mkdir(parents=True, exist_ok=True)
    backup = backups / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temp = tempfile.mkstemp(prefix="stage14-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Stage 14 performance router registered successfully.")
    print("Backup:", backup)
    print("Other stage modules were not modified.")


if __name__ == "__main__":
    install()
