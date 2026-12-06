"""app/api/internal_router.py - Internal semantic routing endpoint.

Provides POST /api/internal-route for low-latency out-of-process semantic routing from livekit_worker.
"""

import logging
from typing import Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.internal_service import require_internal_service
from app.core.semantic_router import get_semantic_router

logger = logging.getLogger("internal_router")
router = APIRouter(prefix="/api", tags=["InternalRouting"], dependencies=[Depends(require_internal_service)])


class InternalRouteRequest(BaseModel):
    query: str
    last_assistant_message: Optional[str] = None
    session_id: Optional[str] = None


class InternalRouteResponse(BaseModel):
    matched: bool
    route: str = "rag"
    intent: Optional[str] = None
    score: float = 0.0
    contrast_score: float = 0.0
    detected_language: str = "en"
    response: Optional[str] = None
    reason: Optional[str] = None
    matched_exemplar: Optional[str] = None


@router.post("/internal-route", response_model=InternalRouteResponse)
async def internal_route_endpoint(payload: InternalRouteRequest):
    sr = get_semantic_router()
    result = sr.route(
        query=payload.query,
        last_assistant_message=payload.last_assistant_message
    )
    return InternalRouteResponse(
        matched=result.matched,
        route=result.route,
        intent=result.intent,
        score=result.score,
        contrast_score=result.contrast_score,
        detected_language=result.detected_language,
        response=result.response,
        reason=result.reason,
        matched_exemplar=result.matched_exemplar,
    )
