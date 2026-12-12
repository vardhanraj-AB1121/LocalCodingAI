"""Idempotently register Stage 13 after Stage 12. Back up main.py atomically."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / 'backend' / 'app' / 'main.py'
ROUTES = ROOT / 'backend' / 'app' / 'projectcontext' / 'routes.py'
ANCHOR_IMPORT = 'from app.selfrepair.routes import router as selfrepair_router'
ANCHOR_MOUNT = 'app.include_router(selfrepair_router)'
NEW_IMPORT = 'from app.projectcontext.routes import router as context_router'
NEW_MOUNT = 'app.include_router(context_router)'


def install() -> None:
    if not MAIN.is_file() or not ROUTES.is_file():
        sys.exit('ERROR: Extract ZIP into D:\\LocalCodingAI first. No changes made.')
    original = MAIN.read_text(encoding='utf-8-sig')
    if original.count(NEW_IMPORT) == 1 and original.count(NEW_MOUNT) == 1:
        print('Stage 13 already registered. No changes made.')
        return
    if NEW_IMPORT in original or NEW_MOUNT in original:
        sys.exit('ERROR: Incomplete/duplicate Stage 13 registration; inspect main.py. No changes made.')
    if original.count(ANCHOR_IMPORT) != 1 or original.count(ANCHOR_MOUNT) != 1:
        sys.exit('ERROR: Stage 12 anchors missing/duplicated in main.py. No changes made.')
    revised = original.replace(ANCHOR_IMPORT, ANCHOR_IMPORT + '\n' + NEW_IMPORT, 1)
    revised = revised.replace(ANCHOR_MOUNT, ANCHOR_MOUNT + '\n' + NEW_MOUNT, 1)
    compile(revised, str(MAIN), 'exec')
    backup_dir = ROOT / 'data' / 'backups' / 'stage13'
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.py.bak"
    shutil.copy2(MAIN, backup)
    fd, temp = tempfile.mkstemp(prefix='stage13-', suffix='.tmp', dir=MAIN.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as handle:
            handle.write(revised)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, MAIN)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print('Stage 13 project context router registered successfully.')
    print('main.py backup:', backup)
    print('Stages 1–12 source files remain unchanged, apart from new router registration.')


if __name__ == '__main__':
    install()
