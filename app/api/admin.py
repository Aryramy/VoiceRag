import os
import time
import logging
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, status, Query
from pydantic import BaseModel, Field

from app.api.auth import require_admin
from app.api.settings import (
    mask_secret,
    SECRET_KEYS,
    write_env_safely,
    write_config_version_atomic,
    ENV_FILE_PATH,
)
from app.config import settings
from app.core.database import (
    list_documents,
    record_document,
    delete_document,
    set_document_approval,
    get_document,
    get_analytics_overview,
    get_analytics_conversations,
    get_conversation_usage,
    get_provider_breakdown,
)
from app.core.qdrant_client import (
    COLLECTION_NAME,
    get_active_collection_info,
    get_reranker,
    set_document_approval_in_qdrant,
    init_qdrant,
    get_qdrant_client,
)
from app.api.upload import process_document_background, UPLOAD_DIR

logger = logging.getLogger("admin_api")
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ----------------------------------------------------------------------
# 1. Settings (Write-Only Credential Vault)
# ----------------------------------------------------------------------

def _mask_value_if_secret(key: str, val: str) -> str:
    if key in SECRET_KEYS or "API_KEY" in key or "SECRET" in key:
        if not val or len(val) < 6:
            return "" if not val else "******"
        return f"{val[:5]}...{val[-4:]}"
    return val


@router.get("/settings")
async def get_admin_settings():
    """Returns current system configuration with all API keys and secrets securely masked."""
    env_vars = {}
    if os.path.exists(ENV_FILE_PATH):
        with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'\"")
                    env_vars[k] = v

    masked_settings = {}
    for k, v in env_vars.items():
        masked_settings[k] = _mask_value_if_secret(k, v)

    effective = {
        "llm_provider": settings.effective_llm_provider,
        "chat_model": settings.effective_chat_model,
        "fast_model": settings.effective_fast_model,
        "stt_provider": settings.effective_stt_provider,
        "stt_model": settings.effective_stt_model,
        "tts_provider": settings.effective_tts_provider,
        "tts_model": settings.effective_tts_model,
        "tts_voice": settings.effective_tts_voice,
        "embedding_provider": settings.effective_embedding_provider,
        "embedding_model": settings.effective_embedding_model,
        "reranker_gate_threshold": settings.RERANKER_GATE_THRESHOLD,
        "reranker_chunk_floor": settings.RERANKER_CHUNK_FLOOR,
        "fallback_score_threshold": settings.FALLBACK_SCORE_THRESHOLD,
        "routing_mode": settings.ROUTING_MODE,
        "enable_gate1_noise_filter": settings.ENABLE_GATE1_NOISE_FILTER,
        "enable_gate2_social_fastpath": settings.ENABLE_GATE2_SOCIAL_FASTPATH,
        "enable_semantic_social_router": settings.ENABLE_SEMANTIC_SOCIAL_ROUTER,
    }

    return {
        "settings": masked_settings,
        "effective": effective,
    }


class AdminSettingsUpdateRequest(BaseModel):
    settings: Dict[str, str] = Field(
        ...,
        description="Key-value pairs to update. Masked values (containing '...') are skipped."
    )


