import os
import json
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.auth.dependencies import require_admin
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.services.local_llm_service import (
    validate_and_normalize_local_url,
    get_system_hardware_profile,
    get_ollama_status,
    get_local_server_status,
    auto_detect_local_servers,
    stream_ollama_pull,
    test_local_connection,
    LocalSSRFError
)

logger = logging.getLogger("api_local_llm")
router = APIRouter(prefix="/api/local-llm", tags=["Local LLM"], dependencies=[Depends(require_admin)])

CATALOG_PATH = Path(__file__).resolve().parent.parent / "config" / "local_model_catalog.json"


class PullModelRequest(BaseModel):
    model: str = Field(..., description="Model name or tag to pull (e.g. 'qwen3.5:4b' or 'qwen3-embedding:0.6b')")
    url: Optional[str] = Field(None, description="Optional local Ollama base URL override")


class TestConnectionRequest(BaseModel):
    runtime: Optional[str] = Field(None, description="Local runtime type ('ollama', 'lmstudio', 'llamacpp', 'vllm')")
    url: Optional[str] = Field(None, description="Local base URL")
    model: Optional[str] = Field(None, description="Model to test with a 10-token probe")
    api_key: Optional[str] = Field(None, description="Optional API key for protected endpoints")


@router.get("/catalog")
async def get_local_catalog():
    """
    Returns the curated catalog of recommended local chat, embedding, and reranking models,
    combined with the host system's hardware profile and recommended preset.
    """
    catalog_data: Dict[str, Any] = {}
    if CATALOG_PATH.exists():
        try:
            with open(CATALOG_PATH, "r", encoding="utf-8") as f:
                catalog_data = json.load(f)
        except Exception as e:
            logger.error(f"Failed to read local model catalog from {CATALOG_PATH}: {e}")

    hardware_profile = get_system_hardware_profile()

    return {
        "status": "ok",
        "catalog": catalog_data,
        "hardware": hardware_profile,
        "current_config": {
            "llm_provider": settings.effective_llm_provider,
            "voice_provider": settings.effective_voice_provider,
            "local_url": settings.LOCAL_LLM_URL,
            "local_model": settings.LOCAL_LLM_MODEL,
            "local_runtime": settings.LOCAL_CHAT_RUNTIME,
            "disable_thinking": settings.LOCAL_DISABLE_THINKING,
            "scrub_think_tags": settings.LOCAL_SCRUB_THINK_TAGS,
            "offline_embed_model": settings.OFFLINE_EMBED_MODEL,
            "offline_rerank_enabled": settings.OFFLINE_RERANK_ENABLED,
            "offline_rerank_model": settings.OFFLINE_RERANK_MODEL,
            "offline_rerank_threshold": settings.OFFLINE_RERANK_THRESHOLD,
        }
    }


@router.get("/status")
async def get_local_status(
    url: Optional[str] = Query(None, description="Optional local LLM base URL"),
    runtime: Optional[str] = Query(None, description="Optional local runtime ('ollama', 'llamacpp', etc.)"),
    api_key: Optional[str] = Query(None, description="Optional API key for protected endpoints")
):
    """
    Queries the status of the local LLM server (defaults to configured LOCAL_LLM_URL, LOCAL_CHAT_RUNTIME, and LOCAL_LLM_API_KEY).
    """
    try:
        status_info = await get_local_server_status(runtime=runtime, base_url=url, api_key=api_key)
        return status_info
    except LocalSSRFError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.warning(f"Error querying local LLM status: {e}")
        return {
            "online": False,
            "version": "",
            "models": [],
            "running_models": [],
            "error": str(e),
            "base_url": url or settings.LOCAL_LLM_URL or "http://127.0.0.1:11434"
        }


@router.post("/detect")
async def detect_local_servers():
    """
    Probes common local ports in parallel to discover active Ollama, LM Studio,
    llama.cpp, and vLLM servers running on loopback.
    """
    servers = await auto_detect_local_servers()
    return {
        "status": "ok",
        "count": len(servers),
        "servers": servers
    }


@router.post("/pull")
async def pull_local_model(payload: PullModelRequest):
    """
    Initiates model download via Ollama /api/pull, returning a streaming SSE response.
    """
    target_url = payload.url or settings.LOCAL_LLM_URL or "http://127.0.0.1:11434"
    try:
        validate_and_normalize_local_url(target_url, require_v1=False)
    except LocalSSRFError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    return StreamingResponse(
        stream_ollama_pull(payload.model, target_url),
        media_type="text/event-stream"
    )


@router.post("/test")
async def test_connection(payload: TestConnectionRequest):
    """
    Tests local connection, measures token generation speed with a 10-token probe,
    checks for <think> tag presence, and verifies voice readiness.
    """
    target_runtime = payload.runtime or settings.LOCAL_CHAT_RUNTIME or "ollama"
    target_url = payload.url or settings.LOCAL_LLM_URL or "http://127.0.0.1:11434"
    target_model = payload.model or settings.LOCAL_LLM_MODEL or ""
    
    # Resolve API key if masked or omitted
    target_api_key = payload.api_key
    if not target_api_key or "..." in target_api_key or "*" in target_api_key:
        target_api_key = settings.LOCAL_LLM_API_KEY or ""

    result = await test_local_connection(
        runtime=target_runtime,
        base_url=target_url,
        model=target_model,
        api_key=target_api_key
    )
    return result
