"""Stage 15 control center: read-only checks, never project edits or shell scripts.

Checks are evidence, not proofs of safety. In particular, runtime listen addresses,
Docker isolation, and generated-code correctness require separate human review.
This module reads no source-file content, environment secrets, or chat history.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

import httpx
from app.config import MODEL_NAME, OLLAMA_URL

ROOT = Path(__file__).resolve().parents[3]
FEATURES = (
    {"id": "chat", "title": "Chat and memory", "stage": "1–3", "ui": "/", "api": "/memory"},
    {"id": "repo", "title": "Repository intelligence", "stage": "4", "ui": "/repository", "api": "/repository"},
    {"id": "files", "title": "Safe file editing", "stage": "5", "ui": "/files", "api": "/files"},
    {"id": "terminal", "title": "Terminal commands", "stage": "6", "ui": "/terminal", "api": "/terminal"},
    {"id": "sandbox", "title": "Docker sandbox", "stage": "7", "ui": "/sandbox", "api": "/sandbox"},
    {"id": "agent", "title": "Engineering agent", "stage": "8", "ui": "/agent", "api": "/agent"},
    {"id": "autopilot", "title": "Bounded autopilot", "stage": "9", "ui": "/autopilot", "api": "/autopilot"},
    {"id": "builder", "title": "Multi-file builder", "stage": "11", "ui": "/builder", "api": "/builder"},
    {"id": "repair", "title": "Automatic self-repair", "stage": "12", "ui": "/repair", "api": "/repair"},
    {"id": "context", "title": "Persistent context", "stage": "13", "ui": "/context", "api": "/context"},
    {"id": "performance", "title": "GPU and Ollama performance", "stage": "14", "ui": "/performance", "api": "/performance"},
)


def local_http_url(value: str) -> bool:
    """Disallow network/cloud connections for this stage's fixed Ollama probe."""
    try:
        parsed = urlsplit(value.strip())
        return (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")
                and parsed.port is not None and parsed.username is None and parsed.password is None
                and not parsed.path.strip("/") and not parsed.query and not parsed.fragment)
    except (TypeError, ValueError, AttributeError):
        return False


def _route_status(app) -> list[dict]:
    # OpenAPI is the authoritative public API route inventory; combine it with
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
    )
    result = []
    for feature in FEATURES:
        prefix = feature["api"]
        registered = any(path == prefix or path.startswith(prefix + "/") for path in paths)
        result.append({**feature, "registered": registered})
    return result


def _status(key: str, label: str, state: str, description: str) -> dict:
    return {"id": key, "label": label, "status": state, "detail": description}


def _docker_status() -> dict:
    """Fixed, read-only Docker query. Never shell out via user-provided args."""
    try:
        completed = subprocess.run(
            ["docker", "info", "--format", "{{.OSType}}"],
            capture_output=True, text=True, timeout=5, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "detail": "Docker not reachable; start Docker Desktop in Linux mode."}
    if completed.returncode != 0:
        return {"available": False, "detail": "Docker daemon unavailable; check Docker Desktop."}
    kind = completed.stdout.strip().lower()
    if kind != "linux":
        return {"available": False, "detail": "Docker is not in Linux-container mode."}
    return {"available": True, "detail": "Docker Linux daemon responds."}


def _name_only_env_notice(root: Path) -> dict:
    """Checks ignore-pattern presence without reading .env files or their contents."""
    paths = [root / ".gitignore", root / "frontend" / ".gitignore"]
    patterns = []
    for candidate in paths:
        if candidate.is_file() and not candidate.is_symlink():
            try:
                patterns.extend(line.strip() for line in candidate.read_text(encoding="utf-8").splitlines()
                                if line.strip() and not line.strip().startswith("#"))
            except (OSError, UnicodeError):
                continue
    have_env = any(pat in (".env*", ".env.local", "**/.env*", "frontend/.env*", ".env")
                   for pat in patterns)
    if have_env:
        return _status("env", "Environment file ignore rule", "pass",
                       "At least one .env ignore rule is present; verify files are not tracked in Git.")
    return _status("env", "Environment file ignore rule", "warn",
                   "No common .env ignore rule found. Check Git ignore configuration before sharing the repository.")


