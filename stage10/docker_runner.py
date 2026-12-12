"""Execute generated Python against trusted tests in an isolated Stage 7 Docker image.

Never executes generated code on the Windows host. Docker isolation is not absolute.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from pathlib import Path

DEFAULT_IMAGE = "localcodingai-python:stage7"


def run_tests(code: str, test_source: str, *, image: str = DEFAULT_IMAGE,
              timeout: int = 35) -> dict:
    """Run trusted pytest assertions against untrusted generated code in Docker."""
    if not isinstance(code, str) or len(code.encode("utf-8")) > 100_000:
        raise ValueError("Generated code must be UTF-8 text of at most 100 KB")
    if not isinstance(test_source, str) or not test_source.strip() or len(test_source) > 30_000:
        raise ValueError("Trusted test source is missing or too long")
    if not (5 <= timeout <= 120):
        raise ValueError("Timeout must be between 5 and 120 seconds")
    container = "localai-stage10-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="localai-stage10-") as temp:
        work = Path(temp)
        (work / "solution.py").write_text(code, encoding="utf-8", newline="\n")
        (work / "test_solution.py").write_text(test_source, encoding="utf-8", newline="\n")
        command = [
            "docker", "run", "--rm", "--name", container,
            "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "64",
            "--memory", "512m", "--cpus", "1", "--user", "65534:65534",
            "--mount", f"type=bind,source={work.resolve()},target=/workspace,readonly",
            "--tmpfs", "/tmp:rw,nosuid,noexec,size=32m",
            "--workdir", "/workspace", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--env", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", image,
            "python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_solution.py"
        ]
        try:
            proc = subprocess.run(command, capture_output=True, text=True,
                                  timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            # Killing only the CLI can leave the container running; remove by exact name.
            subprocess.run(["docker", "rm", "-f", container], capture_output=True,
                           timeout=10, check=False)
            return {"status": "timeout", "passed": False, "output": "Execution timed out"}
        except (FileNotFoundError, OSError) as exc:
            return {"status": "infrastructure_error", "passed": False,
                    "output": f"Docker unavailable: {exc}"}
        output = (proc.stdout + "\n" + proc.stderr)[-8_000:]
        if proc.returncode == 0:
            return {"status": "passed", "passed": True, "output": output}
        if "Cannot connect to the Docker daemon" in output or "Unable to find image" in output or "docker: Error" in output or "docker: error" in output or "permission denied while trying to connect" in output:
            return {"status": "infrastructure_error", "passed": False, "output": output}
        return {"status": "failed", "passed": False, "output": output}
