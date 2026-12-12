"""Human-approved, bounded text operations inside an authorized project folder.

Stage 5 never shells out, executes code, or follows symlinks/junctions. Preview
is mandatory before application; tokens expire and are single-use. The API is
intended for one person on localhost, not a hostile multi-user server.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from threading import RLock
import json
import os
import secrets
import tempfile
import time

from . import config as cfg
from .schemas import PreviewRequest


@dataclass(frozen=True)
class Pending:
    project: str
    relative: str
    operation: str
    new_content: bytes
    before_sha: str | None
    expires: float


_pending: dict[str, Pending] = {}
_lock = RLock()


def _digest(content: bytes) -> str:
    return sha256(content).hexdigest()


def _read_bytes(path: Path) -> bytes:
    if not path.is_file() or cfg.is_link(path):
        raise cfg.FileToolError("File not found", 404)
    size = path.stat().st_size
    if size > cfg.MAX_FILE_BYTES:
        raise cfg.FileToolError("File exceeds the 256 KB editor limit", 413)
    content = path.read_bytes()
    if len(content) > cfg.MAX_FILE_BYTES:
        raise cfg.FileToolError("File exceeds the 256 KB editor limit", 413)
    if b"\x00" in content:
        raise cfg.FileToolError("Binary content cannot be opened")
    try:
        content.decode("utf-8")
    except UnicodeError as exc:
        raise cfg.FileToolError("Only UTF-8 text files are supported") from exc
    return content


def list_projects() -> list[str]:
    if not cfg.WORKSPACES.exists():
        return []
    projects = []
    for path in cfg.WORKSPACES.iterdir():
        try:
            cfg.project_root(path.name)
            projects.append(path.name)
        except cfg.FileToolError:
            continue
    return sorted(projects, key=str.casefold)


def list_directory(project: str, relative: str = "") -> dict:
    root = cfg.project_root(project)
    folder = cfg.directory_path(project, relative)
    entries = []
    truncated = False
    for child in sorted(folder.iterdir(), key=lambda x: x.name.casefold()):
        if len(entries) >= cfg.MAX_ENTRIES:
            truncated = True
            break
        try:
            kind = "directory" if child.is_dir() else "file"
            cfg.safe_path(project, child.relative_to(root).as_posix(), directory=(kind == "directory"))
            if cfg.is_link(child):
                continue
            if kind == "file":
                if not child.is_file() or child.stat().st_size > cfg.MAX_FILE_BYTES:
                    continue
            entries.append({
                "name": child.name,
                "path": child.relative_to(root).as_posix(),
                "type": kind,
            })
        except (cfg.FileToolError, OSError, ValueError):
            continue
    return {"project": project, "directory": relative, "entries": entries, "truncated": truncated}


def read_file(project: str, relative: str) -> dict:
    path = cfg.safe_path(project, relative)
    content = _read_bytes(path)
    return {"project": project, "path": relative, "content": content.decode("utf-8"),
            "sha256": _digest(content), "bytes": len(content)}


def _diff(relative: str, before: bytes, after: bytes) -> str:
    left = before.decode("utf-8").splitlines(keepends=True)
    right = after.decode("utf-8").splitlines(keepends=True)
    lines = unified_diff(left, right, fromfile=f"before/{relative}", tofile=f"after/{relative}")
    text = "".join(lines)
    return text[:45_000] + ("\n... diff truncated ..." if len(text) > 45_000 else "")


def preview(request: PreviewRequest) -> dict:
    project, relative, op = request.project, request.path, request.operation
    folder_mode = op == "mkdir"
    path = cfg.safe_path(project, relative, directory=folder_mode)
    parent = path.parent
    if not parent.is_dir() or cfg.is_link(parent):
        raise cfg.FileToolError("Parent directory must already exist", 404)
    if request.content and op in {"delete", "mkdir"}:
        raise cfg.FileToolError("Delete and mkdir operations cannot include file content")

    new = request.content.encode("utf-8") if op in {"create", "replace"} else b""
    if len(new) > cfg.MAX_FILE_BYTES or b"\x00" in new:
        raise cfg.FileToolError("New file content exceeds limits or is binary", 413)
    before = b""
    before_sha = None
    if op in {"create", "mkdir"}:
        if path.exists() or cfg.is_link(path):
            raise cfg.FileToolError("Destination already exists", 409)
    else:
        before = _read_bytes(path)
        before_sha = _digest(before)
        if op == "replace" and before == new:
            raise cfg.FileToolError("No changes to preview")

    if op == "mkdir":
        difference = f"Create directory: {relative}/"
    else:
        difference = _diff(relative, before, new)
        if op == "create" and not new:
            difference = f"Create empty file: {relative}"

    with _lock:
        now = time.monotonic()
        for token, candidate in list(_pending.items()):
            if candidate.expires <= now:
                del _pending[token]
        if len(_pending) >= cfg.MAX_PENDING:
            raise cfg.FileToolError("Too many active previews. Retry in a few minutes", 429)
        token = secrets.token_urlsafe(32)
        _pending[token] = Pending(project, relative, op, new, before_sha,
                                  now + cfg.PREVIEW_TTL_SECONDS)

    return {
        "token": token, "project": project, "path": relative, "operation": op,
        "diff": difference, "expires_in_seconds": cfg.PREVIEW_TTL_SECONDS,
        "before_sha256": before_sha,
        "after_sha256": _digest(new) if op in {"create", "replace"} else None,
        "before_bytes": len(before), "after_bytes": len(new),
    }


def _backup(path: Path, item: Pending, data: bytes) -> Path:
    backup_folder = cfg.BACKUP_ROOT / item.project
    backup_folder.mkdir(parents=True, exist_ok=True)
    # Unique backup files. Metadata retains original path and original hash.
    identifier = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + "_" + secrets.token_hex(5)
    backup_path = backup_folder / (identifier + ".bak")
    meta_path = backup_folder / (identifier + ".json")
    with backup_path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    meta = {
        "project": item.project, "path": item.relative,
        "operation": item.operation, "sha256": _digest(data),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "backup_file": str(backup_path),
    }
    try:
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    except Exception:
        # A backup without metadata is still recoverable; never hide failures.
        raise
    return backup_path


def _atomic_replace(path: Path, content: bytes):
    fd, temp_name = tempfile.mkstemp(prefix=".localcodingai-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def apply(token: str) -> dict:
    with _lock:
        item = _pending.pop(token, None)
        if item is None:
            raise cfg.FileToolError("Preview missing or already used. Preview again", 404)
        if item.expires <= time.monotonic():
            raise cfg.FileToolError("Preview expired. Preview again", 410)

        # Validate every path again, including symlinks and parent existence.
        path = cfg.safe_path(item.project, item.relative, directory=item.operation == "mkdir")
        if not path.parent.is_dir() or cfg.is_link(path.parent):
            raise cfg.FileToolError("Parent directory is no longer available", 409)

        backup_path = None
        if item.operation in {"create", "mkdir"}:
            if path.exists() or cfg.is_link(path):
                raise cfg.FileToolError("Destination appeared after preview", 409)
            if item.operation == "mkdir":
                path.mkdir(exist_ok=False)
            else:
                # Exclusive creation prevents accidental overwrite.
                with path.open("xb") as handle:
                    handle.write(item.new_content)
                    handle.flush()
                    os.fsync(handle.fileno())
        else:
            try:
                original = _read_bytes(path)
            except cfg.FileToolError as exc:
                raise cfg.FileToolError("File changed or disappeared. Preview again", 409) from exc
            if _digest(original) != item.before_sha:
                raise cfg.FileToolError("File changed since preview. Nothing written", 409)
            backup_path = _backup(path, item, original)
            if item.operation == "replace":
                _atomic_replace(path, item.new_content)
            else:
                path.unlink()

    return {
        "status": "applied", "project": item.project, "path": item.relative,
        "operation": item.operation,
        "backup": str(backup_path) if backup_path else None,
        "message": "Operation completed. Re-index the project in Stage 4 to refresh search results.",
    }