def security_checks(root: Path, ollama_url: str, *, backend_url: str | None = None) -> list[dict]:
    checks: list[dict] = []
    checks.append(_status("ollama_url", "Ollama endpoint", "pass" if local_http_url(ollama_url) else "fail",
                          "Loopback HTTP endpoint configured." if local_http_url(ollama_url) else
                          "Ollama URL is not a supported local loopback HTTP endpoint."))
    if backend_url:
        checks.append(_status("backend_url", "Backend proxy target", "pass" if local_http_url(backend_url) else "warn",
                              "Local proxy target configured." if local_http_url(backend_url) else
                              "LOCALAI_BACKEND_URL is not a loopback HTTP address; review the frontend environment."))
    else:
        checks.append(_status("backend_url", "Backend proxy target", "info",
                              "Backend proxy environment not visible here. Confirm frontend uses 127.0.0.1:8000."))
    checks.append(_name_only_env_notice(root))
    workspaces = root / "workspaces"
    if workspaces.is_symlink():
        checks.append(_status("workspace", "Workspace directory", "fail", "Workspace root is a symlink; review it."))
    elif workspaces.is_dir():
        checks.append(_status("workspace", "Workspace directory", "pass", "Workspace folder exists locally."))
    else:
        checks.append(_status("workspace", "Workspace directory", "warn", "Workspace directory missing."))
    checks.append(_status("binding", "Network exposure and authentication", "manual",
                          "Manually verify ports 3000, 8000 and 11434 listen only on loopback. "
                          "Existing local APIs are not a public, authenticated service."))
    checks.append(_status("approvals", "Approval and sandbox policy", "manual",
                          "Run Stage 5/7/11/12 security regression checks; router presence alone does not prove safety."))
    return checks


async def _ollama_status(base: str, model: str) -> dict:
    if not local_http_url(base):
        return {"connected": False, "model_installed": False,
                "detail": "Local-only policy: will not contact a non-loopback Ollama URL."}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5, connect=2), trust_env=False) as client:
            response = await client.get(base.rstrip("/") + "/api/tags")
            response.raise_for_status()
            payload = response.json()
        installed = any(isinstance(item, dict) and (item.get("name") == model or item.get("model") == model)
                        for item in payload.get("models", [])) if isinstance(payload, dict) and isinstance(payload.get("models"), list) else False
        return {"connected": True, "model_installed": installed,
                "detail": "Ollama responds; configured model found." if installed else "Ollama responds; configured model not listed."}
    except (httpx.HTTPError, ValueError, TypeError):
        return {"connected": False, "model_installed": False,
                "detail": "Cannot reach local Ollama; start Ollama and check the model."}


async def report(app, *, root: Path | None = None, ollama_url: str | None = None,
                 model: str | None = None) -> dict:
    """Read-only system report; safe for GET and independent of project source code."""
    current_root = ROOT if root is None else root
    current_url = OLLAMA_URL if ollama_url is None else ollama_url
    current_model = MODEL_NAME if model is None else model
    features = _route_status(app)
    ollama, docker = await asyncio.gather(
        _ollama_status(current_url, current_model), asyncio.to_thread(_docker_status))
    security = security_checks(current_root, current_url,
                               backend_url=os.environ.get("LOCALAI_BACKEND_URL"))
    items = [
        _status("router", "Stage integration", "pass" if all(x["registered"] for x in features) else "warn",
                f"{sum(x['registered'] for x in features)} of {len(features)} module API routes registered."),
        _status("ollama", "Local coding model", "pass" if ollama["connected"] and ollama["model_installed"] else "warn",
                ollama["detail"]),
        _status("docker", "Linux Docker sandbox", "pass" if docker["available"] else "warn", docker["detail"]),
        *security,
    ]
    return {
        "stage": 15, "mode": "personal-local-only", "configured_model": current_model,
        "features": features, "checks": items,
        "ollama": ollama, "docker": docker,
        "summary": {"pass": sum(c["status"] == "pass" for c in items),
                    "warn": sum(c["status"] == "warn" for c in items),
                    "fail": sum(c["status"] == "fail" for c in items),
                    "manual": sum(c["status"] == "manual" for c in items)},
        "limits": ["This report is not a vulnerability scan or proof of code correctness.",
                   "It does not run pytest, execute generated code, start Docker containers, or change system settings.",
                   "Verify test commands and Windows port bindings manually before calling the project ready."],
    }
