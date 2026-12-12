"""Stage 14 local model performance API; does not modify Ollama settings."""
from fastapi import APIRouter, HTTPException

from . import service
from .schemas import BenchmarkRequest

router = APIRouter(prefix="/performance", tags=["Stage 14 GPU/model performance"])


@router.get("/health")
async def health():
    return await service.diagnostics()


@router.get("/history")
def history():
    return service.benchmark_history()


@router.post("/benchmark")
async def benchmark(payload: BenchmarkRequest):
    try:
        return await service.benchmark(payload)
    except service.PerformanceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
