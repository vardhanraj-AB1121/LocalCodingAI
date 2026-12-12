"""Stage 12 localhost-only API, independent of previous stage routes."""
from fastapi import APIRouter, HTTPException

from . import service
from .schemas import AuthorizeRequest, CreateRequest

router = APIRouter(prefix="/repair", tags=["Stage 12 self-repair"])


def fail(exc: Exception):
    if isinstance(exc, service.RepairError):
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise exc


@router.get("/projects")
def projects():
    return service.list_projects()


@router.get("/files/{project}")
def files(project: str):
    try:
        return service.list_paths(project)
    except (service.RepairError, ValueError) as exc:
        fail(exc)


@router.get("/runs")
def runs():
    return service.list_runs()


@router.post("/runs")
def create(payload: CreateRequest):
    try:
        return service.create_run(payload)
    except (service.RepairError, ValueError) as exc:
        fail(exc)


@router.get("/runs/{run_id}")
def detail(run_id: str):
    try:
        return service.get_run(run_id)
    except (service.RepairError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/runs/{run_id}/authorize")
async def authorize(run_id: str, payload: AuthorizeRequest):
    try:
        return await service.authorize(run_id, payload.fingerprint, payload.scope_acknowledged)
    except (service.RepairError, ValueError, LookupError) as exc:
        fail(exc)


@router.post("/runs/{run_id}/cancel")
async def cancel(run_id: str):
    try:
        return await service.cancel(run_id)
    except (service.RepairError, ValueError, LookupError) as exc:
        fail(exc)
