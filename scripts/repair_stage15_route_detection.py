"""Correct Stage 15's route-presence inspection without changing older stages.

Run from D:\\LocalCodingAI:
.\\backend\\.venv\\Scripts\\python.exe .\\scripts\\repair_stage15_route_detection.py
"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "backend" / "app" / "release" / "service.py"
OLD = '    paths = {getattr(item, "path", "") for item in app.routes}'
NEW = '''    # OpenAPI is the authoritative public API route inventory; combine it with
    # the router entries in case a route is intentionally omitted from OpenAPI.
    # This is a presence check only, not a functional or security certification.
    paths: set[str] = set()
    try:
        documented = app.openapi().get("paths", {})
        if isinstance(documented, dict):
            paths.update(path for path in documented if isinstance(path, str))
    except (AttributeError, TypeError, ValueError):
        pass
    paths.update(
        getattr(route, "path")
        for route in getattr(app, "routes", ())
        if isinstance(getattr(route, "path", None), str)
    )'''


def apply(root: Path = ROOT) -> Path | None:
    path = root / "backend" / "app" / "release" / "service.py"
    if not path.is_file() or path.is_symlink():
        raise RuntimeError(f"Stage 15 service.py missing or unsafe: {path}")
    source = path.read_text(encoding="utf-8-sig")
    if NEW in source:
        print("Stage 15 route detection fix already applied; no changes made.")
        return None
    if source.count(OLD) != 1 or source.count("def _route_status(app)") != 1:
        raise RuntimeError("Unexpected service.py version; stopped without changing anything.")
    updated = source.replace(OLD, NEW, 1)
    compile(updated, str(path), "exec")
    backup_dir = root / "data" / "backups" / "stage15"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / ("service_routes_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".py.bak")
    shutil.copy2(path, backup)
    fd, tmp = tempfile.mkstemp(prefix=".stage15-routes-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("Stage 15 route detector updated. Backup:", backup)
    return backup


if __name__ == "__main__":
    apply()
