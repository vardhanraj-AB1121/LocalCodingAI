"""Stage 8 supervised workflow. No model-controlled file writes or host shell.

Every write uses Stage 5's preview/apply token and every verification uses
Stage 7's Docker preview/apply token. State is stored in a separate SQLite DB.
"""
from __future__ import annotations
import asyncio
import uuid

from app.filetools import config as paths
from app.filetools import service as files
from app.filetools.schemas import PreviewRequest as FilePreview
from app.sandbox import config as sandbox_cfg
from app.sandbox import service as sandbox
from . import database
from .graph import AgentError, continuation_graph, planning_graph
from .schemas import StartRequest, TestRequest

_MODEL_LOCK = asyncio.Lock()  # Model is single-request on a 4 GB RTX 3050.


def _file_preview(task: dict, proposal: dict) -> None:
    try:
        prepared = files.preview(FilePreview(
            project=task["project"], path=proposal["path"],
            operation=proposal["operation"], content=proposal["content"]
        ))
    except paths.FileToolError as exc:
        raise AgentError(str(exc), exc.status) from exc
    task["proposal"] = proposal
    task["edit_preview"] = prepared
    task["test_preview"] = None
    task["status"] = "awaiting_edit_approval"
    database.save(task)


async def create_task(payload: StartRequest) -> dict:
    try:
        paths.project_root(payload.project)
    except paths.FileToolError as exc:
        raise AgentError(str(exc), exc.status) from exc
    async with _MODEL_LOCK:
        state = await planning_graph().ainvoke({
            "project": payload.project,
            "instruction": payload.instruction,
        })
    task = {
        "id": uuid.uuid4().hex, "project": payload.project,
        "instruction": payload.instruction, "summary": state.get("summary", ""),
        "steps": state["steps"], "index": 0, "edits": [],
        "proposal": None, "edit_preview": None, "test_preview": None,
        "test_spec": None, "job_id": None, "job": None,
        "repairs": 0, "repair_mode": False, "status": "drafting",
        "created_at": database.now(), "updated_at": database.now(),
    }
    # Store before preview so a failed preview can be retried after a restart.
    database.save(task)
    try:
        _file_preview(task, state["proposal"])
    except Exception:
        task["status"] = "draft_error"
        database.save(task)
        raise
    return task


async def _next_draft(task: dict, *, repair: bool = False, error_log: str = "") -> dict:
    index = task["index"]
    steps = task["steps"]
    if repair:
        if not task["edits"]:
            raise AgentError("No applied file to repair", 409)
        path = task["edits"][-1]["path"]
        steps = [{"path": path, "operation": "replace", "purpose": "Correct the failing verification"}]
        index = 0
    async with _MODEL_LOCK:
        state = await continuation_graph().ainvoke({
            "project": task["project"], "instruction": task["instruction"],
            "steps": steps, "index": index, "error_log": error_log,
        })
    _file_preview(task, state["proposal"])
    return task


async def approve_edit(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] != "awaiting_edit_approval":
        raise AgentError("Task is not awaiting a file edit approval", 409)
    try:
        outcome = files.apply(task["edit_preview"]["token"])
    except paths.FileToolError as exc:
        raise AgentError(f"File approval expired or changed: {exc}. Refresh the preview.", exc.status) from exc
    task["edits"].append(outcome)
    task["edit_preview"] = None
    task["proposal"] = None
    repair_mode = task["repair_mode"]
    task["repair_mode"] = False
    if not repair_mode:
        task["index"] += 1
    task["status"] = "awaiting_test_selection" if repair_mode or task["index"] >= len(task["steps"]) else "drafting"
    database.save(task)  # Persist the applied change before any further model call.
    if task["status"] == "drafting":
        try:
            await _next_draft(task)
        except Exception:
            task["status"] = "draft_error"  # User can retry, without double-applying file edits.
            database.save(task)
            raise
    return task


async def retry_draft(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] != "draft_error":
        raise AgentError("There is no pending draft to retry", 409)
    await _next_draft(task)
    return task


def refresh_edit(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] != "awaiting_edit_approval" or not task.get("proposal"):
        raise AgentError("No edit proposal available for refresh", 409)
    _file_preview(task, task["proposal"])
    return task


def prepare_test(task_id: str, payload: TestRequest) -> dict:
    task = database.get(task_id)
    if task["status"] not in {"awaiting_test_selection", "awaiting_test_approval"}:
        raise AgentError("Complete and approve the file changes before testing", 409)
    try:
        proposed = sandbox.preview(task["project"], payload.preset, payload.target)
    except sandbox_cfg.SandboxError as exc:
        raise AgentError(str(exc), exc.status) from exc
    task["test_preview"] = proposed
    task["test_spec"] = payload.model_dump()
    task["status"] = "awaiting_test_approval"
    database.save(task)
    return task


def approve_test(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] != "awaiting_test_approval":
        raise AgentError("No Docker execution pending approval", 409)
    try:
        job = sandbox.apply(task["test_preview"]["token"])
    except sandbox_cfg.SandboxError as exc:
        raise AgentError(str(exc), exc.status) from exc
    task["job_id"] = job["id"]
    task["job"] = job
    task["status"] = "running_tests"
    task["test_preview"] = None
    database.save(task)
    return task


def refresh_test(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] != "awaiting_test_approval" or not task.get("test_spec"):
        raise AgentError("No Docker preview to refresh", 409)
    return prepare_test(task_id, TestRequest(**task["test_spec"]))


def get_task(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] == "running_tests" and task["job_id"]:
        try:
            job = sandbox.job_detail(task["job_id"])
        except sandbox_cfg.SandboxError:
            # Existing job logs may not yet be available after an interrupted restart.
            return task
        task["job"] = job
        if job["status"] not in {"queued", "running"}:
            task["status"] = "verified" if job["status"] == "completed" else "test_failed"
        database.save(task)
    return task


def list_tasks() -> list[dict]:
    return database.list_tasks()


async def prepare_repair(task_id: str) -> dict:
    task = get_task(task_id)
    if task["status"] != "test_failed":
        raise AgentError("Only failed verifications can be repaired", 409)
    if task["repairs"] >= 2:
        raise AgentError("Maximum of two repair attempts reached", 409)
    if not task.get("edits"):
        raise AgentError("No file changes available to repair", 409)
    log = (task.get("job") or {}).get("output", "")[-1000:]
    task["repairs"] += 1
    task["repair_mode"] = True
    task["status"] = "repair_drafting"
    database.save(task)
    try:
        await _next_draft(task, repair=True, error_log=log)
    except Exception:
        task["status"] = "test_failed"
        task["repair_mode"] = False
        database.save(task)
        raise
    return task


def cancel_test(task_id: str) -> dict:
    task = get_task(task_id)
    if task["status"] != "running_tests" or not task.get("job_id"):
        raise AgentError("No running Docker job to stop", 409)
    try:
        sandbox.cancel_job(task["job_id"])
    except sandbox_cfg.SandboxError as exc:
        raise AgentError(str(exc), exc.status) from exc
    return task


def finish_unverified(task_id: str) -> dict:
    task = database.get(task_id)
    if task["status"] not in {"awaiting_test_selection", "test_failed"}:
        raise AgentError("Cannot mark this task unverified now", 409)
    task["status"] = "completed_unverified"
    database.save(task)
    return task
