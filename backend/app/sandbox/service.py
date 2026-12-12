"""Stage 7: copy safe project text files, then execute fixed presets in Docker.

Containers are not a perfect security boundary. The Docker daemon remains a
privileged host facility; this interface is single-user and localhost-only.
Never mount the Docker socket, host project, home directory or GPU.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid

from app.filetools import config as paths
from app.filetools.service import list_projects
from . import config as cfg

_LOCK = threading.RLock()
_PENDING: dict[str, dict] = {}
_JOBS: dict[str, dict] = {}
_CANCEL: dict[str, threading.Event] = {}
_ACTIVE: str | None = None
_JOB_ID = re.compile(r"^[a-f0-9]{32}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def projects() -> dict:
    return {"projects": list_projects()}


def presets(project: str) -> dict:
    _project(project)
    return {"project": project, "presets": [
        {"id": name, "label": label, "description": description}
        for name, (label, description, _) in cfg.PRESETS.items()
    ]}


def _project(project: str) -> Path:
    try:
        return paths.project_root(project)
    except paths.FileToolError as exc:
        raise cfg.SandboxError(str(exc), exc.status) from exc


def _eligible(project: str, relative: str) -> Path | None:
    try:
        return paths.safe_path(project, relative)
    except paths.FileToolError:
        return None


def _inventory(project: str) -> dict:
    """Walk only approved source files, never following links/junctions.

    Reject excessively large projects instead of silently providing a partial
    working tree. Secrets and dependency folders are skipped, not copied.
    """
    root = _project(project)
    selected: list[dict] = []
    total = 0
    h = sha256()
    for folder, dirs, files in os.walk(root, topdown=True, followlinks=False):
        folder_path = Path(folder)
        safe_dirs = []
        for directory in sorted(dirs):
            child = folder_path / directory
            relative = child.relative_to(root).as_posix()
            try:
                paths.safe_path(project, relative, directory=True)
                if not paths.is_link(child):
                    safe_dirs.append(directory)
            except (paths.FileToolError, OSError, ValueError):
                continue
        dirs[:] = safe_dirs
        for filename in sorted(files):
            current = folder_path / filename
            relative = current.relative_to(root).as_posix()
            safe = _eligible(project, relative)
            if safe is None or paths.is_link(current) or not current.is_file():
                continue
            try:
                stat = current.stat()
                if stat.st_size > cfg.MAX_SINGLE_FILE:
                    raise cfg.SandboxError(f"Source file exceeds 512 KB: {relative}", 413)
                content = current.read_bytes()
                if b"\x00" in content:
                    continue
                content.decode("utf-8")
            except (UnicodeDecodeError, PermissionError, OSError) as exc:
                raise cfg.SandboxError(f"Cannot snapshot source file: {relative}", 422) from exc
            digest = sha256(content).hexdigest()
            total += len(content)
            if total > cfg.MAX_SOURCE_BYTES or len(selected) >= cfg.MAX_SOURCE_FILES:
                raise cfg.SandboxError("Project exceeds sandbox snapshot limits (250 files / 8 MB)", 413)
            selected.append({"relative": relative, "sha": digest, "bytes": len(content)})
            h.update(relative.encode("utf-8") + b"\x00" + digest.encode("ascii") + b"\n")
    if not selected:
        raise cfg.SandboxError("No permitted UTF-8 project source files found", 422)
    return {"entries": selected, "fingerprint": h.hexdigest(), "bytes": total}


def _spec(project: str, preset: str, target: str) -> dict:
    _project(project)
    if preset not in cfg.PRESETS:
        raise cfg.SandboxError("Unknown sandbox preset")
    if preset in {"python_syntax", "python_run", "node_check", "node_run", "java_compile", "java_run"}:
        if not target:
            raise cfg.SandboxError("A project-relative source file is required")
        safe = _eligible(project, target)
        if safe is None or not safe.is_file():
            raise cfg.SandboxError("Target path is missing or not permitted", 422)
        allowed = (".py",) if preset.startswith("python") else ((".js", ".mjs", ".cjs") if preset.startswith("node") else (".java",))
        if safe.suffix.lower() not in allowed:
            raise cfg.SandboxError(f"Target must have one of: {', '.join(allowed)}", 422)
    elif target:
        raise cfg.SandboxError("Target must be blank for this preset")
    manifest = _inventory(project)
    if target and target not in {entry["relative"] for entry in manifest["entries"]}:
        raise cfg.SandboxError("Target not available in allowed source snapshot", 422)
    if preset in {"npm_build", "npm_test"}:
        package = _eligible(project, "package.json")
        if package is None or not package.is_file():
            raise cfg.SandboxError("package.json is required", 422)
        try:
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
        except (OSError, ValueError, AttributeError) as exc:
            raise cfg.SandboxError("Invalid package.json", 422) from exc
        script = preset.removeprefix("npm_")
        if not isinstance(scripts, dict) or not isinstance(scripts.get(script), str):
            raise cfg.SandboxError(f"No {script!r} script in package.json", 422)
    commands = {
        "python_syntax": ["python", "-B", "-c", "import ast,sys,pathlib; ast.parse(pathlib.Path(sys.argv[1]).read_bytes())", f"/workspace/{target}"],
        "python_run": ["python", "-B", f"/workspace/{target}"],
        "pytest": ["python", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "/workspace"],
        "node_check": ["node", "--check", f"/workspace/{target}"],
        "node_run": ["node", f"/workspace/{target}"],
        "npm_test": ["npm", "run", "test", "--offline"],
        "npm_build": ["npm", "run", "build", "--offline"],
        "java_compile": ["javac", "-d", "/tmp", f"/workspace/{target}"],
        "java_run": ["java", f"/workspace/{target}"],
    }
    argv = commands[preset]
    label, desc, image = cfg.PRESETS[preset]
    return {"project": project, "preset": preset, "target": target, "image": image,
            "argv": argv, "command": " ".join(argv), "label": label,
            "description": desc, "manifest": manifest}


def preview(project: str, preset: str, target: str = "") -> dict:
    spec = _spec(project, preset, target)
    token = secrets.token_urlsafe(32)
    with _LOCK:
        stamp = time.monotonic()
        for key, entry in list(_PENDING.items()):
            if entry["expires"] <= stamp:
                _PENDING.pop(key, None)
        if len(_PENDING) >= cfg.MAX_PREVIEWS:
            raise cfg.SandboxError("Too many pending approvals", 429)
        _PENDING[token] = {"spec": spec, "expires": stamp + cfg.PREVIEW_TTL}
    return {"token": token, "project": project, "preset": preset, "target": target,
            "image": spec["image"], "command": spec["command"],
            "source_files": len(spec["manifest"]["entries"]),
            "source_bytes": spec["manifest"]["bytes"],
            "expires_in_seconds": cfg.PREVIEW_TTL,
            "warning": "Source is copied to a read-only snapshot. Docker limits reduce risk but do not guarantee complete isolation."}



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


def _snapshot(project: str, manifest: dict, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    root = _project(project)
    for entry in manifest["entries"]:
        relative = entry["relative"]
        safe = _eligible(project, relative)
        if safe is None or not safe.is_file() or paths.is_link(safe):
            raise cfg.SandboxError("Source changed during snapshot; preview again", 409)
        content = safe.read_bytes()
        if sha256(content).hexdigest() != entry["sha"]:
            raise cfg.SandboxError("Source changed during snapshot; preview again", 409)
        # Explicit path normalization and containment checked by safe_path.
        output = destination.joinpath(*relative.split("/"))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
    # Never use a writable mount of the original source directory.


def _persist(job: dict) -> None:
    cfg.RUNS.mkdir(parents=True, exist_ok=True)
    path = cfg.RUNS / f'{job["id"]}.json'
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(partial, path)


def _command(spec: dict, snapshot: Path, name: str) -> list[str]:
    # Docker flags are constants; no frontend-controlled flags or images.
    docker = _docker()
    argv = [docker, "run", "--rm", "--pull=never", "--name", name,
            "--network", "none", "--read-only", "--user", "65534:65534",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--pids-limit", "64", "--memory", "768m", "--memory-swap", "768m",
            "--cpus", "1.5", "--ulimit", "nofile=256:256", "--init",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=96m,mode=1777",
            "--tmpfs", "/scratch:rw,nosuid,nodev,size=64m,mode=1777",
            "--mount", f"type=bind,source={snapshot},target=/workspace,readonly",
            "--workdir", "/workspace",
            "--env", "HOME=/tmp", "--env", "TMPDIR=/tmp", "--env", "CI=1",
            "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/workspace",
            "--env", "npm_config_cache=/tmp/npm",
            spec["image"], *spec["argv"]]
    return argv


def _remove_container(name: str) -> None:
    try:
        subprocess.run([_docker(), "rm", "-f", name], capture_output=True,
                       timeout=6, env=_docker_env(), check=False)
    except (OSError, subprocess.TimeoutExpired, cfg.SandboxError):
        pass


def _run(job_id: str, spec: dict, snapshot: Path, cancel: threading.Event) -> None:
    global _ACTIVE
    container_name = f"localai-stage7-{job_id}"
    with _LOCK:
        _JOBS[job_id]["status"] = "running"
        _JOBS[job_id]["started_at"] = _now()
    process = None
    timed_out = False
    reader = None
    try:
        command = _command(spec, snapshot, container_name)
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, shell=False,
                                   env=_docker_env(), bufsize=0)
        def read_output():
            assert process is not None and process.stdout is not None
            while True:
                chunk = process.stdout.read(4096)
                if not chunk:
                    break
                decoded = chunk.decode("utf-8", errors="replace")
                with _LOCK:
                    current = _JOBS[job_id]
                    space = max(0, cfg.MAX_OUTPUT_CHARS - len(current["output"]))
                    current["output"] += decoded[:space]
                    if len(decoded) > space:
                        current["truncated"] = True
        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        start = time.monotonic()
        while process.poll() is None:
            if cancel.is_set():
                _remove_container(container_name)
                process.kill()
                break
            if time.monotonic() - start > cfg.MAX_SECONDS:
                timed_out = True
                _remove_container(container_name)
                process.kill()
                break
            time.sleep(0.12)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        if reader:
            reader.join(timeout=4)
        with _LOCK:
            job = _JOBS[job_id]
            job["exit_code"] = process.returncode
            job["status"] = ("cancelled" if cancel.is_set() else "timeout" if timed_out
                             else "completed" if process.returncode == 0 else "failed")
            job["summary"] = ("Cancelled by user" if cancel.is_set() else "Exceeded the 60-second limit"
                              if timed_out else "Command completed successfully" if process.returncode == 0
                              else f"Command failed with exit code {process.returncode}")
    except (OSError, subprocess.TimeoutExpired, cfg.SandboxError, ValueError) as exc:
        with _LOCK:
            _JOBS[job_id]["status"] = "failed"
            _JOBS[job_id]["summary"] = f"Docker execution error: {exc}"
    finally:
        _remove_container(container_name)
        shutil.rmtree(snapshot, ignore_errors=True)
        with _LOCK:
            job = _JOBS[job_id]
            job["finished_at"] = _now()
            _persist(job)
            if _ACTIVE == job_id:
                _ACTIVE = None
            _CANCEL.pop(job_id, None)


def apply(token: str) -> dict:
    global _ACTIVE
    with _LOCK:
        pending = _PENDING.pop(token, None)
        if pending is None:
            raise cfg.SandboxError("Preview token missing, expired, or already used", 409)
        if pending["expires"] < time.monotonic():
            raise cfg.SandboxError("Approval expired. Preview again", 409)
        if _ACTIVE is not None:
            raise cfg.SandboxError("Another sandbox job is already running", 409)
        spec = pending["spec"]
        manifest = _inventory(spec["project"])
        if manifest["fingerprint"] != spec["manifest"]["fingerprint"]:
            raise cfg.SandboxError("Project changed since preview; preview again", 409)
        _check_docker(spec["image"])
        job_id = uuid.uuid4().hex
        snapshot = cfg.STAGING / job_id
        cfg.STAGING.mkdir(parents=True, exist_ok=True)
        try:
            _snapshot(spec["project"], manifest, snapshot)
        except Exception:
            shutil.rmtree(snapshot, ignore_errors=True)
            raise
        job = {"id": job_id, "project": spec["project"], "preset": spec["preset"],
               "target": spec["target"], "command": spec["command"], "image": spec["image"],
               "status": "queued", "output": "", "summary": "Queued for Docker execution",
               "truncated": False, "exit_code": None, "created_at": _now(),
               "started_at": None, "finished_at": None,
               "source_files": len(manifest["entries"])}
        _JOBS[job_id] = job
        _ACTIVE = job_id
        event = threading.Event()
        _CANCEL[job_id] = event
        _persist(job)
        runner = threading.Thread(target=_run, args=(job_id, spec, snapshot, event), daemon=True)
        runner.start()
        return dict(job)


def _lookup(job_id: str) -> dict:
    if not _JOB_ID.fullmatch(job_id):
        raise cfg.SandboxError("Invalid job id", 400)
    with _LOCK:
        if job_id in _JOBS:
            return dict(_JOBS[job_id])
    path = cfg.RUNS / f"{job_id}.json"
    if not path.is_file():
        raise cfg.SandboxError("Sandbox log not found", 404)
    return json.loads(path.read_text(encoding="utf-8"))


def job_detail(job_id: str) -> dict:
    return _lookup(job_id)


def jobs(project: str | None = None) -> dict:
    if project is not None:
        _project(project)
    records = {}
    if cfg.RUNS.is_dir():
        for file in cfg.RUNS.glob("*.json"):
            if _JOB_ID.fullmatch(file.stem):
                try:
                    row = json.loads(file.read_text(encoding="utf-8"))
                    records[row["id"]] = row
                except (OSError, KeyError, ValueError):
                    continue
    with _LOCK:
        records.update({k: dict(v) for k, v in _JOBS.items()})
    result = [row for row in records.values() if project is None or row["project"] == project]
    return {"jobs": sorted(result, key=lambda row: row["created_at"], reverse=True)[:40]}


def cancel_job(job_id: str) -> dict:
    _lookup(job_id)
    with _LOCK:
        event = _CANCEL.get(job_id)
        if event is None:
            raise cfg.SandboxError("Job is not active", 409)
        event.set()
    return {"cancel_requested": True, "job_id": job_id}
