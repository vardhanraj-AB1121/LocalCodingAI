"""Stage 6 execution service. Run only user-trusted code; Stage 7 adds sandboxing.

Commands are fixed presets; never accept arbitrary argv, shells or user flags.
One active job, explicit one-time approval, workspace validation, timeouts,
cancellation, capped captured output, and persisted run summaries.
"""
from __future__ import annotations

import codecs
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from app.filetools.config import FileToolError, project_root, safe_path
from app.filetools.service import list_projects
from . import config

_lock = threading.RLock()
_pending: dict[str, dict] = {}
_jobs: dict[str, dict] = {}
_cancel: dict[str, threading.Event] = {}
_processes: dict[str, subprocess.Popen] = {}
_running_id: str | None = None
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="localai-terminal")
_ID = re.compile(r"^[a-f0-9]{32}$")


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_project(project: str) -> Path:
    try:
        return project_root(project)
    except FileToolError as exc:
        raise config.TerminalError(str(exc), exc.status) from exc


def projects() -> dict:
    return {"projects": list_projects()}


def _manifest(project: str) -> tuple[dict, bytes]:
    try:
        path = safe_path(project, "package.json")
    except FileToolError as exc:
        raise config.TerminalError(str(exc), exc.status) from exc
    if not path.is_file():
        raise config.TerminalError("No package.json in the project root", 404)
    if path.stat().st_size > 128 * 1024:
        raise config.TerminalError("package.json too large")
    data = path.read_bytes()
    try:
        result = json.loads(data.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise config.TerminalError("Invalid package.json") from exc
    if not isinstance(result, dict) or not isinstance(result.get("scripts"), dict):
        raise config.TerminalError("package.json must contain a scripts object")
    return result, data


def _spec(project: str, preset: str, target: str) -> dict:
    root = _require_project(project)
    if preset not in config.ALLOWED_PRESETS:
        raise config.TerminalError("Command preset not allowed")
    if preset in {"python_syntax", "python_run", "java_compile"}:
        if not target:
            raise config.TerminalError("Select a project-relative source file")
        try:
            path = safe_path(project, target)
        except FileToolError as exc:
            raise config.TerminalError(str(exc), exc.status) from exc
        extension = ".java" if preset == "java_compile" else ".py"
        if path.suffix.lower() != extension or not path.is_file():
            raise config.TerminalError(f"Target must be an existing {extension} file")
        if path.stat().st_size > 2 * 1024 * 1024:
            raise config.TerminalError("Selected source file too large")
        fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
        if preset == "java_compile":
            executable = shutil.which("javac")
            if not executable:
                raise config.TerminalError("javac not found; install a JDK first", 422)
            argv = [executable, target]
            display = f"javac {target}"
        elif preset == "python_syntax":
            argv = [sys.executable, "-B", "-m", "py_compile", target]
            display = f"python -B -m py_compile {target}"
        else:
            argv = [sys.executable, "-B", target]
            display = f"python -B {target}"
    elif preset == "pytest":
        if target:
            raise config.TerminalError("Target must be blank for pytest")
        argv = [sys.executable, "-B", "-m", "pytest", "-q"]
        display = "python -B -m pytest -q"
        fingerprint = None
    else:
        if target:
            raise config.TerminalError("Target must be blank for npm scripts")
        script = preset.removeprefix("npm_")
        manifest, data = _manifest(project)
        value = manifest["scripts"].get(script)
        if not isinstance(value, str) or not value.strip():
            raise config.TerminalError(f"package.json has no {script!r} script", 422)
        executable = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not executable:
            raise config.TerminalError("npm not found on PATH", 422)
        # Windows .cmd files may be interpreted by cmd.exe by the OS even
        # when shell=False. Every argument here is a fixed trusted literal.
        argv = [executable, "run", script]
        display = f"npm run {script}"
        fingerprint = hashlib.sha256(data).hexdigest()
    return {
        "project": project, "preset": preset, "target": target,
        "cwd": str(root), "argv": argv, "command": display,
        "fingerprint": fingerprint,
        "label": config.ALLOWED_PRESETS[preset][0],
        "warning": "Runs project code on Windows without isolation. Use only trusted code. Stage 7 adds Docker sandboxing.",
    }


def presets(project: str) -> dict:
    _require_project(project)
    return {"project": project, "presets": [
        {"id": key, "label": label, "description": desc}
        for key, (label, desc) in config.ALLOWED_PRESETS.items()
    ]}


def preview(project: str, preset: str, target: str) -> dict:
    spec = _spec(project, preset, target)
    token = secrets.token_urlsafe(32)
    with _lock:
        now = time.monotonic()
        for k in list(_pending):
            if _pending[k]["expires"] <= now:
                _pending.pop(k, None)
        if len(_pending) >= config.MAX_PENDING:
            raise config.TerminalError("Too many outstanding previews; try again", 429)
        _pending[token] = {"spec": spec, "expires": now + config.PREVIEW_TTL}
    return {
        "token": token, "project": project, "preset": preset,
        "target": target, "command": spec["command"], "cwd": spec["cwd"],
        "warning": spec["warning"], "expires_in_seconds": config.PREVIEW_TTL,
    }


def _persist(job: dict) -> None:
    config.LOG_ROOT.mkdir(parents=True, exist_ok=True)
    location = config.LOG_ROOT / f'{job["id"]}.json'
    temporary = location.with_suffix(".tmp")
    serialized = json.dumps(job, ensure_ascii=False, indent=2)
    temporary.write_text(serialized, encoding="utf-8")
    os.replace(temporary, location)


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, timeout=5, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            proc.kill()


def _environment() -> dict:
    # Do not inherit tokens / cloud credentials / environment secrets.
    safe = {
        key: value for key, value in os.environ.items()
        if key.upper() in {
            "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
            "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES",
            "PROGRAMFILES(X86)", "PROGRAMW6432", "SYSTEMDRIVE",
        }
    }
    safe.update({
        "PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1", "CI": "1",
        "npm_config_update_notifier": "false", "npm_config_fund": "false",
        "npm_config_audit": "false",
        "npm_config_cache": str(config.ROOT / "npm-cache"),
    })
    return safe


def _summarize(job: dict) -> str:
    text = job.get("output", "")
    if job["status"] == "timeout":
        return "Task exceeded its time limit; inspect for hangs or long-running tests."
    if job["status"] == "cancelled":
        return "Execution was cancelled."
    if job["status"] == "completed" and job.get("exit_code") == 0:
        return "Command succeeded (exit code 0)."
    patterns = [
        (r"ModuleNotFoundError:\s*[^\n]+", "Missing Python dependency or incorrect import path"),
        (r"SyntaxError:\s*[^\n]+", "Python syntax error"),
        (r"AssertionError[^\n]*", "Test assertion failure"),
        (r"E\s+[^\n]+", "pytest reported an error"),
        (r"npm ERR![^\n]*|npm error[^\n]*", "npm reported an error"),
        (r"error TS\d+[^\n]*", "TypeScript error"),
        (r"\d+ failed[^\n]*", "One or more tests failed"),
    ]
    for pattern, meaning in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return f"{meaning}: {match.group(0)[:240]}"
    return f'Command failed (exit code {job.get("exit_code")}); inspect its output.'


def _run(job_id: str, argv: list[str], cwd: str, cancel: threading.Event) -> None:
    global _running_id
    with _lock:
        job = _jobs[job_id]
        job["status"] = "running"
        job["started_at"] = _utc()
        _persist(job)
    proc = None
    timed_out = False
    try:
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            argv, cwd=cwd, env=_environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=False,
            creationflags=flags, start_new_session=(os.name != "nt"),
        )
        with _lock:
            _processes[job_id] = proc
        def reader():
            assert proc is not None and proc.stdout is not None
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while True:
                chunk = os.read(proc.stdout.fileno(), 4096)
                if not chunk:
                    break
                part = decoder.decode(chunk)
                with _lock:
                    entry = _jobs[job_id]
                    room = max(0, config.MAX_OUTPUT_CHARS - len(entry["output"]))
                    if room:
                        entry["output"] += part[:room]
                    if len(part) > room:
                        entry["truncated"] = True
            tail = decoder.decode(b"", final=True)
            if tail:
                with _lock:
                    entry = _jobs[job_id]
                    room = max(0, config.MAX_OUTPUT_CHARS - len(entry["output"]))
                    entry["output"] += tail[:room]
        reader_thread = threading.Thread(target=reader, daemon=True)
        reader_thread.start()
        deadline = time.monotonic() + config.MAX_RUN_SECONDS
        while proc.poll() is None:
            if cancel.is_set():
                _terminate(proc)
                break
            if time.monotonic() >= deadline:
                timed_out = True
                _terminate(proc)
                break
            time.sleep(0.10)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _terminate(proc)
        reader_thread.join(timeout=2)
        with _lock:
            entry = _jobs[job_id]
            entry["exit_code"] = proc.returncode
            if cancel.is_set():
                entry["status"] = "cancelled"
            elif timed_out:
                entry["status"] = "timeout"
            else:
                entry["status"] = "completed" if proc.returncode == 0 else "failed"
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        with _lock:
            entry = _jobs[job_id]
            entry["status"] = "failed"
            entry["output"] += f"\nCould not start or complete command: {type(exc).__name__}: {exc}"
    finally:
        if proc is not None and proc.poll() is None:
            _terminate(proc)
        with _lock:
            _processes.pop(job_id, None)
            _cancel.pop(job_id, None)
            if _running_id == job_id:
                _running_id = None
            entry = _jobs[job_id]
            entry["finished_at"] = _utc()
            entry["summary"] = _summarize(entry)
            _persist(entry)


