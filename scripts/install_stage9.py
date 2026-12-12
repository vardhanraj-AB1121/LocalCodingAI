"""Idempotently register Stage 9 without replacing existing Stage 1-8 files."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "autopilot" / "routes.py"
PRIOR_IMPORT = "from app.agents.routes import router as agent_router"
PRIOR_MOUNT = "app.include_router(agent_router)"
NEW_IMPORT = "from app.autopilot.routes import router as autopilot_router"
NEW_MOUNT = "app.include_router(autopilot_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract the Stage 9 ZIP into D:\\LocalCodingAI first. Nothing changed.")
    original = MAIN.read_text(encoding="utf-8")
    if NEW_IMPORT in original and NEW_MOUNT in original:
        print("Stage 9 already registered; no changes made.")
        return
    if (NEW_IMPORT in original) != (NEW_MOUNT in original):
        sys.exit("ERROR: Partial Stage 9 router registration; nothing changed.")
    if original.count(PRIOR_IMPORT) != 1 or original.count(PRIOR_MOUNT) != 1:
        sys.exit("ERROR: Stage 8 router anchors missing or duplicated; nothing changed.")
    revised = original.replace(PRIOR_IMPORT, PRIOR_IMPORT + "\n" + NEW_IMPORT, 1)
    revised = revised.replace(PRIOR_MOUNT, PRIOR_MOUNT + "\n" + NEW_MOUNT, 1)
    compile(revised, str(MAIN), "exec")
    backup_dir = ROOT / "data" / "backups" / "stage9"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temporary = tempfile.mkstemp(prefix="stage9-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(revised)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, MAIN)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Stage 9 autopilot router registered successfully.")
    print("Backup:", backup)
    print("Other Stage 1-8 files were not modified.")


if __name__ == "__main__":
    install()
