import json
import logging
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_admin

from app.config import settings
from app.core.database import reset_telemetry_context, set_telemetry_context
from app.core.quotas import (
    acquire_text_stream_slot,
    enforce_user_quota,
    evaluate_user_quota,
    release_text_stream_slot,
)
from app.services.local_llm_service import resolve_local_api_key
from app.services.offline_rag_pipeline import (
    OfflineRAGConfig,
    get_offline_rag_pipeline,
)

logger = logging.getLogger("api_offline_rag")
router = APIRouter(prefix="/api/offline-rag", tags=["Offline RAG"])


class IngestRequest(BaseModel):
    text: str = Field(..., description="Full text content of document or chapter")
    doc_title: str = Field(..., description="Document title for attribution and slugging")
    section_title: str = Field("General", description="Section title or heading")
    visibility: str = Field("admin_only", description="Visibility: 'public' or 'admin_only'")
    ollama_base_url: Optional[str] = Field(None, description="Optional local Ollama base URL")
    embed_model: Optional[str] = Field(None, description="Optional embedding model override")


class ChatRequest(BaseModel):
    query: str = Field(..., description="User query to answer using local documents")
    chat_runtime: str = Field("ollama", description="Local chat runtime ('ollama', 'lmstudio', etc.)")
    chat_base_url: str = Field("http://127.0.0.1:11434", description="Local chat engine base URL")
    chat_model: str = Field("qwen3.5:4b", description="Local chat model name")
    ollama_base_url: str = Field("http://127.0.0.1:11434", description="Local Ollama base URL for embeddings")
    embed_model: str = Field("qwen3-embedding:0.6b", description="Local embedding model name")
    rerank_enabled: bool = Field(True, description="Whether to run cross-encoder reranking")
    rerank_model: Optional[str] = Field("BAAI/bge-reranker-v2-m3", description="Cross-encoder reranking model name")
    rerank_threshold: float = Field(0.35, description="Minimum sigmoid probability threshold for reranked chunks")
    chat_api_key: Optional[str] = Field(None, description="Optional API key for protected local server")
    disable_thinking: bool = Field(True, description="Disable reasoning tokens if supported by engine")
    scrub_think_tags: bool = Field(True, description="Strip <think>...</think> tags in real-time")
    max_tokens: int = Field(250, description="Maximum response tokens for concise voice/chat response")
    num_ctx: int = Field(8192, description="Context window size in tokens")


async def stream_rag_chat(
    cfg: OfflineRAGConfig,
    query: str,
    user_role: str = "user",
    *,
    user_id: Optional[str] = None,
    initial_quota: Optional[Dict[str, Any]] = None,
    slot_acquired: bool = False,
):
    """
    Streams Server-Sent Events (SSE) from OfflineRAGPipeline.stream_answer.
    Yields data: {"token": "..."}\n\n chunks, ending with data: [DONE]\n\n.
    """
    tel_token = set_telemetry_context(user_id=user_id, channel="text")
    try:
        if initial_quota and initial_quota.get("status") in ("warning", "exceeded_soft"):
            yield f"data: {json.dumps({'type': 'quota_status', 'quota': initial_quota})}\n\n"

        try:
            pipeline = get_offline_rag_pipeline()
        except RuntimeError as re:
            logger.error(f"[OfflineRAGChat] Pipeline error: {re}")
            err_payload = json.dumps({"error": "Offline RAG pipeline unavailable.", "token": ""})
            yield f"data: {err_payload}\n\n"
            yield f"data: [DONE]\n\n"
            return

        try:
            async for token in pipeline.stream_answer(cfg, query, user_role=user_role):
                payload = json.dumps({"token": token, "text": token})
                yield f"data: {payload}\n\n"
            if user_id:
                try:
                    post_quota = await evaluate_user_quota(user_id, fresh=True)
                    if post_quota.get("status") in ("warning", "exceeded_soft", "blocked", "paused"):
                        yield f"data: {json.dumps({'type': 'quota_status', 'quota': post_quota})}\n\n"
                except Exception:
                    pass
            yield f"data: [DONE]\n\n"
        except Exception as e:
            logger.error(f"[OfflineRAGChat] Exception during stream generation: {e}", exc_info=True)
            err_payload = json.dumps({"error": str(e), "token": ""})
            yield f"data: {err_payload}\n\n"
            yield f"data: [DONE]\n\n"
    finally:
        reset_telemetry_context(tel_token)
        if user_id:
            await release_text_stream_slot(user_id, slot_acquired)


