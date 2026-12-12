"""JSON-backed file and symbol index. ChromaDB vectors are optional and separate."""
import json
import os
from pathlib import Path
from time import time
from .config import INDEX_ROOT, MAX_CHUNKS, project_path
from .scanner import scan_project, chunks_for
from .symbols import extract_symbols


def manifest_path(project: str) -> Path:
    project_path(project)  # validate first
    return INDEX_ROOT / f"{project}.json"


def load_manifest(project: str) -> dict:
    path = manifest_path(project)
    if not path.exists():
        raise ValueError("Repository not indexed yet. Click 'Index project' first.")
    return json.loads(path.read_text(encoding="utf-8"))


def index_project(project: str, semantic: bool = False) -> dict:
    files, meta = scan_project(project)
    chunks, symbols = [], []
    for file in files:
        symbols.extend(extract_symbols(file))
        if len(chunks) < MAX_CHUNKS:
            chunks.extend(chunks_for(file)[:MAX_CHUNKS - len(chunks)])
    manifest = {
        "project": project,
        "indexed_at": int(time()),
        "files": [{"path": f.path, "sha256": f.digest, "bytes": f.size} for f in files],
        "symbols": symbols,
        "chunks": chunks,
        "stats": {**meta, "files": len(files), "symbols": len(symbols),
                  "chunks": len(chunks), "truncated": meta["truncated"] or len(chunks) == MAX_CHUNKS},
        "semantic_ready": False,
    }
    INDEX_ROOT.mkdir(parents=True, exist_ok=True)
    path = manifest_path(project)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)
    if semantic and chunks:
        from .vectors import sync_vectors
        sync_vectors(project, chunks)
        manifest["semantic_ready"] = True
        temp.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)
    return {"project": project, **manifest["stats"], "semantic_ready": manifest["semantic_ready"]}
