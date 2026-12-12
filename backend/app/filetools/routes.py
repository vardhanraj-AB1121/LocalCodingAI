"""Stage 5 API: inspect files and apply human-approved changes only."""
import logging

from fastapi import APIRouter, HTTPException, Query

from . import service
from .config import FileToolError
from .schemas import PreviewRequest, ApplyRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/files", tags=["File workspace (Stage 5)"])


def fail(exc: FileToolError):
    raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/projects")
def projects():
    return {"projects": service.list_projects()}


@router.get("/tree/{project}")
def tree(project: str, path: str = Query(default="", max_length=350)):
    try:
        return service.list_directory(project, path)
    except FileToolError as exc:
        fail(exc)
    except OSError:
        logger.exception("File tree failed")
        raise HTTPException(500, "Cannot list the directory")


@router.get("/read/{project}")
def read(project: str, path: str = Query(min_length=1, max_length=350)):
    try:
        return service.read_file(project, path)
    except FileToolError as exc:
        fail(exc)
    except OSError:
        logger.exception("File read failed")
        raise HTTPException(500, "Cannot read the file")


@router.post("/preview")
def make_preview(payload: PreviewRequest):
    try:
        return service.preview(payload)
    except FileToolError as exc:
        fail(exc)
    except OSError:
        logger.exception("File preview failed")
        raise HTTPException(500, "Cannot preview the file change")


@router.post("/apply")
def apply_preview(payload: ApplyRequest):
    try:
        return service.apply(payload.token)
    except FileToolError as exc:
        fail(exc)
    except OSError:
        logger.exception("File update failed")
        raise HTTPException(500, "File operation failed; check the backup directory")
