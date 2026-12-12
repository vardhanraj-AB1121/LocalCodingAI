"""Submit a Stage 9 PLAN-ONLY smoke task. NEVER authorize edits or Docker runs.

Use a disposable workspace that already exists under workspaces/. You must
review the resulting plan in /autopilot and authorize there if appropriate.
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.request

URL = "http://127.0.0.1:8000/autopilot/runs"
PROJECT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")


def prepare_payload(project: str, instruction: str, target: str = "hello.py") -> dict:
    if not PROJECT_RE.fullmatch(project) or project in {".", ".."}:
        raise ValueError("Project must be a single, safe workspace folder name")
    if not (8 <= len(instruction) <= 3000):
        raise ValueError("Instruction must contain 8 to 3000 characters")
    if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,200}\.py", target):
        raise ValueError("Target must be a .py filename within the selected project")
    return {"project": project, "instruction": instruction, "test_preset": "python_syntax", "test_target": target}


def submit_plan(payload: dict) -> dict:
    req = urllib.request.Request(URL, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as res:
        data = json.load(res)
    if not isinstance(data, dict) or "id" not in data:
        raise ValueError("Unexpected Stage 9 response")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Existing disposable workspace folder")
    parser.add_argument("--instruction", default="Create hello.py with an add(a, b) function, and print add(2, 3) in its main block.")
    parser.add_argument("--target", default="hello.py")
    args = parser.parse_args()
    try:
        result = submit_plan(prepare_payload(args.project, args.instruction, args.target))
    except (ValueError, urllib.error.URLError, TimeoutError, OSError) as exc:
        print("Planning failed:", exc)
        return 2
    print("Plan ID:", result["id"])
    print("Current status:", result.get("status", "unknown"))
    print("No files were written or tests executed by this script.")
    print("Review the plan at http://127.0.0.1:3000/autopilot")
    print("Only that page can authorize the run. Do not use production projects for initial tests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