@router.post("/settings")
@router.put("/settings")
async def update_admin_settings(req: AdminSettingsUpdateRequest):
    """Write-only secret vault: updates configuration safely.
    Ignores masked secrets ('...') and only writes genuine new plaintext values.
    """
    updates_to_write = {}
    ignored_keys = []

    for k, v in req.settings.items():
        clean_val = str(v).strip()
        # If key is secret and user submitted a masked value, DO NOT overwrite with mask
        if ("API_KEY" in k or "SECRET" in k or k in SECRET_KEYS) and "..." in clean_val:
            ignored_keys.append(k)
            continue
        updates_to_write[k] = clean_val

    if not updates_to_write:
        return {
            "status": "noop",
            "message": "No new values provided; masked credentials were preserved.",
            "updated_keys": [],
            "ignored_keys": ignored_keys,
        }

    write_env_safely(updates_to_write)
    write_config_version_atomic(list(updates_to_write.keys()))
    try:
        from app.api.discovery import clear_model_cache
        clear_model_cache()
    except Exception:
        pass

    # Sync into live settings singleton in-memory
    for k, v in updates_to_write.items():
        if hasattr(settings, k):
            attr_type = type(getattr(settings, k))
            try:
                if attr_type == bool:
                    setattr(settings, k, v.lower() in ("true", "1", "yes"))
                elif attr_type == int:
                    setattr(settings, k, int(v))
                elif attr_type == float:
                    setattr(settings, k, float(v))
                else:
                    setattr(settings, k, v)
            except Exception as e:
                logger.warning(f"[AdminSettings] Failed to cast {k}={v} to {attr_type}: {e}")

    logger.info(f"[AdminSettings] Successfully updated {len(updates_to_write)} keys: {list(updates_to_write.keys())}")
    return {
        "status": "ok",
        "updated_keys": list(updates_to_write.keys()),
        "ignored_keys": ignored_keys,
    }


# ----------------------------------------------------------------------
# 2. Document Management & Knowledge Base
# ----------------------------------------------------------------------

@router.get("/documents")
async def get_all_documents():
    """Lists all uploaded documents with status, chunk count, and approval status."""
    docs = await list_documents(approved_only=False)
    return {"documents": docs}


@router.post("/documents/upload", status_code=202)
async def upload_admin_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...)
):
    """Uploads a document and begins background extraction and hybrid vector indexing."""
    allowed_extensions = (".pdf", ".txt", ".md")
    if not any(file.filename.lower().endswith(ext) for ext in allowed_extensions):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Please upload PDF, TXT, or MD files.",
        )

    safe_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(safe_path, "wb") as f:
        content = await file.read()
        f.write(content)

    await record_document(file.filename, 0, status="processing", is_approved=1)
    background_tasks.add_task(process_document_background, safe_path, file.filename)

    return {
        "status": "queued",
        "message": f"Document '{file.filename}' uploaded successfully. Ingestion in progress.",
        "filename": file.filename,
    }


@router.delete("/documents/{filename}")
async def remove_admin_document(filename: str):
    """Deletes a document from the local store and purges its chunks from Qdrant."""
    clean_name = os.path.basename(filename)
    physical_path = os.path.join(UPLOAD_DIR, clean_name)
    if os.path.exists(physical_path):
        try:
            os.remove(physical_path)
        except Exception as e:
            logger.warning(f"Failed to delete physical file {physical_path}: {e}")

    await delete_document(clean_name)

    qc = get_qdrant_client()
    if qc is not None:
        try:
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            await qc.delete(
                collection_name=COLLECTION_NAME,
                points_selector=Filter(
                    must=[
                        FieldCondition(key="source_file", match=MatchValue(value=clean_name))
                    ]
                )
            )
        except Exception as e:
            logger.warning(f"Failed to delete Qdrant points for {clean_name}: {e}")

    return {"status": "deleted", "filename": clean_name}


class ApprovalUpdateRequest(BaseModel):
    is_approved: bool


@router.patch("/documents/{doc_id}/approval")
async def toggle_document_approval(doc_id: str, req: ApprovalUpdateRequest):
    """Toggles approval status for a document in SQLite and updates the is_approved flag in Qdrant."""
    doc = await get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

    filename = doc["filename"]
    success_db = await set_document_approval(doc_id, req.is_approved)
    success_qd = await set_document_approval_in_qdrant(filename, req.is_approved)

    logger.info(f"[Admin] Toggled approval for '{filename}' to {req.is_approved} (db={success_db}, qdrant={success_qd})")
    return {
        "status": "ok",
        "id": doc.get("id"),
        "filename": filename,
        "is_approved": req.is_approved,
        "db_updated": success_db,
        "qdrant_updated": success_qd,
    }


# ----------------------------------------------------------------------
# 3. Analytics & Usage
# ----------------------------------------------------------------------

