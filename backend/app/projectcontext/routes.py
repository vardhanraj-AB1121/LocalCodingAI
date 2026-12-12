"""Stage 13 API. Inventory and questions are read-only; notes require explicit action."""
from fastapi import APIRouter, HTTPException

from . import service
from .schemas import AskRequest, IndexRequest, NoteRequest

router = APIRouter(prefix="/context", tags=["Stage 13 project intelligence"])


def fail(exc: Exception):
    if isinstance(exc, service.ContextError):
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise exc


@router.get('/projects')
def projects():
    return service.projects()


@router.get('/project/{project}')
def overview(project: str):
    try:
        return service.overview(project)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.post('/index')
def index(payload: IndexRequest):
    try:
        return service.index(payload.project)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.get('/brief/{project}')
def brief(project: str):
    try:
        return service.brief(project)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.get('/timeline/{project}')
def timeline(project: str):
    try:
        return service.timeline(project)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.get('/notes/{project}')
def notes(project: str):
    try:
        return service.notes(project)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.post('/notes')
def add_note(payload: NoteRequest):
    try:
        return service.add_note(payload)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.delete('/notes/{project}/{note_id}')
def delete_note(project: str, note_id: int):
    try:
        return service.delete_note(project, note_id)
    except (service.ContextError, ValueError) as exc:
        fail(exc)


@router.post('/ask')
async def ask(payload: AskRequest):
    try:
        return await service.ask(payload)
    except (service.ContextError, ValueError) as exc:
        fail(exc)
