"""Hybrid ranking over indexed code; optional rg and semantic vectors."""
import re
import shutil
import subprocess
from .indexer import load_manifest
from .config import project_path


def exact_matches(project: str, query: str, manifest: dict, max_hits: int = 10) -> list[dict]:
    """Use ripgrep only with allowlisted indexed filenames; never search secrets."""
    executable = shutil.which("rg")
    if not executable or len(query) < 2:
        return []
    files = [x["path"] for x in manifest["files"]]
    root = project_path(project)
    hits = []
    for offset in range(0, len(files), 80):
        batch = files[offset:offset + 80]
        try:
            result = subprocess.run(
                [executable, "--fixed-strings", "--ignore-case", "--line-number",
                 "--no-heading", "--max-count", "2", "--max-columns", "350",
                 "--", query, *["./" + x for x in batch]],
                cwd=str(root), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return hits
        # Output is path:line:text. Windows paths are relative with a ./ prefix.
        for line in result.stdout.splitlines():
            match = re.match(r"^(.+?):(\d+):(.*)$", line)
            if match:
                hits.append({"path": match.group(1).removeprefix("./").replace("\\", "/"),
                             "line": int(match.group(2)), "snippet": match.group(3)[:600],
                             "score": 10.0, "kind": "exact"})
                if len(hits) >= max_hits:
                    return hits
    return hits


def search_project(project: str, query: str, semantic: bool = False, limit: int = 8) -> dict:
    manifest = load_manifest(project)
    q = query.strip()[:250]
    if not q:
        raise ValueError("Search query cannot be empty.")
    terms = [x for x in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", q.lower())
             if len(x) > 2 and x not in {"the", "and", "for", "with", "that", "where", "how", "what", "does", "please", "show", "find", "file", "code"}][:10]
    items = exact_matches(project, q, manifest)

    def similar(term: str, body: str) -> bool:
        # Small prefix match helps align words such as authentication/authenticate.
        return term in body or (len(term) >= 7 and term[:7] in body)
    for entry in manifest["symbols"]:
        name, path = entry["name"].lower(), entry["path"].lower()
        matches = sum(similar(term, name) or similar(term, path) for term in terms)
        if matches:
            items.append({"path": entry["path"], "line": entry["line"],
                          "snippet": f"{entry['type']} {entry['name']}",
                          "score": 5.0 + matches * 2.0, "kind": "symbol"})
    for chunk in manifest["chunks"]:
        text, path = chunk["content"].lower(), chunk["path"].lower()
        matches = sum(similar(term, text) or similar(term, path) for term in terms)
        exact = q.lower() in text or q.lower() in path
        if matches or exact:
            score = (6.0 if exact else 0.0) + matches * 1.1
            items.append({"path": chunk["path"], "line": chunk["start_line"],
                          "snippet": chunk["content"][:850], "score": score,
                          "kind": "keyword"})
    warning = None
    if semantic and manifest["semantic_ready"]:
        try:
            from .vectors import semantic_search
            items.extend(semantic_search(project, q, 6))
        except (ValueError, RuntimeError, OSError) as exc:
            warning = f"Semantic search unavailable: {exc}; keyword results remain available."
    elif semantic:
        warning = "Semantic index not built; reindex with semantic enabled."
    # Preference for exact and symbol hits; avoid duplicates of the same line.
    ranked = sorted(items, key=lambda x: -x["score"])
    out, seen = [], set()
    for item in ranked:
        key = (item["path"], item["line"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= limit:
            break
    return {"project": project, "results": out, "warning": warning}
