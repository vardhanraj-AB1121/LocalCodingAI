"""Add Stage 7 router to main.py, preserving and backing up Stages 1-6.

No existing source is included in the Stage 7 archive. This installer is
idempotent and aborts without changes if the Stage 6 anchors are missing.
"""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "sandbox" / "routes.py"
OLD_IMPORT = "from app.terminal.routes import router as terminal_router"
OLD_MOUNT = "app.include_router(terminal_router)"
NEW_IMPORT = "from app.sandbox.routes import router as sandbox_router"
NEW_MOUNT = "app.include_router(sandbox_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract Stage 7 into D:\\LocalCodingAI first. Nothing changed.")
    source = MAIN.read_text(encoding="utf-8")
    if NEW_IMPORT in source and NEW_MOUNT in source:
        print("Stage 7 already registered; no changes made.")
        return
    if (NEW_IMPORT in source) != (NEW_MOUNT in source):
        sys.exit("ERROR: Stage 7 was partially registered. main.py unchanged.")
    if source.count(OLD_IMPORT) != 1 or source.count(OLD_MOUNT) != 1:
        sys.exit("ERROR: Stage 6 router anchors not found. main.py unchanged.")
    updated = source.replace(OLD_IMPORT, OLD_IMPORT + "\n" + NEW_IMPORT, 1)
    updated = updated.replace(OLD_MOUNT, OLD_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(updated, str(MAIN), "exec")
    destination = ROOT / "data" / "backups" / "stage7"
    destination.mkdir(parents=True, exist_ok=True)
    backup = destination / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temporary = tempfile.mkstemp(prefix="stage7-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as output:
            output.write(updated)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, MAIN)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Stage 7 sandbox router registered successfully.")
    print("Backup:", backup)
    print("Stages 1-6 preserved; only main.py router registration changed.")

if __name__ == "__main__":
    install()
