r"""Safely register Stage 15. Never overwrite any completed stage module.

Usage (PowerShell, from D:\\LocalCodingAI):
.\backend\.venv\Scripts\python.exe .\scripts\install_stage15.py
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
ROUTES = ROOT / "backend" / "app" / "release" / "routes.py"
OLD_IMPORT = "from app.modelperformance.routes import router as performance_router"
OLD_MOUNT = "app.include_router(performance_router)"
NEW_IMPORT = "from app.release.routes import router as release_router"
NEW_MOUNT = "app.include_router(release_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract Stage 15 ZIP into D:\\LocalCodingAI before running installer. No changes made.")
    if MAIN.is_symlink():
        sys.exit("ERROR: main.py is a symlink. No changes made.")
    original = MAIN.read_text(encoding="utf-8-sig")
    if original.count(NEW_IMPORT) == 1 and original.count(NEW_MOUNT) == 1:
        print("Stage 15 already installed. No changes made.")
        return
    if NEW_IMPORT in original or NEW_MOUNT in original:
        sys.exit("ERROR: Partial or duplicate Stage 15 registration. No changes made.")
    if original.count(OLD_IMPORT) != 1 or original.count(OLD_MOUNT) != 1:
        sys.exit("ERROR: Stage 14 router anchors not found exactly once. No changes made.")
    updated = original.replace(OLD_IMPORT, OLD_IMPORT + "\n" + NEW_IMPORT, 1)
    updated = updated.replace(OLD_MOUNT, OLD_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(updated, str(MAIN), "exec")
    backups = ROOT / "data" / "backups" / "stage15"
    backups.mkdir(parents=True, exist_ok=True)
    backup = backups / ("main_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".py.bak")
    shutil.copy2(MAIN, backup)
    fd, temporary = tempfile.mkstemp(prefix=".stage15-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, MAIN)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Stage 15 control router registered successfully.")
    print("Original main.py backed up at:", backup)
    print("Other stages were not modified.")


if __name__ == "__main__":
    install()
