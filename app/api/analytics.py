import logging
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from app.auth.dependencies import require_admin
from app.core.database import (
    get_analytics_overview,
    get_analytics_conversations,
    get_conversation_usage,
    get_provider_breakdown,
)

logger = logging.getLogger("analytics_api")
router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[Depends(require_admin)])


@router.get("/overview")
async def get_overview():
    """Returns aggregated KPI metrics: total costs, per-modality costs, token volumes and rates."""
    try:
        data = await get_analytics_overview()
        return data
    except Exception as e:
        logger.error(f"Failed to fetch analytics overview: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/conversations")
async def list_conversations_analytics(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Returns conversation session-level summaries and costs."""
    try:
        conversations = await get_analytics_conversations(limit=limit, offset=offset)
        return {"conversations": conversations}
    except Exception as e:
        logger.error(f"Failed to fetch conversation analytics: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/conversations/{session_id}")
async def get_conversation_drilldown(session_id: str):
    """Returns every granular provider API request and response recorded for a conversation."""
    try:
        records = await get_conversation_usage(session_id)
        return {
            "conversation_id": session_id,
            "record_count": len(records),
            "records": records,
        }
    except Exception as e:
        logger.error(f"Failed to fetch conversation drilldown for {session_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/breakdown")
async def get_breakdown():
    """Returns breakdown by provider, service type, and model ID."""
    try:
        breakdown = await get_provider_breakdown()
        return {"breakdown": breakdown}
    except Exception as e:
        logger.error(f"Failed to fetch provider breakdown: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

