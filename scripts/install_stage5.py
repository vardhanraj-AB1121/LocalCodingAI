"""Stage 5 installer. Registers a router without replacing any Stage 1-4 files.

Run from any directory with Python 3.12. Keeps a dated backup of main.py.
"""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "backend" / "app" / "main.py"
ROUTES = ROOT / "backend" / "app" / "filetools" / "routes.py"
IMPORT_ANCHOR = "from app.repository.routes import router as repository_router"
MOUNT_ANCHOR = "app.include_router(repository_router)"
IMPORT = "from app.filetools.routes import router as filetools_router"
MOUNT = "app.include_router(filetools_router)"


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit("ERROR: Stage 5 files must be extracted into D:\\LocalCodingAI. Nothing changed.")
    source = MAIN.read_text(encoding="utf-8")
    if IMPORT in source and MOUNT in source:
        print("Stage 5 already registered; main.py unchanged.")
        return
    if (IMPORT in source) != (MOUNT in source):
        sys.exit("ERROR: Partial Stage 5 registration detected. main.py unchanged.")
    if IMPORT_ANCHOR not in source or MOUNT_ANCHOR not in source:
        sys.exit("ERROR: Stage 4 router anchors missing in main.py. Nothing changed. Share main.py for a safe custom fix.")

    updated = source.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + "\n" + IMPORT, 1)
    updated = updated.replace(MOUNT_ANCHOR, MOUNT_ANCHOR + "\n" + MOUNT, 1)
    compile(updated, str(MAIN), "exec")

    backup_folder = ROOT / "data" / "backups" / "stage5"
    backup_folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup = backup_folder / f"main_{stamp}.py.bak"
    shutil.copy2(MAIN, backup)

    fd, temp = tempfile.mkstemp(prefix="main-stage5-", suffix=".tmp", dir=MAIN.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Stage 5 router installed successfully.")
    print("main.py backup:", backup)
    print("Other existing Stage 1-4 files were not modified.")


if __name__ == "__main__":
    install()
