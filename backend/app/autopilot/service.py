"""Stage 9: explicitly scoped auto-apply + Docker verify + bounded repair.

This module orchestrates the *existing* Stage 8 human-reviewed primitives. It
never calls the host terminal, never asks the model to execute commands, and
never accepts Docker flags or arbitrary file paths from a model at runtime.

WARNING: Local, single-process FastAPI development use only. Do not expose the
API outside 127.0.0.1. A project can run malicious code in the Docker sandbox;
Docker constraints reduce but do not eliminate risk.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from threading import RLock

from app.agents import service as agent
from app.agents.graph import AgentError
from app.agents.schemas import StartRequest as AgentStart, TestRequest as AgentTest
from app.filetools import config as paths
from app.sandbox import config as sandbox_cfg
from app.sandbox import service as sandbox
from . import database
from .schemas import CreateRun

MAX_PLANNED_FILES = 3       # Stage 8's validated planner limit
MAX_APPLIED_EDITS = 5       # 3 steps + at most 2 repairs
MAX_EDIT_BYTES = 16_000
MAX_TOTAL_BYTES = 45_000
MAX_REPAIRS = 2
MAX_POLL_SECONDS = 80       # Stage 7 already caps container runtime at 60s
POLL_INTERVAL = 0.75

_ACTIVE: str | None = None
_WORKER: asyncio.Task | None = None
_START_LOCK = asyncio.Lock()
_STATE_LOCK = RLock()

class AutoError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _fingerprint(run: dict, task: dict) -> str:
    proposal = task.get("proposal") or {}
    content = proposal.get("content", "")
    preview = task.get("edit_preview") or {}
    # No transient, reusable approval tokens are part of the fingerprint.
    data = {
        "project": run["project"], "instruction": run["instruction"],
        "test_preset": run["test_preset"], "test_target": run["test_target"],
        "steps": task.get("steps"), "index": task.get("index"),
        "edits": len(task.get("edits") or []), "status": task.get("status"),
        "proposal_path": proposal.get("path"), "proposal_op": proposal.get("operation"),
        "proposal_sha": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "preview_sha": preview.get("after_sha256"),
    }
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_plan(run: dict, task: dict) -> None:
    if task.get("project") != run["project"]:
        raise AutoError("Selected project does not match the planned task", 409)
    steps = task.get("steps") or []
    if not (1 <= len(steps) <= MAX_PLANNED_FILES):
        raise AutoError("Stage 9 accepts at most three planned file changes", 422)
    names: set[str] = set()
    for step in steps:
        path = step.get("path")
        if step.get("operation") not in ("create", "replace") or not isinstance(path, str):
            raise AutoError("Only create and replace steps are eligible for bounded automation", 422)
        try:
            paths.safe_path(run["project"], path)
        except paths.FileToolError as exc:
            raise AutoError(f"Unsafe file path: {exc}", 422) from exc
        if path.casefold() in names:
            raise AutoError("Duplicate planned file path", 422)
        names.add(path.casefold())


def _validate_proposal(run: dict, task: dict) -> int:
    _validate_plan(run, task)
    proposal = task.get("proposal")
    preview = task.get("edit_preview")
    if task.get("status") != "awaiting_edit_approval" or not proposal or not preview:
        raise AutoError("No current Stage 8 code proposal to approve", 409)
    content = proposal.get("content")
    path = proposal.get("path")
    op = proposal.get("operation")
    if not isinstance(content, str) or not isinstance(path, str):
        raise AutoError("Invalid model code proposal", 422)
    if op not in ("create", "replace"):
        raise AutoError("Automatic deletion is not permitted", 422)
    if path.casefold() not in {s["path"].casefold() for s in task["steps"]}:
        raise AutoError("Model proposed a file outside the reviewed plan", 422)
    if preview.get("path") != path or preview.get("operation") != op:
        raise AutoError("File preview does not match the model proposal", 409)
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_EDIT_BYTES:
        raise AutoError("File change exceeds the 16 KB auto-apply limit", 413)
    if len(task.get("edits") or []) >= MAX_APPLIED_EDITS:
        raise AutoError("Maximum automatic file edits reached", 409)
    if run.get("applied_bytes", 0) + len(encoded) > MAX_TOTAL_BYTES:
        raise AutoError("Maximum total automatic edit size reached", 409)
    return len(encoded)


def _event(run: dict, text: str) -> None:
    events = run.setdefault("events", [])
    events.append({"at": database.now(), "message": text[:350]})
    if len(events) > 60:
        del events[:-60]


def _save(run: dict, status: str | None = None, note: str | None = None) -> None:
    # Preserve a concurrent cancellation: worker progress must not overwrite it.
    with _STATE_LOCK:
        try:
            latest = database.get(run["id"])
        except LookupError:
            latest = None
        if status is not None:
            run["status"] = status
        if latest is not None:
            if latest["status"] == "cancel_requested" and run["status"] != "cancelled":
                run["status"] = "cancel_requested"
            prior_events = latest.get("events", [])
            if len(prior_events) > len(run.get("events", [])):
                run["events"] = prior_events
        if note is not None:
            run["note"] = note[:600]
            _event(run, note)
        database.save(run)


def _stage8_task(run: dict) -> dict:
    return agent.get_task(run["stage8_task_id"])


def _summary(run: dict) -> dict:
    task = _stage8_task(run)
    # Do not expose Stage 5 or Stage 7 approval tokens to the new interface.
    safe_task = {
        "id": task["id"], "status": task["status"], "summary": task.get("summary", ""),
        "steps": task.get("steps", []), "index": task.get("index", 0),
        "edits": task.get("edits", []), "repairs": task.get("repairs", 0),
        "proposal": {"path": (task.get("proposal") or {}).get("path"),
                     "operation": (task.get("proposal") or {}).get("operation")},
        "diff": (task.get("edit_preview") or {}).get("diff", "")[:30000],
        "job": task.get("job"),
    }
    public = {k: v for k, v in run.items() if k not in {"stage8_task_id", "applied_bytes"}}
    public["task"] = safe_task
    public["limits"] = {"files": MAX_PLANNED_FILES, "edits": MAX_APPLIED_EDITS,
                        "repairs": MAX_REPAIRS, "max_edit_bytes": MAX_EDIT_BYTES}
    return public


def get_run(run_id: str) -> dict:
    run = database.get(run_id)
    if run["status"] in {"running", "cancel_requested"} and _ACTIVE != run_id:
        _save(run, "paused_restart", "Server restarted or worker stopped. Re-authorize to resume.")
    return _summary(run)


def list_runs() -> dict:
    return {"runs": database.list_runs()}


async def create_run(payload: CreateRun) -> dict:
    # Stage 8 validates project roots, prompts, plan and generated paths.
    try:
        paths.project_root(payload.project)
        task = await agent.create_task(AgentStart(
            project=payload.project, instruction=payload.instruction))
    except (paths.FileToolError, AgentError) as exc:
        raise AutoError(str(exc), exc.status) from exc
    run = {
        "id": uuid.uuid4().hex, "stage8_task_id": task["id"],
        "project": payload.project, "instruction": payload.instruction,
        "test_preset": payload.test_preset, "test_target": payload.test_target,
        "status": "awaiting_scope_approval", "note": "Review the plan and first diff before authorizing.",
        "granted": False, "applied_bytes": 0, "events": [],
        "created_at": database.now(), "updated_at": database.now(),
    }
    _validate_plan(run, task)
    _validate_proposal(run, task)
    run["reviewed_fingerprint"] = _fingerprint(run, task)
    _save(run, note="Plan ready. No files have been written by Stage 9.")
    return _summary(run)


async def authorize(run_id: str, fingerprint: str) -> dict:
    global _ACTIVE, _WORKER
    async with _START_LOCK:
        run = database.get(run_id)
        if run["status"] != "awaiting_scope_approval":
            raise AutoError("Run is not awaiting scope authorization", 409)
        if _ACTIVE is not None:
            raise AutoError("Another Stage 9 run is active", 409)
        task = _stage8_task(run)
        _validate_plan(run, task)
        if task["status"] == "awaiting_edit_approval":
            _validate_proposal(run, task)
        if fingerprint != run["reviewed_fingerprint"] or fingerprint != _fingerprint(run, task):
            raise AutoError("Reviewed plan or preview changed; review again", 409)
        run["granted"] = True
        _save(run, "running", "Scoped automation authorized for this one run and project.")
        _ACTIVE = run_id
        _WORKER = asyncio.create_task(_worker(run_id), name=f"autopilot-{run_id}")
    return get_run(run_id)


def _stop_requested(run_id: str) -> bool:
    return database.get(run_id)["status"] == "cancel_requested"


async def _worker(run_id: str) -> None:
    global _ACTIVE, _WORKER
    try:
        await _execute(run_id)
    except asyncio.CancelledError:
        run = database.get(run_id)
        _save(run, "paused_restart", "Worker interrupted. Review and re-authorize before resuming.")
        raise
    except Exception as exc:
        run = database.get(run_id)
        _save(run, "needs_review", f"Automation stopped safely: {str(exc)[:300]}")
    finally:
        async with _START_LOCK:
            if _ACTIVE == run_id:
                _ACTIVE = None
                _WORKER = None
        run = database.get(run_id)
        if run["status"] == "cancel_requested":
            _save(run, "cancelled", "Run cancelled. Previous applied edits remain available for review.")


async def _execute(run_id: str) -> None:
    draft_retries = 0
    while True:
        run = database.get(run_id)
        task = _stage8_task(run)
        if _stop_requested(run_id):
            if task["status"] == "running_tests":
                try:
                    agent.cancel_test(task["id"])
                except (AgentError, sandbox_cfg.SandboxError):
                    pass
            _save(run, "cancelled", "Cancelled by user. Already-applied edits remain in the project.")
            return
        status = task["status"]
        if status == "awaiting_edit_approval":
            size = _validate_proposal(run, task)
            # Stage 5 revalidates path and file SHA and creates backups on replacement.
            try:
                await agent.approve_edit(task["id"])
            except AgentError as exc:
                # An edit may have succeeded but a subsequent draft failed.
                refreshed = _stage8_task(run)
                if len(refreshed.get("edits", [])) > len(task.get("edits", [])):
                    run["applied_bytes"] += size
                    _save(run, note="File applied, but next draft requires review.")
                raise AutoError(str(exc), exc.status) from exc
            run["applied_bytes"] += size
            _save(run, note=f"Applied approved-scope edit: {task['proposal']['path']}")
        elif status == "draft_error":
            if draft_retries >= 1:
                raise AutoError("Repeated drafting error; review task in Stage 8", 409)
            draft_retries += 1
            await agent.retry_draft(task["id"])
            _save(run, note="Retried interrupted draft")
        elif status == "awaiting_test_selection":
            try:
                agent.prepare_test(task["id"], AgentTest(
                    preset=run["test_preset"], target=run["test_target"]))
            except AgentError as exc:
                raise AutoError(f"Cannot prepare Docker verification: {exc}", exc.status) from exc
            _save(run, note=f"Prepared Docker verification: {run['test_preset']}")
        elif status == "awaiting_test_approval":
            try:
                agent.approve_test(task["id"])
            except AgentError as exc:
                raise AutoError(f"Docker execution was not started: {exc}", exc.status) from exc
            _save(run, note="Sandbox verification started")
        elif status == "running_tests":
            started = asyncio.get_running_loop().time()
            while True:
                if _stop_requested(run_id):
                    break
                refreshed = _stage8_task(run)
                if refreshed["status"] != "running_tests":
                    break
                if asyncio.get_running_loop().time() - started >= MAX_POLL_SECONDS:
                    try:
                        agent.cancel_test(task["id"])
                    except (AgentError, sandbox_cfg.SandboxError):
                        pass
                    raise AutoError("Docker run exceeded polling safety limit", 504)
                await asyncio.sleep(POLL_INTERVAL)
        elif status == "test_failed":
            if task.get("repairs", 0) >= MAX_REPAIRS:
                _save(run, "needs_review", "Verification failed after two automatic repair attempts.")
                return
            try:
                await agent.prepare_repair(task["id"])
            except AgentError as exc:
                raise AutoError(f"Automatic repair could not be drafted: {exc}", exc.status) from exc
            _save(run, note=f"Drafted automatic repair #{task.get('repairs', 0) + 1}")
        elif status == "verified":
            _save(run, "verified", "Selected Docker verification passed. Review the application manually.")
            return
        elif status == "completed_unverified":
            _save(run, "needs_review", "Stage 8 task ended without verification")
            return
        else:
            raise AutoError(f"Unexpected Stage 8 status {status!r}; manual review required", 409)
        await asyncio.sleep(0)   # Yield so cancel/status endpoints can be serviced.


def cancel(run_id: str) -> dict:
    with _STATE_LOCK:
        run = database.get(run_id)
        return _cancel_locked(run)


def _cancel_locked(run: dict) -> dict:
    run_id = run["id"]
    if run["status"] == "awaiting_scope_approval":
        _save(run, "cancelled", "Run cancelled before authorization; no edits applied.")
    elif run["status"] == "running":
        _save(run, "cancel_requested", "Cancellation requested. Docker stop can take a moment.")
        task = _stage8_task(run)
        if task["status"] == "running_tests":
            try:
                agent.cancel_test(task["id"])
            except (AgentError, sandbox_cfg.SandboxError):
                pass
    elif run["status"] in {"paused_restart", "needs_review"}:
        _save(run, "cancelled", "Run closed. Already-applied edits remain in the project.")
    else:
        raise AutoError("Run is not cancellable", 409)
    return get_run(run_id)


async def rearm(run_id: str) -> dict:
    """Prepare a human-reviewed restart. Never silently resume after a crash."""
    run = database.get(run_id)
    if run["status"] not in {"paused_restart", "needs_review"}:
        raise AutoError("Only interrupted or paused runs can be prepared again", 409)
    task = _stage8_task(run)
    status = task["status"]
    try:
        return await _rearm_task(run, task, status)
    except AgentError as exc:
        raise AutoError(str(exc), exc.status) from exc


async def _rearm_task(run: dict, task: dict, status: str) -> dict:
    if status == "awaiting_edit_approval":
        task = agent.refresh_edit(task["id"])
    elif status == "draft_error":
        task = await agent.retry_draft(task["id"])
    elif status == "awaiting_test_approval":
        task = agent.refresh_test(task["id"])
    elif status == "running_tests":
        raise AutoError("A Docker job is still recorded as active. Inspect Stage 7/8 before resuming", 409)
    elif status not in {"awaiting_test_selection", "test_failed", "verified"}:
        raise AutoError("This Stage 8 task cannot be resumed automatically", 409)
    _validate_plan(run, task)
    if task["status"] == "awaiting_edit_approval":
        _validate_proposal(run, task)
    run["reviewed_fingerprint"] = _fingerprint(run, task)
    run["granted"] = False
    _save(run, "awaiting_scope_approval", "Review updated state and authorize again to resume.")
    return _summary(run)
