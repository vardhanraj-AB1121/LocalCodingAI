"""Read-only Stage 15 integration and security report."""
from fastapi import APIRouter, Request
from .service import report

router = APIRouter(prefix="/control", tags=["Stage 15 local control center"])


@router.get("/report")
async def control_report(request: Request):
    return await report(request.app)
