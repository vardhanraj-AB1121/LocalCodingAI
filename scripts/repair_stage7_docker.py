r"""Fix only Stage 7 Docker detection and readiness message. No Stage 1–6 edits.

Run from anywhere with:
D:\LocalCodingAI\backend\.venv\Scripts\python.exe D:\LocalCodingAI\scripts\repair_stage7_docker.py
"""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "backend" / "app" / "sandbox" / "service.py"
UI = ROOT / "frontend" / "src" / "components" / "SandboxWorkspace.tsx"

REPAIR_MARKER = "# Stage 7 Docker detection repair: use only local desktop-linux context."

REPLACEMENT = r'''
# Stage 7 Docker detection repair: use only local desktop-linux context.
def _docker_env() -> dict[str, str]:
    # Minimal host variables needed by docker.exe; do not pass API keys or DOCKER_HOST.
    keys = {
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "DOCKER_CONFIG"
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in keys}
    if os.name == "nt":
        # User verified this exact local context. Avoid a remote/docker host override.
        env["DOCKER_CONTEXT"] = "desktop-linux"
    return env


def _docker() -> str:
    executable = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if executable:
        return executable
    if os.name == "nt":
        # FastAPI may have inherited an older PATH from before Docker installation.
        candidates = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DockerDesktop" / "resources" / "bin" / "docker.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    raise cfg.SandboxError("Docker CLI not found by FastAPI. Restart FastAPI after Docker Desktop starts, or check docker.exe on PATH.", 503)


def _check_docker(image: str) -> None:
    docker = _docker()
    try:
        info = subprocess.run(
            [docker, "info", "--format", "{{.OSType}}"],
            capture_output=True, text=True, timeout=20, env=_docker_env(), check=False
        )
        if info.returncode != 0:
            details = (info.stderr or info.stdout).strip()[-500:]
            raise cfg.SandboxError(f"Docker CLI cannot connect to Linux engine: {details or 'unknown error'}", 503)
        if info.stdout.strip() != "linux":
            raise cfg.SandboxError("Docker returned non-Linux container mode; select Linux containers.", 503)
        check = subprocess.run(
            [docker, "image", "inspect", image],
            capture_output=True, text=True, timeout=20, env=_docker_env(), check=False
        )
        if check.returncode != 0:
            raise cfg.SandboxError(f"Required Docker image is missing: {image}. Pull/build it first.", 422)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise cfg.SandboxError(f"Docker Desktop is unavailable or unresponsive: {exc}", 503) from exc


def health() -> dict:
    """Explain why docker_ready is false rather than hiding the failure."""
    try:
        docker = _docker()
        info = subprocess.run(
            [docker, "info", "--format", "{{.OSType}}"],
            capture_output=True, text=True, timeout=20,
            env=_docker_env(), check=False
        )
        if info.returncode != 0:
            explanation = (info.stderr or info.stdout).strip()[-500:]
            return {"docker_ready": False, "mode": "unavailable", "reason": explanation or f"Docker CLI exited with {info.returncode}"}
        mode = info.stdout.strip()
        if mode != "linux":
            return {"docker_ready": False, "mode": mode, "reason": "Select Linux containers in Docker Desktop."}
        return {"docker_ready": True, "mode": "linux", "reason": ""}
    except (cfg.SandboxError, OSError, subprocess.TimeoutExpired) as exc:
        return {"docker_ready": False, "mode": "unavailable", "reason": str(exc)}


'''

OLD_START = "def _docker_env() -> dict[str, str]:"
OLD_END = "def _snapshot(project: str, manifest: dict, destination: Path) -> None:"

OLD_HEALTH_TYPE = "{ docker_ready: boolean; mode: string }"
NEW_HEALTH_TYPE = "{ docker_ready: boolean; mode: string; reason?: string }"
OLD_STATUS = '{health?.docker_ready ? "Docker Desktop is connected in Linux container mode." : "Docker Desktop not ready. Start Docker Desktop in Linux container mode and refresh."}'
NEW_STATUS = '''{health?.docker_ready
        ? "Docker Desktop is connected in Linux container mode."
        : `Docker not ready: ${health?.reason || "Cannot reach the health endpoint. Check FastAPI and refresh."}`}
'''


def write_atomically(path: Path, text: str) -> None:
    fd, temp_name = tempfile.mkstemp(prefix="stage7-repair-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def main() -> None:
    if not SERVICE.is_file() or not UI.is_file():
        sys.exit("Missing Stage 7 files. Stop; existing project remains unchanged.")

    service = SERVICE.read_text(encoding="utf-8")
    ui = UI.read_text(encoding="utf-8")

    if REPAIR_MARKER in service:
        print("Stage 7 Docker detection repair already applied. No changes made.")
        return

    if service.count(OLD_START) != 1 or service.count(OLD_END) != 1:
        sys.exit("Unexpected service.py structure. No files changed. Do not force the patch.")
    start = service.index(OLD_START)
    end = service.index(OLD_END)
    if start >= end or "def health()" not in service[start:end]:
        sys.exit("Unexpected Stage 7 health block. No files changed.")
    if OLD_STATUS not in ui or OLD_HEALTH_TYPE not in ui:
        sys.exit("Unexpected SandboxWorkspace.tsx structure. No files changed.")

    updated_service = service[:start] + REPLACEMENT + service[end:]
    updated_ui = ui.replace(OLD_HEALTH_TYPE, NEW_HEALTH_TYPE).replace(OLD_STATUS, NEW_STATUS)
    compile(updated_service, str(SERVICE), "exec")

    backup = ROOT / "data" / "backups" / "stage7" / f"docker_health_repair_{datetime.now():%Y%m%d_%H%M%S}"
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(SERVICE, backup / "service.py")
    shutil.copy2(UI, backup / "SandboxWorkspace.tsx")

    write_atomically(SERVICE, updated_service)
    write_atomically(UI, updated_ui)
    print("Stage 7 Docker detection repair installed successfully.")
    print("Backups:", backup)
    print("Only backend/app/sandbox/service.py and frontend/src/components/SandboxWorkspace.tsx changed.")
    print("Restart both FastAPI and Next.js, then refresh the sandbox page.")


if __name__ == "__main__":
    main()