def apply(token: str) -> dict:
    global _running_id
    with _lock:
        item = _pending.pop(token, None)
        if item is None:
            raise config.TerminalError("Preview not found or already used", 404)
        if item["expires"] <= time.monotonic():
            raise config.TerminalError("Preview expired; preview again", 410)
        if _running_id is not None:
            raise config.TerminalError("Another command is running; finish or cancel it first", 409)
        old = item["spec"]
        new = _spec(old["project"], old["preset"], old["target"])
        if new["fingerprint"] != old["fingerprint"] or new["argv"] != old["argv"] or new["cwd"] != old["cwd"]:
            raise config.TerminalError("Source or configuration changed after preview; preview again", 409)
        job_id = uuid.uuid4().hex
        job = {
            "id": job_id, "project": old["project"], "preset": old["preset"],
            "target": old["target"], "command": old["command"], "cwd": old["cwd"],
            "status": "queued", "output": "", "truncated": False,
            "exit_code": None, "summary": "Awaiting execution",
            "created_at": _utc(), "started_at": None, "finished_at": None,
        }
        _jobs[job_id] = job
        _running_id = job_id
        cancel = threading.Event()
        _cancel[job_id] = cancel
        _persist(job)
        _executor.submit(_run, job_id, new["argv"], new["cwd"], cancel)
        return dict(job)


