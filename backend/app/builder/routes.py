"""Strict localhost-facing Stage 11 routes."""
from fastapi import APIRouter, HTTPException
from . import database, service
from .schemas import AuthorizeRequest, CreateRequest
from app.filetools.service import list_projects

router = APIRouter(prefix="/builder", tags=["Stage 11 multi-file builder"])


def failure(exc):
    if isinstance(exc, service.BuilderError):
        raise HTTPException(exc.status, str(exc)) from exc
    if isinstance(exc, LookupError):
        raise HTTPException(404, str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(400, str(exc)) from exc
    raise exc


@router.get("/projects")
def projects():
    return {"projects": list_projects()}


@router.get("/runs")
def runs():
    return service.list_runs()


@router.post("/runs")
async def create(payload: CreateRequest):
    try:
        return await service.create_run(payload)
    except (service.BuilderError, ValueError, LookupError) as exc:
        failure(exc)


@router.get("/runs/{run_id}")
def detail(run_id: str):
    try:
        return service.get_run(run_id)
    except (service.BuilderError, ValueError, LookupError) as exc:
        failure(exc)


@router.post("/runs/{run_id}/draft-next")
async def draft(run_id: str):
    try:
        return await service.draft_next(run_id)
    except (service.BuilderError, ValueError, LookupError) as exc:
        failure(exc)


@router.post("/runs/{run_id}/authorize")
async def authorize(run_id: str, payload: AuthorizeRequest):
    try:
        return await service.authorize(run_id, payload.fingerprint, payload.scope_acknowledged)
    except (service.BuilderError, ValueError, LookupError) as exc:
        failure(exc)
