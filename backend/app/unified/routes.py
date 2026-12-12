"""Dedicated localhost API for unified single-window autonomous coding."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from . import database, service
from .schemas import (ProjectCreate, GrantRequest, ConversationCreate,
                      SendRequest, CancelRequest)

router = APIRouter(prefix='/unified', tags=['Unified autonomous coding'])


def fail(error):
    if isinstance(error, service.UnifiedError):
        raise HTTPException(error.status, detail=str(error)) from error
    if isinstance(error, LookupError):
        raise HTTPException(404, detail=str(error)) from error
    if isinstance(error, ValueError):
        raise HTTPException(422, detail=str(error)) from error
    raise error


@router.get('/projects')
def projects():
    return service.list_projects()


@router.post('/projects')
def create_project(body: ProjectCreate):
    try:
        return service.create_project(body.name)
    except (service.UnifiedError, ValueError) as error:
        fail(error)


@router.post('/grant')
def grant(body: GrantRequest):
    try:
        return service.grant(body.project, body.acknowledged)
    except (service.UnifiedError, ValueError) as error:
        fail(error)


@router.get('/conversations')
def conversations():
    return {'conversations': database.list_conversations()}


@router.post('/conversations')
def create_conversation(body: ConversationCreate):
    try:
        return service.new_conversation(body.project)
    except (service.UnifiedError, LookupError) as error:
        fail(error)


@router.get('/conversations/{conversation_id}')
def conversation(conversation_id: str):
    try:
        return service.detail_conversation(conversation_id)
    except (LookupError, ValueError) as error:
        fail(error)


@router.post('/send')
async def send(body: SendRequest):
    try:
        return await service.send(body)
    except (service.UnifiedError, LookupError, ValueError) as error:
        fail(error)


@router.get('/runs/{run_id}')
def run(run_id: str):
    try:
        return service.get_run(run_id)
    except (LookupError, ValueError) as error:
        fail(error)


@router.post('/runs/{run_id}/cancel')
async def cancel(run_id: str, body: CancelRequest):
    try:
        return await service.cancel(run_id, body.grant_token)
    except (service.UnifiedError, LookupError, ValueError) as error:
        fail(error)


@router.get('/runs/{run_id}/file')
def file(run_id: str, path: str = Query(min_length=1, max_length=350)):
    try:
        return service.read_file(run_id, path)
    except (service.UnifiedError, LookupError, ValueError) as error:
        fail(error)


@router.get('/artifacts/{run_id}')
def artifact(run_id: str, key: str = Query(min_length=20, max_length=100)):
    try:
        file_path = service.artifact(run_id, key)
        return FileResponse(file_path, media_type='application/zip',
                            filename=f'{database.get_run(run_id)["project"]}.zip',
                            headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
    except (service.UnifiedError, LookupError, ValueError) as error:
        fail(error)
