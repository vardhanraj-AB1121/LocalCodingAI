"""Register Stage 12 safely and idempotently; only edits backend/app/main.py."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "selfrepair" / "routes.py"
ANCHOR_IMPORT = "from app.builder.routes import router as builder_router"
ANCHOR_MOUNT = "app.include_router(builder_router)"
NEW_IMPORT = "from app.selfrepair.routes import router as selfrepair_router"
NEW_MOUNT = "app.include_router(selfrepair_router)"


def install():
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract Stage 12 to D:\\LocalCodingAI first. No changes made.")
    original = MAIN.read_text(encoding="utf-8")
    if original.count(NEW_IMPORT) == 1 and original.count(NEW_MOUNT) == 1:
        print("Stage 12 already registered. No changes made.")
        return
    if NEW_IMPORT in original or NEW_MOUNT in original:
        sys.exit("ERROR: Partial Stage 12 registration; no changes made.")
    if original.count(ANCHOR_IMPORT) != 1 or original.count(ANCHOR_MOUNT) != 1:
        sys.exit("ERROR: Stage 11 router anchors missing or duplicated; no changes made.")
    updated = original.replace(ANCHOR_IMPORT, ANCHOR_IMPORT + "\n" + NEW_IMPORT, 1)
    updated = updated.replace(ANCHOR_MOUNT, ANCHOR_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(updated, str(MAIN), "exec")
    backup_dir = ROOT / "data" / "backups" / "stage12"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temp = tempfile.mkstemp(prefix="stage12-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as target:
            target.write(updated)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Stage 12 repair router registered successfully.")
    print("main.py backup:", backup)
    print("Stages 1-11 remain unchanged except for this router registration.")


if __name__ == "__main__":
    install()
