"""Read-only readiness checks for the existing LocalCodingAI Stage 1–9 services.

No project files are modified. The only requests made are localhost GETs.
"""
from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

BASE = "http://127.0.0.1:8000"
CHECKS = {
    "chat_backend": "/health",
    "sqlite_memory": "/memory/conversations",
    "repository": "/repository/projects",
    "file_workspace": "/files/projects",
    "terminal": "/terminal/projects",
    "docker_sandbox": "/sandbox/health",
    "engineering_agent": "/agent/projects",
    "autopilot": "/autopilot/projects",
}


def local_json(endpoint: str, timeout: int = 8) -> dict | list:
    if not endpoint.startswith("/") or "//" in endpoint or "?" in endpoint:
        raise ValueError("Only fixed local API paths allowed")
    request = urllib.request.Request(BASE + endpoint, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    if not isinstance(result, (dict, list)):
        raise ValueError("Endpoint did not return a JSON object/array")
    return result


def check_all(fetch: Callable[[str], dict | list] = local_json) -> dict:
    details: dict[str, dict] = {}
    for name, endpoint in CHECKS.items():
        try:
            payload = fetch(endpoint)
            healthy = True
            reason = "API reachable"
            if name == "chat_backend":
                healthy = payload.get("ollama") == "connected" and payload.get("model_installed") is True
                reason = "Ollama connected and coding model installed" if healthy else "Ollama offline or configured model missing"
            elif name == "docker_sandbox":
                healthy = payload.get("docker_ready") is True
                reason = "Docker ready" if healthy else str(payload.get("reason", "Docker not ready"))[:180]
            details[name] = {"ok": bool(healthy), "message": reason}
        except (urllib.error.URLError, TimeoutError, ValueError, OSError, json.JSONDecodeError) as exc:
            details[name] = {"ok": False, "message": type(exc).__name__ + ": " + str(exc)[:160]}
    return {"checked_utc": datetime.now(timezone.utc).isoformat(),
            "ready": all(item["ok"] for item in details.values()),
            "checks": details,
            "note": "Readiness does not prove agent correctness. Run an approved Stage 9 test before relying on edits."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="Save a JSON readiness report under stage10/results")
    args = parser.parse_args()
    result = check_all()
    for name, status in result["checks"].items():
        print(f"{'OK' if status['ok'] else 'FAIL':4}  {name:22} {status['message']}")
    if args.save:
        destination = Path(__file__).resolve().parent / "results" / "readiness.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("Saved:", destination)
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
