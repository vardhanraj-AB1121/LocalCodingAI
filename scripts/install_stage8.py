"""Idempotent Stage 8 router registration; backs up original main.py.

This script will not alter Stages 1–7 apart from one import and include_router.
"""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "agents" / "routes.py"
PREV_IMPORT = "from app.sandbox.routes import router as sandbox_router"
PREV_MOUNT = "app.include_router(sandbox_router)"
IMPORT = "from app.agents.routes import router as agent_router"
MOUNT = "app.include_router(agent_router)"


def install():
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract the Stage 8 ZIP into D:\\LocalCodingAI first; nothing changed.")
    original = MAIN.read_text(encoding="utf-8")
    if IMPORT in original and MOUNT in original:
        print("Stage 8 already registered; no changes made.")
        return
    if (IMPORT in original) != (MOUNT in original):
        sys.exit("ERROR: Partial Stage 8 router registration; nothing changed.")
    if original.count(PREV_IMPORT) != 1 or original.count(PREV_MOUNT) != 1:
        sys.exit("ERROR: Stage 7 router anchors missing; nothing changed.")
    updated = original.replace(PREV_IMPORT, PREV_IMPORT + "\n" + IMPORT, 1)
    updated = updated.replace(PREV_MOUNT, PREV_MOUNT + "\n" + MOUNT, 1)
    compile(updated, str(MAIN), "exec")
    backups = ROOT / "data" / "backups" / "stage8"
    backups.mkdir(parents=True, exist_ok=True)
    backup = backups / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temp = tempfile.mkstemp(prefix="stage8-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Stage 8 engineering-agent router registered successfully.")
    print("main.py backup:", backup)
    print("Other files from Stages 1-7 were not modified.")


if __name__ == "__main__":
    install()