@router.get("/analytics")
async def get_admin_analytics(range: str = Query("7d", description="Time range filter: 24h, 7d, 30d, all")):
    """Returns analytics overview, trend charts, conversations, and provider cost breakdowns."""
    overview = await get_analytics_overview(range_filter=range)
    conversations = await get_analytics_conversations(limit=50, offset=0)
    breakdown = await get_provider_breakdown()

    return {
        "range": range,
        "overview": overview,
        "conversations": conversations,
        "provider_breakdown": breakdown,
    }


@router.get("/analytics/conversations/{session_id}")
async def get_admin_conversation_drilldown(session_id: str):
    """Returns granular request-level telemetry for a specific conversation session."""
    records = await get_conversation_usage(session_id)
    return {
        "session_id": session_id,
        "record_count": len(records),
        "records": records,
    }


# ----------------------------------------------------------------------
# 4. Diagnostics & Live Health
# ----------------------------------------------------------------------

@router.get("/diagnostics")
async def get_admin_diagnostics():
    """Live diagnostic heartbeat across FastAPI, embedded Qdrant, Reranker, and LiveKit."""
    t0 = time.perf_counter()

    # 1. Qdrant
    coll_info = await get_active_collection_info(COLLECTION_NAME)
    qdrant_status = {
        "status": "healthy" if coll_info.get("status") == "healthy" else "degraded",
        "collection": COLLECTION_NAME,
        "points_count": int(coll_info.get("points_count", 0) or 0),
        "dense_dimension": coll_info.get("dense_dim", 384),
        "storage_path": settings.QDRANT_STORAGE_PATH,
    }

    # 2. Reranker
    reranker_obj = get_reranker()
    reranker_status = {
        "model": "BAAI/bge-reranker-base",
        "active": reranker_obj is not None,
        "gate_threshold": settings.RERANKER_GATE_THRESHOLD,
        "chunk_floor": settings.RERANKER_CHUNK_FLOOR,
        "fallback_cosine_threshold": settings.FALLBACK_SCORE_THRESHOLD,
    }

    # 3. Semantic Router
    router_active = False
    try:
        from app.core.semantic_router import get_semantic_router
        sr = get_semantic_router()
        router_active = sr.is_initialized
    except Exception:
        router_active = False

    semantic_router_status = {
        "enabled": settings.ENABLE_SEMANTIC_SOCIAL_ROUTER,
        "initialized": router_active,
        "threshold": settings.SEMANTIC_ROUTER_THRESHOLD,
    }

    # 4. LiveKit
    livekit_status = {
        "url": settings.LIVEKIT_URL,
        "configured": bool(settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY),
    }

    elapsed_ms = (time.perf_counter() - t0) * 1000

    return {
        "status": "healthy",
        "timestamp": time.time(),
        "diagnostic_latency_ms": round(elapsed_ms, 2),
        "components": {
            "fastapi": {"status": "ok", "environment": "user-space-venv"},
            "qdrant": qdrant_status,
            "reranker": reranker_status,
            "semantic_router": semantic_router_status,
            "livekit": livekit_status,
        }
    }


# ----------------------------------------------------------------------
# 5. RAG Reindexing
# ----------------------------------------------------------------------

@router.post("/rag/reindex")
async def trigger_rag_reindex(background_tasks: BackgroundTasks):
    """Triggers background reindexing of all supported documents in the knowledge base directory."""
    if not os.path.exists(UPLOAD_DIR):
        return {"status": "noop", "message": "Knowledge base directory is empty."}

    files = [
        f for f in os.listdir(UPLOAD_DIR)
        if any(f.lower().endswith(ext) for ext in (".pdf", ".txt", ".md"))
    ]

    for fname in files:
        fpath = os.path.join(UPLOAD_DIR, fname)
        background_tasks.add_task(process_document_background, fpath, fname)

    logger.info(f"[Admin] Triggered reindexing for {len(files)} files: {files}")
    return {
        "status": "queued",
        "file_count": len(files),
        "files": files,
        "message": f"Queued reindexing for {len(files)} documents.",
    }