def job_detail(job_id: str) -> dict:
    if not _ID.fullmatch(job_id):
        raise config.TerminalError("Invalid job ID", 400)
    with _lock:
        item = _jobs.get(job_id)
        if item is not None:
            return dict(item)
    log = config.LOG_ROOT / f"{job_id}.json"
    if not log.is_file():
        raise config.TerminalError("Execution log not found", 404)
    try:
        data = json.loads(log.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise config.TerminalError("Could not read execution log", 500) from exc
    if data.get("status") in {"queued", "running"}:
        data["status"] = "interrupted"
        data["summary"] = "Server restarted during execution; inspect the workspace."
    return data


def jobs(project: str | None = None) -> dict:
    if project:
        _require_project(project)
    with _lock:
        rows = [dict(j) for j in _jobs.values() if not project or j["project"] == project]
    for log in sorted(config.LOG_ROOT.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:80] if config.LOG_ROOT.is_dir() else []:
        if any(j["id"] == log.stem for j in rows):
            continue
        try:
            row = job_detail(log.stem)
            if not project or row["project"] == project:
                rows.append(row)
        except (config.TerminalError, OSError, KeyError):
            continue
    rows.sort(key=lambda j: j["created_at"], reverse=True)
    return {"jobs": [{k: v for k, v in j.items() if k != "output"} for j in rows[:30]]}


def cancel_job(job_id: str) -> dict:
    with _lock:
        event = _cancel.get(job_id)
        if not event:
            raise config.TerminalError("Job is not running", 409)
        event.set()
    return {"id": job_id, "message": "Cancellation requested"}
