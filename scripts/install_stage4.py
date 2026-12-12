"""Safely register Stage 4 in an existing Stage 3 backend (idempotent)."""
from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
main = ROOT / "backend" / "app" / "main.py"
router = ROOT / "backend" / "app" / "repository" / "routes.py"
if not main.exists() or not router.exists():
    sys.exit("ERROR: Extract Stage 4 into D:\\LocalCodingAI first. Nothing changed.")

source = main.read_text(encoding="utf-8")
IMPORT_ANCHOR = "from app.memory.routes import router as memory_router"
MOUNT_ANCHOR = "app.include_router(memory_router)"
IMPORT = "from app.repository.routes import router as repository_router"
MOUNT = "app.include_router(repository_router)"

if IMPORT in source and MOUNT in source:
    print("Already installed; main.py was not modified.")
    sys.exit(0)

if IMPORT_ANCHOR not in source or MOUNT_ANCHOR not in source:
    sys.exit("ERROR: Stage 3 main.py differs from the expected structure. Nothing changed. Share main.py for a safe custom fix.")

# Refuse a partial/malformed previous edit. Never stack duplicate imports or registrations.
if (IMPORT in source) != (MOUNT in source):
    sys.exit("ERROR: Stage 4 main.py has a partial edit. Nothing changed; inspect the file.")

updated = source.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + "\n" + IMPORT, 1)
updated = updated.replace(MOUNT_ANCHOR, MOUNT_ANCHOR + "\n" + MOUNT, 1)
compile(updated, str(main), "exec")

backup_dir = ROOT / "data" / "backups" / "stage4"
backup_dir.mkdir(parents=True, exist_ok=True)
backup = backup_dir / f"main_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py.bak"
shutil.copy2(main, backup)
try:
    main.write_text(updated, encoding="utf-8")
except Exception:
    shutil.copy2(backup, main)
    raise

print("Stage 4 router installed. Previous main.py backup:")
print(backup)
print("No other existing application file was changed.")
