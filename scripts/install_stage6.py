"""Stage 6 additive installer: backups + minimal FastAPI router registration.

Does not replace existing Stage 1-5 code. Idempotent. Uses exact anchors so
an unexpected project layout fails safely without modifying main.py.
"""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "terminal" / "routes.py"
IMPORT_ANCHOR = "from app.filetools.routes import router as filetools_router"
MOUNT_ANCHOR = "app.include_router(filetools_router)"
IMPORT = "from app.terminal.routes import router as terminal_router"
MOUNT = "app.include_router(terminal_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Extract Stage 6 directly into your LocalCodingAI project first. Nothing changed.")
    original = MAIN.read_text(encoding="utf-8")
    if IMPORT in original and MOUNT in original:
        print("Stage 6 is already registered; main.py unchanged.")
        return
    if (IMPORT in original) != (MOUNT in original):
        sys.exit("ERROR: Partial Stage 6 registration detected; main.py unchanged.")
    if original.count(IMPORT_ANCHOR) != 1 or original.count(MOUNT_ANCHOR) != 1:
        sys.exit("ERROR: Stage 5 router anchors missing/ambiguous; main.py unchanged. Share main.py for a precise fix.")
    updated = original.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + "\n" + IMPORT, 1)
    updated = updated.replace(MOUNT_ANCHOR, MOUNT_ANCHOR + "\n" + MOUNT, 1)
    compile(updated, str(MAIN), "exec")

    backups = ROOT / "data" / "backups" / "stage6"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = backups / f"main_{stamp}.py.bak"
    shutil.copy2(MAIN, backup_path)

    fd, temp = tempfile.mkstemp(prefix="main-stage6-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

    print("Stage 6 terminal router registered successfully.")
    print("main.py backup:", backup_path)
    print("Stages 1-5 source files were not replaced.")


if __name__ == "__main__":
    install()
