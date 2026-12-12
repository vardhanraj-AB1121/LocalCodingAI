"""Install the unified autonomous UI without overwriting earlier stage modules.

Run from D:\\LocalCodingAI with the backend Python. Creates timestamped backups
of the two edited entry points. Refuses unfamiliar or partial modifications.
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
ROUTE = ROOT / "backend" / "app" / "unified" / "routes.py"
PAGE = ROOT / "frontend" / "src" / "app" / "page.tsx"
COMPONENT = ROOT / "frontend" / "src" / "components" / "UnifiedWorkspace.tsx"
ANCHOR_IMPORT = "from app.release.routes import router as release_router"
ANCHOR_MOUNT = "app.include_router(release_router)"
NEW_IMPORT = "from app.unified.routes import router as unified_router"
NEW_MOUNT = "app.include_router(unified_router)"
NEW_PAGE = 'import UnifiedWorkspace from "@/components/UnifiedWorkspace";\n\nexport default function HomePage() {\n  return <UnifiedWorkspace />;\n}\n'


def atomic_write(path: Path, text: str):
    descriptor, temp_name = tempfile.mkstemp(prefix='.unified-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def install() -> None:
    for entry in (MAIN, ROUTE, PAGE, COMPONENT):
        if not entry.is_file() or entry.is_symlink():
            sys.exit(f'ERROR: Missing or linked file: {entry}. Extract ZIP into D:\\LocalCodingAI first. No changes made.')
    original = MAIN.read_text(encoding='utf-8-sig')
    page = PAGE.read_text(encoding='utf-8-sig')
    if original.count(NEW_IMPORT) == 1 and original.count(NEW_MOUNT) == 1 and page == NEW_PAGE:
        print('Unified Autonomous Mode already installed. Nothing changed.')
        return
    if NEW_IMPORT in original or NEW_MOUNT in original:
        sys.exit('ERROR: Partial or conflicting unified router installation. No changes made.')
    if original.count(ANCHOR_IMPORT) != 1 or original.count(ANCHOR_MOUNT) != 1:
        sys.exit('ERROR: Stage 15 registration anchor not found exactly once. No changes made.')
    if page != NEW_PAGE and ('ChatShell' not in page or 'HomePage' not in page):
        sys.exit('ERROR: Current home page differs from expected Stage 1–15 chat page. No changes made.')
    updated = original.replace(ANCHOR_IMPORT, ANCHOR_IMPORT + '\n' + NEW_IMPORT, 1)
    updated = updated.replace(ANCHOR_MOUNT, ANCHOR_MOUNT + '\n' + NEW_MOUNT, 1)
    compile(updated, str(MAIN), 'exec')
    backup_dir = ROOT / 'data' / 'backups' / 'unified'
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    main_backup = backup_dir / f'main_{stamp}.bak'
    page_backup = backup_dir / f'page_{stamp}.bak'
    shutil.copy2(MAIN, main_backup)
    shutil.copy2(PAGE, page_backup)
    atomic_write(MAIN, updated)
    atomic_write(PAGE, NEW_PAGE)
    print('Unified Autonomous Mode installed successfully.')
    print('API registration backup:', main_backup)
    print('Original home page backup:', page_backup)
    print('All earlier Stage 1–15 backend modules are unchanged.')
    print('Original ChatShell remains available at /legacy-chat.')


if __name__ == '__main__':
    install()
