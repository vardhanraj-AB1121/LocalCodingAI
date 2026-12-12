"""Bounded, read-only text discovery. Never follows filesystem links."""
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
import os

from .config import (WORKSPACES, SKIP_DIRS, MAX_FILES, MAX_BYTES,
                     MAX_FILE_BYTES, allowed_file, is_link, project_path, valid_project_name)


@dataclass(frozen=True)
class SourceFile:
    path: str
    content: str
    digest: str
    size: int


def list_projects() -> list[str]:
    if not WORKSPACES.exists():
        return []
    return sorted(p.name for p in WORKSPACES.iterdir()
                  if p.is_dir() and not is_link(p) and valid_project_name(p.name))


def scan_project(project: str) -> tuple[list[SourceFile], dict]:
    root = project_path(project)
    files = []
    total = 0
    skipped = 0
    for current, dirs, names in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(d for d in dirs
                         if d.lower() not in SKIP_DIRS
                         and not d.startswith(".")
                         and not is_link(current_path / d))
        for name in sorted(names):
            path = current_path / name
            if not allowed_file(name) or is_link(path) or not path.is_file():
                skipped += 1
                continue
            if not path.resolve().is_relative_to(root):
                skipped += 1
                continue
            try:
                size = path.stat().st_size
                if size > MAX_FILE_BYTES or size == 0:
                    skipped += 1
                    continue
                if len(files) >= MAX_FILES or total + size > MAX_BYTES:
                    return files, {"truncated": True, "skipped": skipped, "bytes": total}
                data = path.read_bytes()
                if b"\x00" in data:
                    skipped += 1
                    continue
                content = data.decode("utf-8", errors="replace")
            except (OSError, UnicodeError):
                skipped += 1
                continue
            files.append(SourceFile(
                path.relative_to(root).as_posix(), content,
                sha256(data).hexdigest(), size,
            ))
            total += size
    return files, {"truncated": False, "skipped": skipped, "bytes": total}


def chunks_for(file: SourceFile) -> list[dict]:
    """Short, line-aware chunks fit all-minilm's limited input context."""
    lines = file.content.splitlines(keepends=True)
    chunks = []
    start = 0
    while start < len(lines):
        end = start
        size = 0
        while end < len(lines) and (size + len(lines[end]) <= 1050 or end == start):
            size += len(lines[end])
            end += 1
        snippet = "".join(lines[start:end])[:1200]
        if snippet.strip():
            identifier = sha256(f"{file.path}:{start}:{snippet}".encode()).hexdigest()[:32]
            chunks.append({"id": identifier, "path": file.path,
                           "start_line": start + 1, "end_line": end,
                           "content": snippet})
        if end == len(lines):
            break
        start = max(start + 1, end - 3)
    return chunks
