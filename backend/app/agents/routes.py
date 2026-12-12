"""Human-approved engineering-agent API; mounted separately from Stages 1–7."""
from fastapi import APIRouter, HTTPException
from . import database, service
from .graph import AgentError
from .schemas import StartRequest, TestRequest

router = APIRouter(prefix="/agent", tags=["Engineering agent (Stage 8)"])


def fail(exc: Exception):
    if isinstance(exc, AgentError):
        raise HTTPException(exc.status, str(exc)) from exc
    if isinstance(exc, LookupError):
        raise HTTPException(404, str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(400, str(exc)) from exc
    raise exc


@router.get("/projects")
def projects():
    from app.filetools.service import list_projects
    return {"projects": list_projects()}


@router.get("/tasks")
def tasks():
    return {"tasks": service.list_tasks()}


@router.post("/tasks")
async def create(payload: StartRequest):
    try:
        return await service.create_task(payload)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.get("/tasks/{task_id}")
def task(task_id: str):
    try:
        return service.get_task(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/refresh-edit")
def refresh_edit(task_id: str):
    try:
        return service.refresh_edit(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/approve-edit")
async def approve_edit(task_id: str):
    try:
        return await service.approve_edit(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/retry-draft")
async def retry_draft(task_id: str):
    try:
        return await service.retry_draft(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/prepare-test")
def prepare_test(task_id: str, payload: TestRequest):
    try:
        return service.prepare_test(task_id, payload)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/approve-test")
def approve_test(task_id: str):
    try:
        return service.approve_test(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/refresh-test")
def refresh_test(task_id: str):
    try:
        return service.refresh_test(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/repair")
async def repair(task_id: str):
    try:
        return await service.prepare_repair(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/cancel-test")
def cancel_test(task_id: str):
    try:
        return service.cancel_test(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/tasks/{task_id}/finish-unverified")
def finish_unverified(task_id: str):
    try:
        return service.finish_unverified(task_id)
    except (AgentError, ValueError, LookupError) as exc:
        fail(exc)
