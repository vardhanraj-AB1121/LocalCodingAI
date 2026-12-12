"""Register Stage 11, backing up main.py; safe to run repeatedly."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "builder" / "routes.py"
ANCHOR_IMPORT = "from app.autopilot.routes import router as autopilot_router"
ANCHOR_MOUNT = "app.include_router(autopilot_router)"
NEW_IMPORT = "from app.builder.routes import router as builder_router"
NEW_MOUNT = "app.include_router(builder_router)"


def install():
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract the Stage 11 ZIP into D:\\LocalCodingAI. No files changed.")
    original = MAIN.read_text(encoding="utf-8")
    if NEW_IMPORT in original and NEW_MOUNT in original:
        print("Stage 11 is already registered. No changes made.")
        return
    if (NEW_IMPORT in original) != (NEW_MOUNT in original):
        sys.exit("ERROR: Partial Stage 11 registration detected. No files changed.")
    if original.count(ANCHOR_IMPORT) != 1 or original.count(ANCHOR_MOUNT) != 1:
        sys.exit("ERROR: Stage 9 router anchors missing or duplicated. No files changed.")
    revised = original.replace(ANCHOR_IMPORT, ANCHOR_IMPORT + "\n" + NEW_IMPORT, 1)
    revised = revised.replace(ANCHOR_MOUNT, ANCHOR_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(revised, str(MAIN), "exec")
    folder = ROOT / "data" / "backups" / "stage11"
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temporary = tempfile.mkstemp(dir=MAIN.parent, prefix="stage11-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(revised)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, MAIN)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Stage 11 multi-file builder router registered successfully.")
    print("main.py backup:", backup)
    print("Stages 1–10 source files were not replaced.")


if __name__ == "__main__":
    install()
