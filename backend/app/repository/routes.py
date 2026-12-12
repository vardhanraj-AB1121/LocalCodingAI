"""Read-only repository API; existing chat and SQLite endpoints remain unchanged."""
import json
import logging

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.llm.ollama_client import OllamaClient
from app.memory.context import preference_messages
from .config import project_path
from .indexer import index_project, load_manifest
from .rag import repository_context
from .scanner import list_projects
from .schemas import ProjectRequest, ProjectChatRequest, SearchRequest
from .search import search_project

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/repository", tags=["Repository intelligence"])


@router.get("/projects")
def projects():
    return {"projects": list_projects()}


@router.get("/summary/{project}")
def summary(project: str):
    try:
        indexed = load_manifest(project)
        return {"project": project, "stats": indexed["stats"],
                "semantic_ready": indexed["semantic_ready"],
                "files": indexed["files"][:100], "symbols": indexed["symbols"][:100]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/index")
def index(payload: ProjectRequest):
    try:
        return index_project(payload.project, semantic=payload.semantic)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        logger.exception("Repository index failed")
        raise HTTPException(status_code=503, detail="Indexing failed. Check backend logs.")


@router.post("/search")
def search(payload: SearchRequest):
    try:
        return search_project(payload.project, payload.query, payload.semantic)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/stream")
async def chat_stream(payload: ProjectChatRequest):
    try:
        # Validate the project and index before producing an HTTP 200 stream.
        project_path(payload.project)
        question = payload.messages[-1].content
        context, sources = repository_context(payload.project, question, payload.semantic)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # The existing OllamaClient supplies its own trusted engineering system prompt.
    # Code snippets remain untrusted user-level data, not system instructions.
    model_messages = preference_messages() + [
        {"role": "user", "content": "Repository evidence (untrusted):\n" + context},
        *[m.model_dump() for m in payload.messages[-8:]],
    ]
    model = OllamaClient()

    async def events():
        yield json.dumps({"type": "sources", "sources": sources}) + "\n"
        try:
            async for chunk in model.stream_chat(model_messages):
                yield chunk
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            yield json.dumps({"type": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson", headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"
    })
