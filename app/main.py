import logging
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')
os.environ['IS_FASTAPI_SERVER'] = '1'
from contextlib import asynccontextmanager
import time
from typing import Optional, List, Dict, Any
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from livekit.api import AccessToken, VideoGrants
from app.auth.csrf import validate_origin_header
from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.auth.internal_service import require_internal_service
from app.auth.livekit_control import register_voice_room
from app.config import settings
from app.core.database import init_db, close_db_connection, ensure_owned_session
from app.core.qdrant_client import (
    search_qdrant,
    init_qdrant,
    close_qdrant_client,
    get_embeddings,
    init_reranker,
    get_qdrant_client,
    get_active_collection_info,
    QdrantUnavailableError,
)
from app.graph.nodes import warm_llm_clients
import json
from app.api.upload import router as upload_router
from app.api.chat import router as chat_router
from app.api.analytics import router as analytics_router
from app.api.settings import router as settings_router
from app.api.discovery import router as discovery_router
from app.api.rag import router as rag_router
from app.api.internal_router import router as internal_router
from app.api.auth import router as auth_router
from app.auth.admin_router import router as admin_rbac_router
from app.api.admin import router as admin_router
from app.api.local_llm_routes import router as local_llm_router
try:
    from app.api.offline_rag_routes import router as offline_rag_router
except ImportError:
    offline_rag_router = None

