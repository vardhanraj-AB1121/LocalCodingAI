"""Optional simple localhost-only Stage 15 CLI health report.

Run while FastAPI is listening on 127.0.0.1:8000.
"""
from __future__ import annotations

import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

URL = "http://127.0.0.1:8000/control/report"


def run() -> int:
    try:
        opener = build_opener(ProxyHandler({}))  # bypass any system-wide proxy
        with opener.open(URL, timeout=16) as response:
            data = json.load(response)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
        print("Stage 15 not reachable on localhost:", exc)
        return 2
    print("Stage 15 read-only health checks\n")
    for item in data.get("checks", []):
        print(f"[{item.get('status', 'unknown').upper():6}] {item.get('label', '')}: {item.get('detail', '')}")
    features = data.get("features", [])
    print(f"\nIntegrated API routes: {sum(item.get('registered', False) for item in features)}/{len(features)}")
    print("This is not a full security or functionality certification. Run test suites manually.")
    # Warnings (Docker stopped, etc.) are nonfatal but a real failed check is not.
    return 1 if any(x.get("status") == "fail" for x in data.get("checks", [])) else 0


if __name__ == "__main__":
    sys.exit(run())
