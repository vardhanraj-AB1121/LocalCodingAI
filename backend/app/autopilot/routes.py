"""Local-only Stage 9 API; no arbitrary shell or file-write endpoint."""
from fastapi import APIRouter, HTTPException
from . import database, service
from .schemas import CreateRun, AuthorizeRun

router = APIRouter(prefix="/autopilot", tags=["Bounded autonomous agent (Stage 9)"])


def fail(exc: Exception):
    if isinstance(exc, service.AutoError):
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


@router.get("/runs")
def runs():
    return service.list_runs()


@router.post("/runs")
async def create(payload: CreateRun):
    try:
        return await service.create_run(payload)
    except (service.AutoError, ValueError, LookupError) as exc:
        fail(exc)


@router.get("/runs/{run_id}")
def detail(run_id: str):
    try:
        return service.get_run(run_id)
    except (service.AutoError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/runs/{run_id}/authorize")
async def authorize(run_id: str, payload: AuthorizeRun):
    try:
        return await service.authorize(run_id, payload.reviewed_fingerprint)
    except (service.AutoError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str):
    try:
        return service.cancel(run_id)
    except (service.AutoError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/runs/{run_id}/rearm")
async def rearm(run_id: str):
    try:
        return await service.rearm(run_id)
    except (service.AutoError, ValueError, LookupError) as exc:
        fail(exc)