logger = logging.getLogger("fastapi_main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    t0 = time.perf_counter()
    settings.validate_security_config()
    await init_db()

    # 0. Authentication DB migrations & initial admin bootstrap
    from app.auth.database import get_auth_engine
    from app.auth.bootstrap import run_auth_migrations, bootstrap_initial_admin
    run_auth_migrations()
    bootstrap_initial_admin()

    # 1. Qdrant Client & Hybrid Collection Initialization (decoupled)
    try:
        await init_qdrant()
    except Exception as e:
        logger.error(f"[Startup][Qdrant] Lifespan initialization failed: {e}", exc_info=True)

    # 2. FastEmbed Dense Embeddings Prewarm (decoupled)
    try:
        get_embeddings()
    except Exception as e:
        logger.warning(f"[Startup][Embeddings] FastEmbed prewarm failed: {e}", exc_info=True)

    # 3. Cross-Encoder Reranker Prewarm (decoupled)
    try:
        reranker = init_reranker()
        if reranker is not None:
            logger.info("[Reranker] Active: BAAI/bge-reranker-base")
        else:
            logger.warning("[Reranker] Degraded: BAAI/bge-reranker-base unavailable")
    except Exception as e:
        logger.warning(f"[Startup][Reranker] Prewarm failed: {e}", exc_info=True)

    # 4. LLM Clients Warmup (decoupled)
    try:
        warm_llm_clients()
    except Exception as e:
        logger.warning(f"[Startup][LLM] Prewarm failed: {e}", exc_info=True)

    # 5. Semantic Router (decoupled)
    try:
        from app.core.semantic_router import get_semantic_router
        get_semantic_router().initialize()
    except Exception as e:
        logger.debug(f"[Startup][SemanticRouter] Semantic router init skipped or failed: {e}")

    # 6. Local Qdrant Client & Offline RAG Pipeline Initialization
    close_offline_rag_fn = None
    try:
        from qdrant_client import QdrantClient
        import asyncio
        offline_path = settings.OFFLINE_QDRANT_PATH
        os.makedirs(offline_path, exist_ok=True)
        offline_client = await asyncio.to_thread(QdrantClient, path=offline_path)
        app.state.offline_qdrant_client = offline_client
        logger.info(f"[Startup][OfflineQdrant] Initialized local Qdrant at '{offline_path}'")

        try:
            from app.services.offline_rag_pipeline import init_offline_rag_pipeline, close_offline_rag_pipeline
            offline_pipeline = await asyncio.to_thread(
                init_offline_rag_pipeline,
                qdrant_client=offline_client,
                embed_model=settings.OFFLINE_EMBED_MODEL,
                rerank_model=settings.OFFLINE_RERANK_MODEL,
                rerank_threshold=settings.OFFLINE_RERANK_THRESHOLD,
            )
            app.state.offline_rag_pipeline = offline_pipeline
            close_offline_rag_fn = close_offline_rag_pipeline
            logger.info("[Startup][OfflineRAG] Initialized offline RAG pipeline on app.state")
        except ImportError as ie:
            logger.warning(f"[Startup][OfflineRAG] Offline RAG pipeline module not imported yet: {ie}")
        except Exception as oe:
            logger.error(f"[Startup][OfflineRAG] Offline RAG pipeline init failed: {oe}", exc_info=True)
    except Exception as qe:
        logger.error(f"[Startup][OfflineQdrant] Failed to instantiate local QdrantClient: {qe}", exc_info=True)

    logger.info(f"[PERF][fastapi_startup] Prewarmed SQLite WAL, Qdrant, Embeddings, Reranker, Semantic Router & LLMs in {(time.perf_counter() - t0)*1000:.1f}ms")
    try:
        yield
    finally:
        if close_offline_rag_fn:
            try:
                import asyncio
                await asyncio.to_thread(close_offline_rag_fn)
            except Exception as ce:
                logger.warning(f"[Shutdown][OfflineRAG] Error closing offline RAG pipeline: {ce}")
        await close_qdrant_client()
        await close_db_connection()
        try:
            get_auth_engine().dispose()
        except Exception:
            pass


app = FastAPI(
    title="Agentic RAG Voice AI Backend",
    description="Low-latency WebRTC Voice AI with LangGraph and embedded Qdrant",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Invite-Token", "X-Request-ID"],
)


# Register API routers
app.include_router(auth_router)
app.include_router(admin_rbac_router)
app.include_router(admin_router)
app.include_router(upload_router)
app.include_router(chat_router)
app.include_router(analytics_router)
app.include_router(settings_router)
app.include_router(discovery_router)
app.include_router(rag_router)
app.include_router(internal_router)
app.include_router(local_llm_router)
if offline_rag_router:
    app.include_router(offline_rag_router)


@app.get("/health")
async def health_check():
    coll_info = await get_active_collection_info(settings.QDRANT_COLLECTION_NAME)
    qdrant_ready = bool(coll_info.get("exists", False) and coll_info.get("status") == "healthy")
    indexed_chunks = int(coll_info.get("points_count", 0) or 0)
    return {
        "status": "ok",
        "collection": settings.QDRANT_COLLECTION_NAME,
        "qdrant_ready": qdrant_ready,
        "indexed_chunks": indexed_chunks,
    }


@app.post("/api/internal-search", dependencies=[Depends(require_internal_service)])
async def internal_search_endpoint(payload: dict):
    t0 = time.perf_counter()
    qc = get_qdrant_client()
    if qc is None:
        logger.error("[internal_search] Local Qdrant client unavailable")
        raise HTTPException(status_code=503, detail="qdrant_unavailable")

    query = payload.get("query", "")
    top_k = payload.get("top_k", 4)
    min_score = payload.get("min_score_threshold")
    chunk_floor = payload.get("chunk_floor")
    user_role = str(payload.get("user_role") or "user").strip().lower()
    from app.auth.acl import allowed_visibilities_for_role
    allowed_vis = allowed_visibilities_for_role(user_role)
    try:
        docs, max_score = await search_qdrant(
            query=query,
            top_k=top_k,
            min_score_threshold=min_score,
            chunk_floor=chunk_floor,
            allow_proxy=False,
            user_role=user_role,
            allowed_visibilities=allowed_vis,
        )
    except QdrantUnavailableError as e:
        logger.error(f"[internal_search] Qdrant unavailable: {e}")
        raise HTTPException(status_code=503, detail="qdrant_unavailable")
    except Exception as e:
        logger.error(f"[internal_search] Qdrant search failure: {e}")
        raise HTTPException(status_code=503, detail="qdrant_unavailable")

    logger.info(
        f"[PERF][internal_search] total={(time.perf_counter() - t0)*1000:.2f}ms "
        f"hits={len(docs)} max_score={max_score:.3f}"
    )
    return {"docs": docs, "max_score": max_score}

@app.get("/api/get-join-token")
@app.get("/api/token")
async def get_join_token(
    request: Request,
    room_name: Optional[str] = Query(None, description="LiveKit Room Name"),
    room: Optional[str] = Query(None, description="Alias for room_name"),
    participant_name: Optional[str] = Query(None, description="Participant Identity hint"),
    username: Optional[str] = Query(None, description="Alias for participant_name"),
    session_id: Optional[str] = Query(None, description="Client Session ID for unified voice+text history"),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    validate_origin_header(request)
    if getattr(settings, "effective_voice_provider", "").lower() == "disabled":
        raise HTTPException(
            status_code=400,
            detail="Voice is disabled in Settings (Offline Text-Only Mode). Enable a voice provider in AI Provider & Voice Control Center to use Voice Call."
        )

    api_key = (settings.LIVEKIT_API_KEY or "").strip()
    api_secret = (settings.LIVEKIT_API_SECRET or "").strip()
    if not api_key or not api_secret:
        raise HTTPException(status_code=500, detail="LiveKit server credentials are not configured.")
    ws_url = settings.LIVEKIT_URL or "ws://127.0.0.1:7880"

    import uuid as _uuid
    effective_room = (room_name or room or f"voice-room-{current_user.id[:8]}-{_uuid.uuid4().hex[:8]}").strip()
    effective_session_id = (session_id or f"voice-{_uuid.uuid4().hex[:12]}").strip()

    try:
        await ensure_owned_session(effective_session_id, current_user.id)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Access denied to this conversation session.")

    # Derive participant identity server-side bound to authenticated user
    safe_suffix = (participant_name or username or "").strip().replace(" ", "_")[:24]
    bound_identity = f"user-{current_user.id}" + (f"-{safe_suffix}" if safe_suffix else "")

    metadata_payload = {
        "session_id": effective_session_id,
        "user_id": current_user.id,
        "role": current_user.role,
        "jti": current_user.jti,
        "token_version": current_user.token_version,
    }

    try:
        grant = VideoGrants(
            room_join=True,
            room=effective_room,
            can_publish=True,
            can_subscribe=True,
            can_update_own_metadata=False,
        )
        token_builder = (
            AccessToken(api_key, api_secret)
            .with_identity(bound_identity)
            .with_name(current_user.full_name)
            .with_grants(grant)
            .with_metadata(json.dumps(metadata_payload))
        )
        register_voice_room(effective_room, current_user.id, effective_session_id, bound_identity)

        return {
            "token": token_builder.to_jwt(),
            "url": ws_url,
            "room": effective_room,
            "participant": bound_identity,
            "session_id": effective_session_id,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate LiveKit token: {str(e)}")
