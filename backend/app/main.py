"""FastAPI: Stage 1 model endpoints + Stage 3 SQLite memory."""
import json
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from app.config import MODEL_NAME
from app.schemas import ChatRequest, ChatResponse
from app.llm.ollama_client import OllamaClient
from app.memory.database import init_db
from app.memory.context import preference_messages
from app.memory.routes import router as memory_router
from app.repository.routes import router as repository_router
from app.filetools.routes import router as filetools_router
from app.terminal.routes import router as terminal_router
from app.sandbox.routes import router as sandbox_router
from app.agents.routes import router as agent_router
from app.autopilot.routes import router as autopilot_router
from app.builder.routes import router as builder_router
from app.selfrepair.routes import router as selfrepair_router
from app.projectcontext.routes import router as context_router
from app.modelperformance.routes import router as performance_router
from app.release.routes import router as release_router
from app.unified.routes import router as unified_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="LocalCodingAI",
    description="Personal Local AI Coding Assistant",
    version="0.3.0",
    lifespan=lifespan,
)
app.include_router(memory_router)
app.include_router(repository_router)
app.include_router(filetools_router)
app.include_router(terminal_router)
app.include_router(sandbox_router)
app.include_router(agent_router)
app.include_router(autopilot_router)
app.include_router(builder_router)
app.include_router(selfrepair_router)
app.include_router(context_router)
app.include_router(performance_router)
app.include_router(release_router)
app.include_router(unified_router)
ollama = OllamaClient()


@app.get("/")
async def root():
    return {
        "application": "LocalCodingAI",
        "version": "0.3.0",
        "status": "running",
    }


@app.get("/health")
async def health():
    try:
        installed_models = await ollama.health_check()
        return {
            "backend": "running",
            "ollama": "connected",
            "configured_model": MODEL_NAME,
            "model_installed": MODEL_NAME in installed_models,
            "installed_models": installed_models,
        }
    except httpx.HTTPError:
        return {
            "backend": "running",
            "ollama": "disconnected",
            "configured_model": MODEL_NAME,
            "model_installed": False,
            "installed_models": [],
        }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    messages = preference_messages() + [
        message.model_dump() for message in request.messages
    ]
    try:
        return await ollama.chat(messages)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Ollama communication failed: {exc}") from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Invalid Ollama response: {exc}") from exc


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    messages = preference_messages() + [
        message.model_dump() for message in request.messages
    ]

    async def generate():
        try:
            async for chunk in ollama.stream_chat(messages):
                yield chunk
        except (httpx.HTTPError, ValueError) as exc:
            yield json.dumps({"type": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(generate(), media_type="application/x-ndjson")