@router.post("/ingest", dependencies=[Depends(require_admin)])
async def ingest_document(req: IngestRequest):
    """
    Ingests, chunks, embeds, and indexes a text document into the local offline Qdrant collection.
    """
    try:
        pipeline = get_offline_rag_pipeline()
    except RuntimeError as re:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Offline RAG Pipeline is not initialized: {re}"
        )

    ollama_url = req.ollama_base_url or getattr(settings, "LOCAL_LLM_URL", "http://127.0.0.1:11434")
    embed_model = req.embed_model or getattr(settings, "OFFLINE_EMBED_MODEL", "qwen3-embedding:0.6b")

    cfg = OfflineRAGConfig(
        ollama_base_url=ollama_url,
        embed_model=embed_model,
    )

    vis = req.visibility if req.visibility in ("public", "admin_only") else "admin_only"
    try:
        result = await pipeline.index_document(
            cfg=cfg,
            text=req.text,
            doc_title=req.doc_title,
            section_title=req.section_title,
            visibility=vis,
        )
        return {
            "success": True,
            "indexed_chunks": result.get("indexed_chunks", 0),
            "collection": result.get("collection", ""),
        }
    except Exception as e:
        logger.error(f"[OfflineRAG] Ingestion failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to ingest document: {str(e)}"
        )


@router.post("/chat")
async def chat_offline(req: ChatRequest, current_user: AuthenticatedUser = Depends(get_current_user)):
    """
    Executes grounded local RAG retrieval and streams the answer over SSE.
    """
    quota_eval = await enforce_user_quota(current_user.id, channel="text", target_email=current_user.email)
    slot_acquired = await acquire_text_stream_slot(current_user.id, quota_eval)
    is_admin = current_user.role == "admin"
    cfg = OfflineRAGConfig(
        chat_runtime=req.chat_runtime if is_admin else getattr(settings, "LOCAL_CHAT_RUNTIME", "ollama"),
        chat_base_url=req.chat_base_url if is_admin else getattr(settings, "LOCAL_LLM_URL", "http://127.0.0.1:11434"),
        chat_model=req.chat_model if is_admin else getattr(settings, "LOCAL_LLM_MODEL", "qwen3.5:4b"),
        ollama_base_url=req.ollama_base_url if is_admin else getattr(settings, "LOCAL_LLM_URL", "http://127.0.0.1:11434"),
        embed_model=req.embed_model if is_admin else getattr(settings, "OFFLINE_EMBED_MODEL", "qwen3-embedding:0.6b"),
        rerank_enabled=req.rerank_enabled,
        rerank_model=req.rerank_model,
        rerank_threshold=req.rerank_threshold,
        chat_api_key=resolve_local_api_key(req.chat_api_key if is_admin else None),
        disable_thinking=req.disable_thinking,
        scrub_think_tags=req.scrub_think_tags,
        max_tokens=req.max_tokens,
        num_ctx=req.num_ctx,
    )

    return StreamingResponse(
        stream_rag_chat(
            cfg,
            req.query,
            user_role=current_user.role,
            user_id=current_user.id,
            initial_quota=quota_eval,
            slot_acquired=slot_acquired,
        ),
        media_type="text/event-stream"
    )


@router.get("/status", dependencies=[Depends(require_admin)])
async def get_offline_rag_status():
    """
    Checks whether the offline RAG pipeline singleton is active and reports cache states.
    """
    try:
        pipeline = get_offline_rag_pipeline()
        return {
            "status": "ready",
            "initialized": True,
            "cached_dimensions": pipeline._dim_cache,
            "cached_reranker_count": len(pipeline._reranker_cache),
        }
    except Exception as e:
        return {
            "status": "uninitialized",
            "initialized": False,
            "error": str(e),
        }
