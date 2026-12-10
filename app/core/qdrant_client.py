import os
import gc
import json
import math
import re
import asyncio
import difflib
import logging
import time
import uuid
import weakref
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Literal
import httpx
from qdrant_client import AsyncQdrantClient
from app.core.database import get_telemetry_context, record_usage_background
from qdrant_client.models import (
    Distance,
    VectorParams,
    SparseVectorParams,
    SparseVector,
    PointStruct,
    Prefetch,
    FusionQuery,
    Fusion,
)
from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from fastembed.sparse.bm25 import Bm25
from fastembed.rerank.cross_encoder import TextCrossEncoder
from app.config import settings

logger = logging.getLogger("qdrant_client")

STORAGE_PATH = os.path.abspath(settings.QDRANT_STORAGE_PATH)
COLLECTION_NAME = settings.QDRANT_COLLECTION_NAME
DENSE_MODEL_NAME = "BAAI/bge-small-en-v1.5"
DENSE_DIM = 384
SPARSE_MODEL_NAME = "Qdrant/bm25"
RERANKER_MODEL_NAME = "BAAI/bge-reranker-base"


class QdrantUnavailableError(RuntimeError):
    """Raised when embedded Qdrant client or internal search proxy is unavailable."""
    pass


_client: AsyncQdrantClient | None = None
_client_init_failed = False
_collection_initialized = False

# Loop-safe singleton caches for persistent HTTP keep-alive pools (worker -> FastAPI proxy)
_http_clients: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = (
    weakref.WeakKeyDictionary()
)
_init_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = (
    weakref.WeakKeyDictionary()
)

# Model Singletons
_dense_embeddings_client: FastEmbedEmbeddings | None = None
_sparse_embeddings_client: Bm25 | None = None
_reranker_client: TextCrossEncoder | None = None
_reranker_initialized: bool = False
_reranker_available: bool = False


def check_model_files_exist(cache_dir: Path, model_name: str) -> bool:
    """Checks whether onnx model files exist locally in the cache directory for a given model."""
    if not cache_dir.exists():
        return False
    safe_name = model_name.replace("/", "--")
    for p in cache_dir.glob(f"*{safe_name}*"):
        if any(p.rglob("*.onnx")):
            return True
    short_name = model_name.split("/")[-1]
    for p in cache_dir.glob(f"*{short_name}*"):
        if any(p.rglob("*.onnx")):
            return True
    return False


def get_qdrant_client() -> AsyncQdrantClient | None:
    """Returns the active AsyncQdrantClient singleton.

    Exclusively initialized during FastAPI startup lifespan via init_qdrant().
    Never retries, blocks, or sleeps when uninitialized, returning None immediately.
    """
    global _client
    # LiveKit worker process must NEVER lock embedded Qdrant on-disk; it always proxies to FastAPI
    if os.environ.get("IS_WORKER") == "1":
        return None
    return _client


# Lazy client reference for backward compatibility
client: AsyncQdrantClient | None = None


def get_http_client() -> httpx.AsyncClient:
    """Returns a persistent keep-alive httpx.AsyncClient bound to the current event loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        cached = _http_clients.get(loop)
        if cached is not None and not cached.is_closed:
            return cached

    http_c = httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=5.0),
        limits=httpx.Limits(max_keepalive_connections=10, keepalive_expiry=60.0),
    )
    if loop is not None:
        _http_clients[loop] = http_c
    return http_c


def get_dense_embeddings() -> FastEmbedEmbeddings:
    """Returns a persistent FastEmbedEmbeddings singleton for local BGE embeddings."""
    global _dense_embeddings_client
    if _dense_embeddings_client is not None:
        return _dense_embeddings_client

    t0 = time.perf_counter()
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    cache_dir = Path(settings.FASTEMBED_CACHE_DIR)
    cache_dir.mkdir(parents=True, exist_ok=True)
    emb = FastEmbedEmbeddings(
        model_name=DENSE_MODEL_NAME,
        cache_dir=str(cache_dir),
    )
    # Warm up ONNX runtime once so the very first voice turn incurs zero cold session allocation
    emb.embed_query("warmup")
    _dense_embeddings_client = emb
    logger.info(
        f"[PERF][dense_embeddings_init] Created FastEmbedEmbeddings({DENSE_MODEL_NAME}) in {(time.perf_counter() - t0)*1000:.2f}ms"
    )
    return _dense_embeddings_client


def resolve_embedding_specs(model_name: str = "", provider: Optional[str] = None) -> Tuple[str, int, str]:
    """Returns (provider, dimension, canonical_model_name)."""
    m = (model_name or "").lower().strip()
    p = (provider or "").lower().strip()
    if p in ("local", "fastembed") or "bge" in m or "minilm" in m:
        return ("local", 384, model_name if "bge" in m else "BAAI/bge-small-en-v1.5")
    elif p == "gemini" or "text-embedding-004" in m or "gemini" in m:
        return ("gemini", 768, "text-embedding-004")
    elif "3-large" in m:
        return ("openai", 3072, "text-embedding-3-large")
    elif "3-small" in m or "ada-002" in m or p in ("openai", "openrouter"):
        return ("openai", 1536, "text-embedding-3-small")
    return ("local", 384, "BAAI/bge-small-en-v1.5")


async def get_active_collection_info(collection_name: str = COLLECTION_NAME) -> Dict[str, Any]:
    """Inspects the active Qdrant collection's dense vector dimension and health."""
    qc = get_qdrant_client()
    if qc is None:
        return {
            "exists": False,
            "name": collection_name,
            "dense_dim": DENSE_DIM,
            "points_count": 0,
            "status": "client_unavailable"
        }
    try:
        exists = await qc.collection_exists(collection_name)
        if not exists:
            return {
                "exists": False,
                "name": collection_name,
                "dense_dim": DENSE_DIM,
                "points_count": 0,
                "status": "not_found"
            }
        info = await qc.get_collection(collection_name)
        vectors_cfg = getattr(info.config.params, "vectors", None)
        dim = DENSE_DIM
        if isinstance(vectors_cfg, dict) and "dense" in vectors_cfg:
            dim = getattr(vectors_cfg["dense"], "size", DENSE_DIM)
        elif hasattr(vectors_cfg, "size"):
            dim = vectors_cfg.size
        
        pts_count = getattr(info, "points_count", 0) or 0
        return {
            "exists": True,
            "name": collection_name,
            "dense_dim": dim,
            "points_count": pts_count,
            "status": "healthy"
        }
    except Exception as e:
        logger.error(f"Failed to inspect Qdrant collection {collection_name}: {e}")
        return {
            "exists": False,
            "name": collection_name,
            "dense_dim": DENSE_DIM,
            "points_count": 0,
            "error": str(e)
        }


def _record_qdrant_telemetry(
    *,
    capability: str,
    operation: str,
    provider: str,
    model_id: str,
    input_tokens: int = 0,
    usage_source: str = "estimated_chars",
    latency_ms: float = 0.0,
    provider_cost_usd: Optional[float] = None,
    channel_override: Optional[str] = None,
    user_id_override: Optional[str] = None,
    session_id_override: Optional[str] = None,
    status: str = "success",
    error_message: Optional[str] = None,
) -> None:
    try:
        ctx = get_telemetry_context()
        record_usage_background(
            request_id=str(uuid.uuid4()),
            session_id=session_id_override if session_id_override is not None else ctx.get("session_id"),
            user_id=user_id_override if user_id_override is not None else ctx.get("user_id"),
            channel=channel_override or ctx.get("channel") or "text",
            capability=capability,
            operation=operation,
            provider=provider,
            model_id=model_id,
            input_tokens=int(input_tokens or 0),
            provider_cost_usd=provider_cost_usd,
            usage_source=usage_source,
            latency_ms=latency_ms,
            status=status,
            error_message=error_message,
        )
    except Exception as e:
        logger.warning(f"[Telemetry] qdrant_client failed to schedule telemetry: {e}")


async def embed_texts_for_provider(
    texts: List[str],
    provider: str,
    model: str,
    operation: str = "kb_embed_ingest",
    channel: Optional[str] = "ingestion",
) -> List[List[float]]:
    """Generates dense vector embeddings for documents according to target provider."""
    t0 = time.perf_counter()
    p = provider.lower().strip()
    est_tokens = sum(max(1, len(t) // 4) for t in texts) if texts else 0
    if p in ("local", "fastembed"):
        emb = get_dense_embeddings()
        vecs = emb.embed_documents(texts)
        _record_qdrant_telemetry(
            capability="embedding",
            operation=operation,
            channel_override=channel,
            provider="local",
            model_id=model or DENSE_MODEL_NAME,
            input_tokens=est_tokens,
            usage_source="estimated_chars",
            latency_ms=(time.perf_counter() - t0) * 1000,
        )
        return vecs
    
    if p == "gemini":
        from google import genai
        api_key = settings.GEMINI_API_KEY
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required to generate Gemini embeddings.")
        client = genai.Client(api_key=api_key)
        results = []
        used_model = model or "text-embedding-004"
        for text in texts:
            resp = await client.aio.models.embed_content(
                model=used_model,
                contents=text
            )
            # Handle response vector format
            vec = resp.embedding.values if hasattr(resp, "embedding") else resp.embeddings[0].values
            results.append(list(vec))
        _record_qdrant_telemetry(
            capability="embedding",
            operation=operation,
            channel_override=channel,
            provider="gemini",
            model_id=used_model,
            input_tokens=est_tokens,
            usage_source="estimated_chars",
            latency_ms=(time.perf_counter() - t0) * 1000,
        )
        return results

    # OpenAI / OpenRouter
    api_key = settings.effective_embedding_api_key or settings.OPENAI_API_KEY
    if not api_key:
        raise ValueError(f"API key is required for {provider} embeddings.")
    base_url = settings.effective_embedding_base_url or "https://api.openai.com/v1"
    used_model = model or "text-embedding-3-small"
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = await client.post(
            f"{base_url.rstrip('/')}/embeddings",
            headers=headers,
            json={"model": used_model, "input": texts}
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Embedding API error {resp.status_code}: {resp.text}")
        resp_json = resp.json()
        data = resp_json.get("data", [])
        usage = resp_json.get("usage") if isinstance(resp_json.get("usage"), dict) else {}
        in_tok = int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
        usage_src = "provider_exact" if in_tok > 0 else "estimated_chars"
        raw_cost = usage.get("cost")
        prov_cost = float(raw_cost) if isinstance(raw_cost, (int, float)) else None
        _record_qdrant_telemetry(
            capability="embedding",
            operation=operation,
            channel_override=channel,
            provider=p,
            model_id=used_model,
            input_tokens=in_tok if in_tok > 0 else est_tokens,
            usage_source=usage_src,
            latency_ms=(time.perf_counter() - t0) * 1000,
            provider_cost_usd=prov_cost,
        )
        return [item["embedding"] for item in data]


# Backward-compatibility alias
def get_embeddings() -> FastEmbedEmbeddings:
    return get_dense_embeddings()


def get_sparse_embeddings() -> Bm25:
    """Returns a persistent Bm25 singleton for offline sparse BM25 token hashing."""
    global _sparse_embeddings_client
    if _sparse_embeddings_client is not None:
        return _sparse_embeddings_client

    t0 = time.perf_counter()
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    cache_dir = Path(settings.FASTEMBED_CACHE_DIR)
    cache_dir.mkdir(parents=True, exist_ok=True)
    _sparse_embeddings_client = Bm25(
        model_name=SPARSE_MODEL_NAME,
        cache_dir=str(cache_dir),
    )
    logger.info(
        f"[PERF][sparse_embeddings_init] Created Bm25({SPARSE_MODEL_NAME}) in {(time.perf_counter() - t0)*1000:.2f}ms"
    )
    return _sparse_embeddings_client


def init_reranker() -> TextCrossEncoder | None:
    """Initializes the Cross-Encoder Reranker singleton once during startup.
    Never retries failed model loading repeatedly on every search request."""
    global _reranker_client, _reranker_initialized, _reranker_available
    if _reranker_initialized:
        return _reranker_client if _reranker_available else None

    _reranker_initialized = True

    # In worker processes, retrieval is proxied to FastAPI over HTTP; never block the worker's event loop
    if os.environ.get("IS_WORKER") == "1":
        _reranker_available = False
        _reranker_client = None
        return None

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    cache_dir = Path(settings.FASTEMBED_CACHE_DIR)
    cache_dir.mkdir(parents=True, exist_ok=True)

    files_present = check_model_files_exist(cache_dir, RERANKER_MODEL_NAME)
    offline_only = bool(
        getattr(settings, "OFFLINE_MODELS_ONLY", False)
        or os.environ.get("OFFLINE_MODELS_ONLY", "").strip().lower() in ("1", "true", "yes")
    )

    if not files_present and offline_only:
        logger.warning(
            f"[Reranker] Degraded: {RERANKER_MODEL_NAME} files missing in {cache_dir} and OFFLINE_MODELS_ONLY=True. Fallback ranking active."
        )
        _reranker_available = False
        _reranker_client = None
        return None

    try:
        t0 = time.perf_counter()
        local_files = files_present or offline_only
        logger.info(
            f"[Reranker] Initializing {RERANKER_MODEL_NAME} (cache_dir={cache_dir}, local_files_only={local_files})..."
        )
        _reranker_client = TextCrossEncoder(
            model_name=RERANKER_MODEL_NAME,
            cache_dir=str(cache_dir),
            local_files_only=local_files,
        )
        # Warmup reranker with a single inference turn
        list(_reranker_client.rerank("warmup", ["warmup document"]))
        _reranker_available = True
        logger.info(
            f"[Reranker] Active: {RERANKER_MODEL_NAME} initialized in {(time.perf_counter() - t0)*1000:.2f}ms"
        )
        return _reranker_client
    except Exception as e:
        logger.warning(
            f"[Reranker] Degraded: Cross-Encoder Reranker failed to initialize ({e}). Fallback ranking active."
        )
        _reranker_available = False
        _reranker_client = None
        return None


def get_reranker() -> TextCrossEncoder | None:
    """Returns a persistent Cross-Encoder Reranker singleton if weights are available.
    Never retries failed model loading on every search request."""
    global _reranker_client, _reranker_initialized, _reranker_available
    if _reranker_initialized:
        return _reranker_client if _reranker_available else None
    return init_reranker()


async def init_qdrant() -> AsyncQdrantClient | None:
    """Initializes AsyncQdrantClient (remote QDRANT_URL if set, else embedded local disk)
    and hybrid collection exclusively during FastAPI lifespan.

    1. Skips disk initialization if running in a worker process (IS_WORKER=1).
    2. Guards embedded mode for single-worker execution (--workers 1) due to portalocker OS locks.
    3. Logs full traceback on any failure (never swallowed).
    4. Provides startup diagnostics including collection points / indexed_chunks count.
    5. Decoupled from embedding/reranker initialization.
    """
    global _client, _client_init_failed, _collection_initialized
    if os.environ.get("IS_WORKER") == "1":
        logger.info("[Qdrant] Worker process detected (IS_WORKER=1); embedded Qdrant disk initialization skipped.")
        return None

    if _client is not None and _collection_initialized:
        return _client

    qdrant_url = (getattr(settings, "QDRANT_URL", "") or "").strip()
    qdrant_api_key = (getattr(settings, "QDRANT_API_KEY", "") or "").strip() or None
    is_remote = bool(qdrant_url)

    if not is_remote:
        web_conc = os.environ.get("WEB_CONCURRENCY", "").strip()
        if web_conc.isdigit() and int(web_conc) > 1:
            raise RuntimeError(
                f"Embedded Qdrant at '{STORAGE_PATH}' requires single-worker execution (--workers 1 / WEB_CONCURRENCY=1); "
                "set QDRANT_URL for multi-worker deployments."
            )

    t0 = time.perf_counter()
    try:
        if _client is None:
            if is_remote:
                _client = AsyncQdrantClient(url=qdrant_url, api_key=qdrant_api_key)
                _client_init_failed = False
            else:
                os.makedirs(STORAGE_PATH, exist_ok=True)
                for attempt in range(3):
                    try:
                        _client = AsyncQdrantClient(path=STORAGE_PATH)
                        _client_init_failed = False
                        break
                    except RuntimeError as rexc:
                        if "already accessed" in str(rexc) and attempt < 2:
                            gc.collect()
                            await asyncio.sleep(0.15)
                        else:
                            if "already accessed" in str(rexc):
                                logger.error(
                                    f"[Qdrant] Embedded storage '{STORAGE_PATH}' is locked by another process. "
                                    "Embedded Qdrant requires single-worker execution (--workers 1) or remote QDRANT_URL."
                                )
                            raise

        exists = await _client.collection_exists(COLLECTION_NAME)
        if exists:
            # Check if already migrated to hybrid schema
            info = await _client.get_collection(COLLECTION_NAME)
            vectors_cfg = getattr(info.config.params, "vectors", None)
            sparse_cfg = getattr(info.config.params, "sparse_vectors", None)
            is_hybrid = (
                isinstance(vectors_cfg, dict)
                and "dense" in vectors_cfg
                and sparse_cfg is not None
                and "sparse" in sparse_cfg
            )
            if not is_hybrid:
                # Drop the old dense-only collection to avoid schema mismatch
                await _client.delete_collection(COLLECTION_NAME)
                logger.info(f"[Qdrant] Dropped old collection '{COLLECTION_NAME}' for hybrid migration.")
                await _client.create_collection(
                    collection_name=COLLECTION_NAME,
                    vectors_config={"dense": VectorParams(size=DENSE_DIM, distance=Distance.COSINE)},
                    sparse_vectors_config={"sparse": SparseVectorParams()},
                )
                logger.info(f"[Qdrant] Created new hybrid collection: {COLLECTION_NAME}")
        else:
            await _client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config={"dense": VectorParams(size=DENSE_DIM, distance=Distance.COSINE)},
                sparse_vectors_config={"sparse": SparseVectorParams()},
            )
            logger.info(f"[Qdrant] Created new hybrid collection: {COLLECTION_NAME}")

        # Ensure payload indexes exist for pre-retrieval authorization, versioning & privacy filtering
        from qdrant_client.models import PayloadSchemaType
        for idx_field, idx_schema in (
            ("visibility", PayloadSchemaType.KEYWORD),
            ("is_approved", PayloadSchemaType.BOOL),
            ("source_file", PayloadSchemaType.KEYWORD),
            ("source", PayloadSchemaType.KEYWORD),
            ("doc_family_id", PayloadSchemaType.KEYWORD),
            ("is_active", PayloadSchemaType.BOOL),
            ("strict_local_only", PayloadSchemaType.BOOL),
            ("doc_version", PayloadSchemaType.INTEGER),
        ):
            try:
                await _client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name=idx_field,
                    field_schema=idx_schema,
                )
            except Exception:
                pass

        # Idempotent startup backfill for legacy Qdrant points missing doc_family_id / is_active / chunk_hash
        try:
            await backfill_legacy_qdrant_points(_client)
        except Exception as bf_err:
            logger.warning(f"[Qdrant] Legacy payload backfill skipped/partial: {bf_err}")

        # Retrieve points count for clean startup diagnostics
        info = await _client.get_collection(COLLECTION_NAME)
        points_count = getattr(info, "points_count", 0) or 0
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if is_remote:
            logger.info(
                f"[Qdrant] Remote Qdrant initialized cleanly in {elapsed_ms:.2f}ms "
                f"(url='{qdrant_url}', collection='{COLLECTION_NAME}', indexed_chunks={points_count})"
            )
        else:
            logger.info(
                f"[Qdrant] Embedded Qdrant initialized cleanly in {elapsed_ms:.2f}ms "
                f"(path='{STORAGE_PATH}', collection='{COLLECTION_NAME}', indexed_chunks={points_count})"
            )
        _collection_initialized = True
        return _client
    except Exception as e:
        _client_init_failed = True
        _client = None
        _collection_initialized = False
        loc_desc = f"url={qdrant_url}" if is_remote else f"path={STORAGE_PATH}"
        logger.error(
            f"[Qdrant] Failed to initialize Qdrant ({loc_desc}): {e}",
            exc_info=True,
        )
        raise e


async def close_qdrant_client() -> None:
    """Cleanly closes embedded AsyncQdrantClient and releases on-disk lock."""
    global _client, _collection_initialized
    if _client is not None:
        try:
            await _client.close()
            logger.info("[Qdrant] Embedded Qdrant client closed cleanly.")
        except Exception as e:
            logger.warning(f"[Qdrant] Error closing Qdrant client: {e}")
        finally:
            _client = None
            _collection_initialized = False
            gc.collect()


async def ingest_documents(texts: List[str], metadatas: List[Dict[str, Any]] | None = None) -> int:
    client = get_qdrant_client()
    if not client or not texts:
        return 0

    await init_qdrant()

    t_ing0 = time.perf_counter()
    dense_embeddings = get_dense_embeddings().embed_documents(texts)
    _record_qdrant_telemetry(
        capability="embedding",
        operation="kb_embed_ingest",
        channel_override=get_telemetry_context().get("channel") or "ingestion",
        provider="local",
        model_id=DENSE_MODEL_NAME,
        input_tokens=sum(max(1, len(t) // 4) for t in texts),
        usage_source="estimated_chars",
        latency_ms=(time.perf_counter() - t_ing0) * 1000,
    )

    # FastEmbed BM25 returns a generator, it MUST be cast to a list before iteration
    sparse_generator = get_sparse_embeddings().embed(texts)
    sparse_embeddings = list(sparse_generator)

    points = []
    for i in range(len(texts)):
        point_id = str(uuid.uuid4())
        payload = dict(metadatas[i]) if metadatas and i < len(metadatas) else {}
        payload["page_content"] = texts[i]
        payload["text"] = texts[i]
        payload["is_approved"] = bool(payload.get("is_approved", True))
        vis = str(payload.get("visibility") or "").strip().lower()
        payload["visibility"] = vis if vis in ("public", "admin_only") else "admin_only"
        if "source_file" in payload and "source" not in payload:
            payload["source"] = payload["source_file"]
        elif "source" in payload and "source_file" not in payload:
            payload["source_file"] = payload["source"]

        points.append(PointStruct(
            id=point_id,
            vector={
                "dense": dense_embeddings[i],
                "sparse": SparseVector(
                    indices=sparse_embeddings[i].indices.tolist(),
                    values=sparse_embeddings[i].values.tolist(),
                )
            },
            payload=payload
        ))

    await client.upsert(collection_name=COLLECTION_NAME, points=points)
    return len(points)


def _compute_legacy_chunk_hash(section_path: str, text: str) -> str:
    import hashlib
    norm_sec = re.sub(r"\s+", " ", (section_path or "General")).strip()
    norm_txt = re.sub(r"\s+", " ", (text or "")).strip()
    return hashlib.sha256(f"{norm_sec}|{norm_txt}#0".encode("utf-8")).hexdigest()


async def backfill_legacy_qdrant_points(qc: AsyncQdrantClient) -> int:
    """Idempotently enrich pre-versioning Qdrant points with doc_family_id, is_active, chunk_hash, and strict_local_only."""
    from app.core.database import list_documents
    docs = await list_documents(approved_only=False)
    by_filename = {str(d.get("filename") or "").strip(): d for d in docs if d.get("filename")}
    if not by_filename:
        return 0

    updated = 0
    offset = None
    while True:
        pts, next_offset = await qc.scroll(
            collection_name=COLLECTION_NAME,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for pt in pts:
            pl = pt.payload or {}
            if pl.get("doc_family_id") and ("is_active" in pl) and pl.get("chunk_hash") and ("strict_local_only" in pl):
                continue
            src = str(pl.get("source_file") or pl.get("source") or "").strip()
            doc_row = by_filename.get(src)
            patch: Dict[str, Any] = {}
            if not pl.get("doc_family_id") and doc_row and doc_row.get("doc_family_id"):
                patch["doc_family_id"] = doc_row["doc_family_id"]
            if "doc_version" not in pl:
                patch["doc_version"] = int((doc_row or {}).get("doc_version") or 1)
            if "is_active" not in pl:
                patch["is_active"] = True
            if "strict_local_only" not in pl:
                patch["strict_local_only"] = bool(int((doc_row or {}).get("strict_local_only") or 0))
            if not pl.get("display_name"):
                patch["display_name"] = (doc_row or {}).get("display_name") or src or "Knowledge Base"
            if not pl.get("effective_date"):
                patch["effective_date"] = (doc_row or {}).get("effective_date") or str((doc_row or {}).get("uploaded_at") or "")[:10]
            if not pl.get("source_locator"):
                cidx = pl.get("chunk_index")
                patch["source_locator"] = f"Chunk {cidx}" if cidx is not None else "Document Excerpt"
            if not pl.get("chunk_hash"):
                txt = str(pl.get("text") or pl.get("page_content") or "")
                patch["chunk_hash"] = _compute_legacy_chunk_hash(str(pl.get("section_path") or "General"), txt)
            if patch:
                await qc.set_payload(collection_name=COLLECTION_NAME, payload=patch, points=[pt.id])
                updated += 1
        if next_offset is None:
            break
        offset = next_offset
    if updated:
        logger.info(f"[Qdrant] Backfilled versioning payloads on {updated} legacy points.")
    return updated


def _build_family_selector(identifier: str, doc_family_id: Optional[str] = None):
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    should = []
    if doc_family_id:
        should.append(FieldCondition(key="doc_family_id", match=MatchValue(value=str(doc_family_id))))
    if identifier:
        should.append(FieldCondition(key="source_file", match=MatchValue(value=str(identifier))))
        should.append(FieldCondition(key="source", match=MatchValue(value=str(identifier))))
    return Filter(should=should)


async def set_document_approval_in_qdrant(
    filename: str,
    is_approved: bool,
    *,
    doc_family_id: Optional[str] = None,
) -> bool:
    """Updates approval status flag in Qdrant payloads across a document family (or legacy filename)."""
    client = get_qdrant_client()
    if not client:
        return False
    try:
        await client.set_payload(
            collection_name=COLLECTION_NAME,
            payload={"is_approved": bool(is_approved)},
            points=_build_family_selector(filename, doc_family_id),
        )
        return True
    except Exception as e:
        logger.error(f"[Qdrant] Failed to update document approval in Qdrant for {filename}: {e}")
        return False


async def set_document_visibility_in_qdrant(
    filename: str,
    visibility: str,
    *,
    doc_family_id: Optional[str] = None,
) -> bool:
    """Update visibility payload across all chunks belonging to a document family."""
    if visibility not in ("public", "admin_only", "quarantined"):
        raise ValueError("Invalid visibility value.")
    client = get_qdrant_client()
    if not client:
        return False
    try:
        await client.set_payload(
            collection_name=COLLECTION_NAME,
            payload={"visibility": visibility},
            points=_build_family_selector(filename, doc_family_id),
        )
        return True
    except Exception as e:
        logger.error(f"[Qdrant] Failed to update document visibility in Qdrant for {filename}: {e}")
        return False


async def set_document_strict_local_in_qdrant(
    filename: str,
    strict_local_only: bool,
    *,
    doc_family_id: Optional[str] = None,
) -> bool:
    """Update strict_local_only flag across all chunks belonging to a document family."""
    client = get_qdrant_client()
    if not client:
        return False
    try:
        await client.set_payload(
            collection_name=COLLECTION_NAME,
            payload={"strict_local_only": bool(strict_local_only)},
            points=_build_family_selector(filename, doc_family_id),
        )
        return True
    except Exception as e:
        logger.error(f"[Qdrant] Failed to update strict_local_only in Qdrant for {filename}: {e}")
        return False


async def delete_document_family_in_qdrant(
    filename: str,
    *,
    doc_family_id: Optional[str] = None,
) -> bool:
    """Delete all Qdrant chunks matching doc_family_id (plus legacy source_file fallback)."""
    client = get_qdrant_client()
    if not client:
        return False
    try:
        await client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=_build_family_selector(filename, doc_family_id),
        )
        return True
    except Exception as e:
        logger.error(f"[Qdrant] Failed to delete Qdrant points for {filename}: {e}")
        return False


async def verify_document_visibility_in_qdrant(
    filename: str,
    expected_visibility: str,
    *,
    doc_family_id: Optional[str] = None,
) -> Tuple[bool, int, int]:
    """Verify all active chunks for a document family carry expected_visibility. Returns (ok, total, matched)."""
    client = get_qdrant_client()
    if not client:
        return False, 0, 0
    try:
        doc_filter = _build_family_selector(filename, doc_family_id)
        total = 0
        matched = 0
        offset = None
        while True:
            pts, next_offset = await client.scroll(
                collection_name=COLLECTION_NAME,
                scroll_filter=doc_filter,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for pt in pts:
                pl = pt.payload or {}
                if pl.get("is_active") is False:
                    continue
                total += 1
                if pl.get("visibility") == expected_visibility:
                    matched += 1
            if next_offset is None:
                break
            offset = next_offset
        return total == matched, total, matched
    except Exception as e:
        logger.error(f"[Qdrant] Failed to verify document visibility for {filename}: {e}")
        return False, 0, 0


_WORD_TO_DIGIT = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}


def _extract_lexical_anchors(query: str) -> List[str]:
    """Extract explicit template/form/section identifiers (e.g. 'email 6', '974', 'section 2.3')
    so cross-encoder reranking never fails closed when the exact named artifact is present.
    """
    if not query:
        return []
    q_low = query.lower()
    anchors: List[str] = []
    for m in re.finditer(r"\bemail\s+(\d+|zero|one|two|three|four|five|six|seven|eight|nine)\b", q_low):
        num = _WORD_TO_DIGIT.get(m.group(1), m.group(1))
        anchors.append(f"email {num}")
    for m in re.finditer(r"\bsection\s+(\d+(?:\.\d+)*)\b", q_low):
        anchors.append(m.group(1))
    for m in re.finditer(r"\b(\d{3,4})\s+form\b|\bform\s+(\d{3,4})\b", q_low):
        code = m.group(1) or m.group(2)
        if code:
            anchors.append(code)
    return list(dict.fromkeys(anchors))


_QUERY_STOPWORDS = frozenset({
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
    "is", "are", "was", "were", "am", "be", "been", "being",
    "do", "does", "did", "have", "has", "had", "can", "could", "would", "should", "will", "shall", "may", "might", "must",
    "the", "a", "an", "and", "or", "but", "if", "of", "in", "on", "at", "to", "for", "from", "with", "by", "about",
    "as", "into", "like", "through", "after", "over", "between", "out", "against", "during", "without", "before", "under",
    "around", "among", "this", "that", "these", "those", "it", "its", "they", "them", "their", "he", "him", "his",
    "she", "her", "we", "our", "you", "your", "me", "my", "mine",
    "suffering", "tell", "give", "show", "find", "list", "describe", "explain", "mean",
    "many", "much", "some", "any", "all", "no", "not", "only", "very", "just", "more", "most", "other", "such",
    "also", "then", "than", "here", "there", "please",
})


def _extract_content_tokens(text: str) -> List[str]:
    """Extract normalized non-stopword alphanumeric tokens for domain-agnostic matching."""
    if not text:
        return []
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    out: List[str] = []
    seen = set()
    for tok in raw_tokens:
        if len(tok) < 2 or tok in _QUERY_STOPWORDS:
            continue
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def should_decompose_voice_query(query: str) -> bool:
    """Return True when a voice query has >=1 content word (including single-entity lookups) or >=3 word tokens."""
    if not query:
        return False
    return (
        len(_extract_content_tokens(query)) >= 1
        or len(re.findall(r"[a-z0-9]{2,}", query.lower())) >= 3
    )


def _compute_token_match_score(query_tokens: List[str], doc_text: str) -> float:
    """Compute domain-agnostic exact + mild ASR/OCR prefix/fuzzy token coverage in [0.0, 1.0].

    Rules:
    - Exact token match -> 1.0
    - Prefix match: both tokens len >= 4 and len(shorter)/len(longer) >= 0.65 -> 0.75
    - Fuzzy match (SequenceMatcher): both tokens len >= 5 and ratio >= 0.82 -> 0.75
    """
    if not query_tokens or not doc_text:
        return 0.0
    doc_tokens = _extract_content_tokens(doc_text)
    if not doc_tokens:
        return 0.0
    doc_set = set(doc_tokens)
    total = 0.0
    for qt in query_tokens:
        if qt in doc_set:
            total += 1.0
            continue
        best_approx = 0.0
        q_len = len(qt)
        if q_len >= 4:
            for dt in doc_tokens:
                d_len = len(dt)
                if d_len < 4:
                    continue
                shorter, longer = (q_len, d_len) if q_len <= d_len else (d_len, q_len)
                if (dt.startswith(qt) or qt.startswith(dt)) and (shorter / longer) >= 0.65:
                    best_approx = 0.90
                    break
                if q_len >= 5 and d_len >= 5 and abs(q_len - d_len) <= 2:
                    if difflib.SequenceMatcher(None, qt, dt).ratio() >= 0.82:
                        best_approx = 0.75
        total += best_approx
    return round(total / len(query_tokens), 4)


def expand_query_for_retrieval(query: str) -> str:
    """Domain-agnostic query normalizer (zero domain-specific keyword lists)."""
    if not query:
        return ""
    return re.sub(r"\s+", " ", query).strip()


def build_visibility_filter(
    allowed_visibilities: Tuple[str, ...],
    *,
    is_local_llm: bool = False,
    doc_family_ids: Optional[List[str]] = None,
):
    """Build mandatory Qdrant pre-retrieval Filter requiring approved + allowed visibility + active + privacy gate."""
    from qdrant_client.models import Filter, FieldCondition, MatchAny, MatchValue
    eff_vis = [v for v in (allowed_visibilities or ("public",)) if v in ("public", "admin_only")]
    if not eff_vis:
        eff_vis = ["__none__"]
    must = [
        FieldCondition(key="is_approved", match=MatchValue(value=True)),
        FieldCondition(key="visibility", match=MatchAny(any=eff_vis)),
    ]
    clean_fams = [str(f).strip() for f in (doc_family_ids or []) if f and str(f).strip()]
    if clean_fams:
        must.append(FieldCondition(key="doc_family_id", match=MatchAny(any=clean_fams)))
    must_not = [FieldCondition(key="is_active", match=MatchValue(value=False))]
    if not is_local_llm:
        must_not.append(FieldCondition(key="strict_local_only", match=MatchValue(value=True)))
    return Filter(must=must, must_not=must_not)


def _apply_section_diversity(
    surviving: List[Dict[str, Any]],
    top_k: int,
    *,
    max_per_section: int = 2,
) -> List[Dict[str, Any]]:
    """Select top_k chunks in descending score order while capping chunks per (doc_family_id, section_path)."""
    if not surviving or top_k <= 0:
        return []
    if max_per_section <= 0:
        return surviving[:top_k]

    sec_counts: Dict[Tuple[str, str], int] = {}
    selected: List[Dict[str, Any]] = []
    overflow: List[Dict[str, Any]] = []
    for d in surviving:
        fam_key = str(d.get("doc_family_id") or d.get("source_file") or "")
        sec_key = str(d.get("section_path") or d.get("source_locator") or "General")
        key = (fam_key, sec_key)
        cnt = sec_counts.get(key, 0)
        if cnt < max_per_section:
            sec_counts[key] = cnt + 1
            selected.append(d)
            if len(selected) >= top_k:
                break
        else:
            overflow.append(d)

    if len(selected) < top_k and overflow:
        for d in overflow:
            selected.append(d)
            if len(selected) >= top_k:
                break

    selected.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return selected[:top_k]


async def _embed_queries_dense(
    queries: List[str],
    active_dim: int,
) -> Tuple[List[List[float]], str, str, int, str, Optional[float]]:
    """Generate dense embeddings for 1..N queries matching the active Qdrant collection dimension."""
    embed_prov = "local"
    embed_model = DENSE_MODEL_NAME
    embed_tokens = sum(max(1, len(q) // 4) for q in queries)
    embed_source = "estimated_chars"
    embed_prov_cost: Optional[float] = None

    if active_dim == 768 and settings.GEMINI_API_KEY:
        from google import genai
        g_client = genai.Client(api_key=settings.GEMINI_API_KEY)
        embed_prov = "gemini"
        embed_model = "text-embedding-004"

        async def _gem_one(q: str) -> List[float]:
            resp = await g_client.aio.models.embed_content(model=embed_model, contents=q)
            return list(resp.embedding.values if hasattr(resp, "embedding") else resp.embeddings[0].values)

        dense_vectors = await asyncio.gather(*(_gem_one(q) for q in queries))
        return list(dense_vectors), embed_prov, embed_model, embed_tokens, embed_source, embed_prov_cost

    if active_dim in (1536, 3072) and (settings.effective_embedding_api_key or settings.OPENAI_API_KEY):
        api_key = settings.effective_embedding_api_key or settings.OPENAI_API_KEY
        base_url = settings.effective_embedding_base_url or "https://api.openai.com/v1"
        embed_prov = settings.effective_embedding_provider or "openai"
        embed_model = settings.effective_embedding_model or "text-embedding-3-small"
        async with httpx.AsyncClient(timeout=10.0) as http_client:
            resp = await http_client.post(
                f"{base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": embed_model, "input": queries},
            )
            resp_json = resp.json()
            dense_vectors = [item["embedding"] for item in resp_json["data"]]
            usage = resp_json.get("usage") if isinstance(resp_json.get("usage"), dict) else {}
            in_tok = int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
            if in_tok > 0:
                embed_tokens = in_tok
                embed_source = "provider_exact"
            if isinstance(usage.get("cost"), (int, float)):
                embed_prov_cost = float(usage["cost"])
        return dense_vectors, embed_prov, embed_model, embed_tokens, embed_source, embed_prov_cost

    dense_emb = get_dense_embeddings()
    if len(queries) == 1:
        dense_vectors = [await dense_emb.aembed_query(queries[0])]
    else:
        dense_vectors = await asyncio.to_thread(dense_emb.embed_documents, queries)
    return dense_vectors, embed_prov, embed_model, embed_tokens, embed_source, embed_prov_cost


def _slice_for_rerank(text: str, query_tokens: List[str], max_chars: int = 950) -> str:
    """Slice long chunks for cross-encoder reranking while stripping redundant table dividers
    and centering on late query tokens (especially numeric/ID tokens) beyond the head window."""
    if not text:
        return ""
    cleaned = re.sub(r"\n?\|(?:[\s:\-]*\|)+\s*", "\n", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    t_low = cleaned.lower()
    head_limit = max(120, max_chars - 160)
    head_low = t_low[:head_limit]
    late_hits: List[Tuple[int, int]] = []
    for tok in query_tokens:
        if len(tok) < 3:
            continue
        tl = tok.lower()
        if tl in head_low:
            continue
        p = t_low.find(tl)
        if p >= 0:
            late_hits.append((0 if any(ch.isdigit() for ch in tok) else 1, p))
    if not late_hits:
        return cleaned[:max_chars]
    late_hits.sort()
    hit_pos = late_hits[0][1]
    header_len = min(180, len(cleaned))
    nl_head = cleaned.find("\n", 40)
    if 0 < nl_head < 220:
        header_len = nl_head + 1
    lead_len = min(max(180, max_chars // 2), len(cleaned))
    nl_lead = cleaned.find("\n", lead_len)
    if 0 < nl_lead <= lead_len + 40 and nl_lead < max_chars - 140:
        lead_len = nl_lead + 1
    mid_low = t_low[header_len:lead_len]
    has_mid_token_hit = any(len(tok) >= 3 and tok.lower() in mid_low for tok in query_tokens)
    anchor_lead = lead_len if has_mid_token_hit else header_len
    body_budget = max_chars - anchor_lead - 5
    if body_budget < 100:
        return cleaned[:max_chars]
    start = max(anchor_lead, hit_pos - body_budget // 3)
    end = min(len(cleaned), start + body_budget)
    start = max(anchor_lead, end - body_budget)
    return cleaned[:anchor_lead] + "\n...\n" + cleaned[start:end]


async def multi_query_search_qdrant(
    queries: List[str],
    top_k: int = 4,
    min_score_threshold: Optional[float] = None,
    chunk_floor: Optional[float] = None,
    allow_proxy: bool = True,
    user_role: str = "user",
    allowed_visibilities: Optional[Tuple[str, ...]] = None,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    channel: Optional[str] = None,
    is_local_llm: bool = False,
    primary_query: Optional[str] = None,
    doc_family_ids: Optional[List[str]] = None,
    max_per_section: int = 2,
    latency_profile: Literal["text", "voice"] = "text",
    _forward_queries: bool = True,
) -> Tuple[List[Dict[str, Any]], float]:
    """Domain-agnostic Multi-Query Hybrid Search with RRF fusion, RBAC/privacy gates,
    ASR/OCR token tolerance, batched multi-query cross-encoder reranking,
    per-chunk relevance filtering (no sub-floor backfill), and per-section diversity."""
    eff_profile: Literal["text", "voice"] = "voice" if str(latency_profile or "text").strip().lower() == "voice" else "text"
    is_voice = eff_profile == "voice"
    max_q_cap = 2 if is_voice else 4
    eff_top_k = min(top_k, 5) if is_voice else top_k

    clean_queries: List[str] = []
    seen_q = set()
    for raw_q in (queries or []):
        nq = expand_query_for_retrieval(str(raw_q or ""))
        if not nq or nq.upper() in ("", "N/A", "NONE", "NULL"):
            continue
        low_q = nq.lower()
        if low_q not in seen_q:
            seen_q.add(low_q)
            clean_queries.append(nq)
        if len(clean_queries) >= max_q_cap:
            break

    if not clean_queries:
        return [], 0.0

    eff_primary = expand_query_for_retrieval(primary_query or clean_queries[0]) or clean_queries[0]

    tel_ctx = get_telemetry_context()
    eff_user_id = user_id if user_id is not None else tel_ctx.get("user_id")
    eff_session_id = session_id if session_id is not None else tel_ctx.get("session_id")
    eff_channel = channel if channel is not None else tel_ctx.get("channel")

    from app.auth.acl import allowed_visibilities_for_role
    role_scope = allowed_visibilities_for_role(user_role)
    if allowed_visibilities is not None:
        eff_visibilities = tuple(v for v in allowed_visibilities if v in role_scope)
    else:
        eff_visibilities = role_scope
    if not eff_visibilities:
        return [], 0.0

    t_total_start = time.perf_counter()

    async def _proxy_search() -> Tuple[List[Dict[str, Any]], float]:
        http_c = get_http_client()
        t_proxy0 = time.perf_counter()
        proxy_payload: Dict[str, Any] = {
            "query": eff_primary,
            "top_k": top_k,
            "user_role": user_role,
            "allowed_visibilities": list(eff_visibilities),
            "user_id": eff_user_id,
            "session_id": eff_session_id,
            "channel": eff_channel,
            "is_local_llm": bool(is_local_llm),
            "max_per_section": int(max_per_section),
            "latency_profile": eff_profile,
        }
        if _forward_queries:
            proxy_payload["queries"] = clean_queries
        if doc_family_ids:
            proxy_payload["doc_family_ids"] = list(doc_family_ids)
        if min_score_threshold is not None:
            proxy_payload["min_score_threshold"] = min_score_threshold
        if chunk_floor is not None:
            proxy_payload["chunk_floor"] = chunk_floor
        from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
        res = await http_c.post(
            "http://127.0.0.1:8000/api/internal-search",
            json=proxy_payload,
            headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
        )
        t_proxy_ms = (time.perf_counter() - t_proxy0) * 1000
        t_total_ms = (time.perf_counter() - t_total_start) * 1000
        if res.status_code == 200:
            data = res.json()
            docs = data.get("docs", [])
            max_score = float(data.get("max_score", 0.0))
            logger.info(
                f"[PERF][qdrant_proxy] total_http_ms={t_proxy_ms:.2f}ms total_retrieval_ms={t_total_ms:.2f}ms "
                f"status={res.status_code} hits={len(docs)} max_score={max_score:.3f}"
            )
            return docs, max_score
        if res.status_code == 503:
            logger.error("[ERROR] Internal search proxy returned HTTP 503 (qdrant unavailable)")
            raise QdrantUnavailableError("Qdrant service unavailable (HTTP 503)")
        logger.warning(f"[WARN] Internal search proxy returned HTTP {res.status_code}")
        return [], 0.0

    async def _run_proxy_safe() -> Tuple[List[Dict[str, Any]], float]:
        try:
            return await _proxy_search()
        except QdrantUnavailableError:
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            logger.error(f"[ERROR] Internal search proxy connection failed: {e}")
            raise QdrantUnavailableError(f"Cannot connect to internal search proxy: {e}") from e
        except Exception as e:
            logger.warning(f"[WARN] Internal search proxy failed: {type(e).__name__}: {e}")
            return [], 0.0

    # Worker process fast-path: proxy search to FastAPI server without touching local disk lock
    if os.environ.get("IS_WORKER") == "1" and allow_proxy and os.environ.get("IS_FASTAPI_SERVER") != "1":
        return await _run_proxy_safe()

    t_init_ms = 0.0
    if _client is None and os.environ.get("IS_WORKER") != "1":
        t_init0 = time.perf_counter()
        try:
            await init_qdrant()
            t_init_ms = (time.perf_counter() - t_init0) * 1000
        except Exception as e:
            logger.info(f"[Qdrant] In-process client initialization skipped ({e}); falling back to search proxy.")

    q_client = get_qdrant_client()
    if q_client is None:
        if not allow_proxy or os.environ.get("IS_FASTAPI_SERVER") == "1":
            logger.warning("[WARN] Local Qdrant client unavailable and proxying disabled.")
            raise QdrantUnavailableError("Local Qdrant client unavailable")
        return await _run_proxy_safe()

    t_embed0 = time.perf_counter()
    coll_info = await get_active_collection_info(COLLECTION_NAME)
    active_dim = int(coll_info.get("dense_dim", 384) or 384)
    dense_vectors, embed_prov, embed_model, embed_tokens, embed_source, embed_prov_cost = await _embed_queries_dense(
        clean_queries, active_dim
    )
    sparse_emb = get_sparse_embeddings()
    sparse_vectors = list(sparse_emb.embed(clean_queries))
    t_embed_ms = (time.perf_counter() - t_embed0) * 1000
    _record_qdrant_telemetry(
        capability="embedding",
        operation="kb_embed_query",
        provider=embed_prov,
        model_id=embed_model,
        input_tokens=embed_tokens,
        usage_source=embed_source,
        latency_ms=t_embed_ms,
        provider_cost_usd=embed_prov_cost,
        channel_override=eff_channel,
        user_id_override=eff_user_id,
        session_id_override=eff_session_id,
    )

    clean_fam_filter = [str(f).strip() for f in (doc_family_ids or []) if f and str(f).strip()]
    allowed_fam_set = set(clean_fam_filter) if clean_fam_filter else None
    auth_filter = build_visibility_filter(
        eff_visibilities,
        is_local_llm=is_local_llm,
        doc_family_ids=clean_fam_filter or None,
    )

    async def _query_one(d_vec: List[float], s_vec: Any) -> List[Any]:
        prefetch = [
            Prefetch(
                query=d_vec,
                using="dense",
                filter=auth_filter,
                limit=60,
            ),
            Prefetch(
                query=SparseVector(
                    indices=s_vec.indices.tolist(),
                    values=s_vec.values.tolist(),
                ),
                using="sparse",
                filter=auth_filter,
                limit=60,
            ),
        ]
        for attempt in range(3):
            try:
                res = await q_client.query_points(
                    collection_name=COLLECTION_NAME,
                    prefetch=prefetch,
                    query=FusionQuery(fusion=Fusion.RRF),
                    query_filter=auth_filter,
                    with_vectors=["dense"],
                    limit=60,
                )
                return list(res.points if hasattr(res, "points") else res)
            except Exception as exc:
                if attempt == 2:
                    raise exc
                await asyncio.sleep(0.5)
        return []

    t_query0 = time.perf_counter()
    per_query_points = await asyncio.gather(
        *(_query_one(d_vec, s_vec) for d_vec, s_vec in zip(dense_vectors, sparse_vectors))
    )
    t_query_ms = (time.perf_counter() - t_query0) * 1000

    # Deduplicate by point ID and fuse rankings via RRF across queries
    fused_by_id: Dict[str, Dict[str, Any]] = {}
    for q_idx, pts in enumerate(per_query_points):
        q_is_non_primary = clean_queries[q_idx].lower() != eff_primary.lower()
        for rank, hit in enumerate(pts):
            hid = str(hit.id)
            rrf_contrib = 1.0 / (60.0 + rank)
            entry = fused_by_id.get(hid)
            if entry is None:
                fused_by_id[hid] = {
                    "hit": hit,
                    "rrf": rrf_contrib,
                    "best_q_idx": q_idx if q_is_non_primary else None,
                    "best_rank": rank if q_is_non_primary else 999999,
                    "prim_rank": rank if q_idx == 0 else 999999,
                    "non_prim_rrf": rrf_contrib if q_is_non_primary else 0.0,
                }
            else:
                entry["rrf"] += rrf_contrib
                if q_is_non_primary:
                    entry["non_prim_rrf"] += rrf_contrib
                if q_idx == 0 and rank < entry["prim_rank"]:
                    entry["prim_rank"] = rank
                if q_is_non_primary and rank < entry["best_rank"]:
                    entry["best_rank"] = rank
                    entry["best_q_idx"] = q_idx

    if not fused_by_id:
        logger.info(
            f"[PERF][qdrant_local_hybrid] queries={len(clean_queries)} init_ms={t_init_ms:.2f}ms "
            f"embed_ms={t_embed_ms:.1f}ms query_ms={t_query_ms:.2f}ms "
            f"total_ms={(time.perf_counter() - t_total_start)*1000:.1f}ms hits=0"
        )
        return [], 0.0

    import numpy as np
    q_vecs_norm = []
    for d_vec in dense_vectors:
        qv = np.array(d_vec, dtype=np.float32)
        qn = np.linalg.norm(qv)
        if qn > 0:
            qv /= qn
        q_vecs_norm.append(qv)

    from app.core.database import get_documents_auth_map
    lookup_keys = []
    for entry in fused_by_id.values():
        pl = entry["hit"].payload or {}
        if pl.get("doc_family_id"):
            lookup_keys.append(str(pl["doc_family_id"]).strip())
        src_val = str(pl.get("source_file") or pl.get("source") or "").strip()
        if src_val:
            lookup_keys.append(src_val)
    auth_map = await get_documents_auth_map(lookup_keys)

    all_query_tokens = _extract_content_tokens(" ".join(clean_queries + [eff_primary]))
    prim_only_tokens = _extract_content_tokens(eff_primary)
    prim_tok_set = {t.lower() for t in prim_only_tokens}
    non_prim_toks = _extract_content_tokens(
        " ".join(q for q in clean_queries if q.lower() != eff_primary.lower())
    )
    sub_only_tokens = [t for t in non_prim_toks if t.lower() not in prim_tok_set] or non_prim_toks
    max_rrf = max((e["rrf"] for e in fused_by_id.values()), default=1.0) or 1.0

    candidate_docs: List[Dict[str, Any]] = []
    for entry in fused_by_id.values():
        hit = entry["hit"]
        payload = hit.payload or {}
        # Fail-closed payload check
        if payload.get("is_active") is False:
            continue
        if payload.get("is_approved") is not True:
            continue
        if not is_local_llm and payload.get("strict_local_only") is True:
            continue
        chunk_vis = payload.get("visibility")
        if chunk_vis not in eff_visibilities:
            continue
        # Fail-closed authoritative SQLite metadata verification
        src_name = str(payload.get("source_file") or payload.get("source") or "").strip()
        fam_id = str(payload.get("doc_family_id") or "").strip()
        if allowed_fam_set is not None and fam_id not in allowed_fam_set:
            continue
        auth_row = (auth_map.get(fam_id) if fam_id else None) or auth_map.get(src_name)
        if auth_row is None:
            continue
        if int(auth_row.get("is_approved", 0) or 0) != 1:
            continue
        if auth_row.get("visibility") not in eff_visibilities:
            continue
        if not is_local_llm and bool(int(auth_row.get("strict_local_only", 0) or 0)):
            continue
        eff_fam = str(auth_row.get("doc_family_id") or fam_id or "").strip()
        if allowed_fam_set is not None and eff_fam not in allowed_fam_set:
            continue

        text = payload.get("text") or payload.get("page_content") or ""
        if not text:
            continue

        doc_vec = getattr(hit, "vector", None)
        best_q_idx = entry["best_q_idx"]
        raw_cos = 0.0
        calib_cos = 0.0
        sub_cos = 0.0
        if isinstance(doc_vec, dict) and "dense" in doc_vec and doc_vec["dense"]:
            v = np.array(doc_vec["dense"], dtype=np.float32)
            v_norm = np.linalg.norm(v)
            if v_norm > 0:
                v /= v_norm
            cos_per_q = [float(np.dot(qv, v)) for qv in q_vecs_norm]
            best_cos_idx = max(range(len(cos_per_q)), key=lambda i: cos_per_q[i])
            raw_cos = cos_per_q[best_cos_idx]
            calib_cos = max(0.0, (raw_cos - 0.585) / 0.35)
            non_prim_indices = [i for i, q_str in enumerate(clean_queries) if q_str.lower() != eff_primary.lower()]
            if non_prim_indices:
                best_non_prim_cos_idx = max(non_prim_indices, key=lambda i: cos_per_q[i])
                sub_cos = max(0.0, (cos_per_q[best_non_prim_cos_idx] - 0.585) / 0.35)
                if best_q_idx is None or cos_per_q[best_non_prim_cos_idx] > cos_per_q[best_q_idx]:
                    best_q_idx = best_non_prim_cos_idx

        token_cov = _compute_token_match_score(all_query_tokens, text)
        prim_token_cov = _compute_token_match_score(prim_only_tokens, text)
        sub_token_cov = _compute_token_match_score(sub_only_tokens, text) if sub_only_tokens else 0.0
        rrf_norm = entry["rrf"] / max_rrf
        non_prim_rrf_norm = entry.get("non_prim_rrf", 0.0) / max_rrf
        pre_rank = rrf_norm + 0.15 * calib_cos + 0.55 * token_cov

        best_subquery_str = clean_queries[best_q_idx] if best_q_idx is not None else eff_primary

        candidate_docs.append({
            "id": f"chunk_{hit.id}",
            "text": text,
            "score": round(calib_cos, 4),
            "cos_score": round(calib_cos, 4),
            "raw_cos": raw_cos,
            "token_cov": token_cov,
            "prim_token_cov": round(prim_token_cov, 4),
            "sub_token_cov": round(sub_token_cov, 4),
            "pre_rank": round(pre_rank, 4),
            "prim_rank": entry.get("prim_rank", 999999),
            "sub_cos": sub_cos,
            "non_prim_rrf_norm": non_prim_rrf_norm,
            "best_subquery": best_subquery_str,
            "source_file": auth_row.get("filename") or src_name,
            "display_name": auth_row.get("display_name") or payload.get("display_name") or src_name,
            "doc_family_id": eff_fam,
            "doc_version": int(auth_row.get("doc_version") or payload.get("doc_version") or 1),
            "source_locator": payload.get("source_locator") or (f"Chunk {payload.get('chunk_index', 0)}"),
            "section_path": payload.get("section_path") or "",
            "effective_date": auth_row.get("effective_date") or payload.get("effective_date") or str(auth_row.get("updated_at") or "")[:10],
            "visibility": auth_row.get("visibility"),
            "strict_local_only": bool(int(auth_row.get("strict_local_only", 0) or 0)),
            "chunk_index": payload.get("chunk_index", 0),
        })

    if not candidate_docs:
        return [], 0.0

    # Pre-rank candidates by fused RRF + calibrated cosine + domain-agnostic token coverage
    candidate_docs.sort(key=lambda x: x["pre_rank"], reverse=True)

    unique_sources = len({d.get("source_file") for d in candidate_docs})
    max_candidates = (
        min(len(candidate_docs), 14)
        if is_voice
        else min(len(candidate_docs), max(16, eff_top_k * 2 + 4))
    )
    max_per_source = (
        max_candidates
        if unique_sources <= 1
        else max(4 if is_voice else 6, max_candidates // min(unique_sources, 3))
    )

    seen_sources: Dict[str, int] = {}
    top_candidates: List[Dict[str, Any]] = []
    chosen_ids = set()
    # Reserve slots for top primary-query hits + top expansion-query hits in multi-query voice mode
    if len(clean_queries) > 1:
        if is_voice:
            prim_by_rank = sorted(
                candidate_docs,
                key=lambda x: (x.get("prim_rank", 999999), -x["pre_rank"]),
            )[:4]
            prim_by_rank_ids = {d["id"] for d in prim_by_rank}
            prim_by_pre = sorted(
                (
                    d
                    for d in candidate_docs
                    if d["id"] not in prim_by_rank_ids and d.get("prim_rank", 999999) < 10
                ),
                key=lambda x: (-float(x.get("prim_token_cov", 0.0)), x["prim_rank"], -x["pre_rank"]),
            )[:2]
            prim_reserve = prim_by_rank + prim_by_pre
            prim_reserve_ids = {d["id"] for d in prim_reserve}
            sub_reserve = sorted(
                (
                    d
                    for d in candidate_docs
                    if d["id"] not in prim_reserve_ids and d.get("non_prim_rrf_norm", 0.0) > 0.0
                ),
                key=lambda x: (
                    float(x.get("sub_cos", 0.0))
                    + 0.5 * float(x.get("non_prim_rrf_norm", 0.0))
                    + 0.25 * float(x.get("sub_token_cov", 0.0))
                    + 0.35 * float(x.get("token_cov", 0.0))
                ),
                reverse=True,
            )[:8]
            initial_pool = prim_reserve + sub_reserve
        else:
            initial_pool = sorted(
                (d for d in candidate_docs if d.get("prim_rank", 999999) < max(10, eff_top_k)),
                key=lambda x: x["prim_rank"],
            )[: max(6, eff_top_k)]
        for d in initial_pool:
            cid = d["id"]
            if cid not in chosen_ids and len(top_candidates) < max_candidates:
                chosen_ids.add(cid)
                src = d.get("source_file", "unknown")
                seen_sources[src] = seen_sources.get(src, 0) + 1
                top_candidates.append(d)

    overflow_candidates: List[Dict[str, Any]] = []
    for d in candidate_docs:
        if d["id"] in chosen_ids or len(top_candidates) >= max_candidates:
            continue
        src = d.get("source_file", "unknown")
        if seen_sources.get(src, 0) < max_per_source:
            seen_sources[src] = seen_sources.get(src, 0) + 1
            chosen_ids.add(d["id"])
            top_candidates.append(d)
        else:
            overflow_candidates.append(d)
    if len(top_candidates) < max_candidates and overflow_candidates:
        for d in overflow_candidates:
            if d["id"] in chosen_ids:
                continue
            chosen_ids.add(d["id"])
            top_candidates.append(d)
            if len(top_candidates) >= max_candidates:
                break

    # Step 4: Apply Cross-Encoder Reranker
    # - Voice profile: single batched ONNX call (<= 10 primary + <= 4 sub-query pairs = <= 14 total)
    #   strictly bounded by 3.5s timeout with graceful RRF+cosine+token fallback.
    # - Text profile: fuller two-stage cross-encoder scoring preserving Hop-1 recall.
    reranker = get_reranker()
    if reranker is not None:
        try:
            t_rerank0 = time.perf_counter()
            slice_chars = 520 if is_voice else 950
            doc_texts = [_slice_for_rerank(d["text"] or "", all_query_tokens, max_chars=slice_chars) for d in top_candidates]
            prim_grammar_stops = {
                "what", "is", "are", "was", "were", "the", "a", "an", "of", "in", "on", "to",
                "for", "from", "with", "by", "about", "tell", "me", "please", "can", "you",
                "do", "does", "did", "has", "have", "had", "who", "where", "when", "why", "how",
            }
            primary_content_tokens = [
                t for t in re.findall(r"[a-z0-9]{2,}", eff_primary.lower()) if t not in prim_grammar_stops
            ]
            dense_semantic_match = any(d.get("cos_score", 0.0) > 0.0 for d in top_candidates) or (
                len(primary_content_tokens) == 1
                and any(
                    float(d.get("prim_token_cov", 0.0)) >= 0.75 and float(d.get("raw_cos", 0.0)) >= 0.45
                    for d in top_candidates
                )
            )
            lexical_anchors = _extract_lexical_anchors(" ".join([eff_primary] + clean_queries))
            gate_threshold = min_score_threshold if min_score_threshold is not None else settings.RERANKER_GATE_THRESHOLD

            sub_best_raw: Dict[int, float] = {}
            sub_best_norm: Dict[int, float] = {}
            non_prim_queries = [q for q in clean_queries if q.lower() != eff_primary.lower()][: (1 if is_voice else 2)]

            if is_voice:
                pairs: List[Tuple[str, str]] = [(eff_primary, dt) for dt in doc_texts]
                sub_pair_meta: List[Tuple[int, int]] = []  # (candidate_idx, pair_idx)
                if non_prim_queries and len(pairs) < 16:
                    sq = non_prim_queries[0]
                    sub_budget = min(4, 16 - len(pairs))
                    sub_order = sorted(
                        range(len(top_candidates)),
                        key=lambda idx: (
                            float(top_candidates[idx].get("sub_cos", 0.0))
                            + 0.45 * float(top_candidates[idx].get("non_prim_rrf_norm", 0.0))
                            + 0.30 * float(top_candidates[idx].get("sub_token_cov", 0.0))
                            + 0.35 * float(top_candidates[idx].get("token_cov", 0.0))
                        ),
                        reverse=True,
                    )[:sub_budget]
                    for c_idx in sub_order:
                        sub_pair_meta.append((c_idx, len(pairs)))
                        pairs.append((sq, doc_texts[c_idx]))

                total_pairs_scored = len(pairs)
                if hasattr(reranker, "rerank_pairs"):
                    coro_rerank = asyncio.to_thread(lambda: list(reranker.rerank_pairs(pairs)))
                else:
                    async def _fallback_mock_rerank() -> List[float]:
                        out_p = await asyncio.to_thread(lambda: list(reranker.rerank(eff_primary, doc_texts)))
                        out_list = [float(x) for x in out_p]
                        if sub_pair_meta:
                            sq = non_prim_queries[0]
                            sub_txts = [doc_texts[ci] for ci, _ in sub_pair_meta]
                            out_s = await asyncio.to_thread(lambda: list(reranker.rerank(sq, sub_txts)))
                            out_list.extend(float(x) for x in out_s)
                        return out_list
                    coro_rerank = _fallback_mock_rerank()

                try:
                    all_voice_scores = await asyncio.wait_for(coro_rerank, timeout=3.5)
                except asyncio.TimeoutError:
                    rerank_ms = (time.perf_counter() - t_rerank0) * 1000
                    logger.warning(
                        f"[VoiceBudget] Cross-encoder exceeded 3.5s budget ({rerank_ms:.1f}ms, pairs={total_pairs_scored}); "
                        "falling back to fused RRF+cosine+token ranking"
                    )
                    raise TimeoutError("voice_rerank_budget_exceeded")

                primary_raw_scores = all_voice_scores[: len(doc_texts)]
                prim_norm_scores = [
                    (1.0 / (1.0 + math.exp(-(float(rs) + 3.0)))) * (1.0 if dense_semantic_match else 0.30)
                    for rs in primary_raw_scores
                ]
                for c_idx, p_idx in sub_pair_meta:
                    r_val = float(all_voice_scores[p_idx])
                    n_val = (1.0 / (1.0 + math.exp(-(r_val + 3.0)))) * (1.0 if dense_semantic_match else 0.30)
                    sub_best_norm[c_idx] = n_val
                    sub_best_raw[c_idx] = r_val
            else:
                if hasattr(reranker, "rerank_pairs"):
                    primary_raw_scores = await asyncio.to_thread(
                        lambda: list(reranker.rerank_pairs([(eff_primary, dt) for dt in doc_texts]))
                    )
                else:
                    primary_raw_scores = await asyncio.to_thread(
                        lambda: list(reranker.rerank(eff_primary, doc_texts))
                    )

                prim_norm_scores = [
                    (1.0 / (1.0 + math.exp(-(float(rs) + 3.0)))) * (1.0 if dense_semantic_match else 0.30)
                    for rs in primary_raw_scores
                ]
                max_prim = max(prim_norm_scores) if prim_norm_scores else 0.0
                prim_eff_floor = max(float(chunk_floor or settings.RERANKER_CHUNK_FLOOR), max_prim * 0.25)
                prim_passing_cnt = sum(1 for s in prim_norm_scores if s >= prim_eff_floor)

                total_pairs_scored = len(doc_texts)
                need_stage2 = (
                    bool(non_prim_queries)
                    and not (max_prim >= 0.85 and prim_passing_cnt >= min(eff_top_k, len(top_candidates)))
                )
                if need_stage2:
                    stage2_order = sorted(
                        range(len(top_candidates)),
                        key=lambda idx: (
                            prim_norm_scores[idx] + 0.25 * float(top_candidates[idx].get("token_cov", 0.0))
                        ),
                        reverse=True,
                    )[: min(len(top_candidates), 8)]

                    stage2_pairs: List[Tuple[str, str]] = []
                    stage2_cidx: List[int] = []
                    for sq in non_prim_queries:
                        for c_idx in stage2_order:
                            stage2_pairs.append((sq, doc_texts[c_idx]))
                            stage2_cidx.append(c_idx)

                    total_pairs_scored += len(stage2_pairs)
                    if hasattr(reranker, "rerank_pairs"):
                        s2_raw = await asyncio.to_thread(lambda: list(reranker.rerank_pairs(stage2_pairs)))
                    else:
                        s2_raw = []
                        for sq in non_prim_queries:
                            s_batch = await asyncio.to_thread(
                                lambda q=sq, txts=[doc_texts[ci] for ci in stage2_order]: list(reranker.rerank(q, txts))
                            )
                            s2_raw.extend(s_batch)

                    for c_idx, rs in zip(stage2_cidx, s2_raw):
                        r_val = float(rs)
                        n_val = (1.0 / (1.0 + math.exp(-(r_val + 3.0)))) * (1.0 if dense_semantic_match else 0.30)
                        if n_val > sub_best_norm.get(c_idx, float("-inf")):
                            sub_best_norm[c_idx] = n_val
                            sub_best_raw[c_idx] = r_val

            rerank_ms = (time.perf_counter() - t_rerank0) * 1000
            rerank_tokens = max(1, (total_pairs_scored * (len(eff_primary) + slice_chars)) // 4)
            _record_qdrant_telemetry(
                capability="rerank",
                operation="rerank",
                provider="local",
                model_id=RERANKER_MODEL_NAME,
                input_tokens=rerank_tokens,
                usage_source="estimated_chars",
                latency_ms=rerank_ms,
                channel_override=eff_channel,
                user_id_override=eff_user_id,
                session_id_override=eff_session_id,
            )

            for c_idx, d in enumerate(top_candidates):
                raw_primary = float(primary_raw_scores[c_idx])
                prim_score = prim_norm_scores[c_idx]
                best_raw = raw_primary
                eff_score = prim_score
                if c_idx in sub_best_norm:
                    sub_weight = 0.90 if (all_query_tokens and float(d.get("token_cov", 0.0)) <= 0.0) else 0.95
                    weighted_sub = sub_best_norm[c_idx] * sub_weight
                    if weighted_sub > eff_score:
                        eff_score = weighted_sub
                        best_raw = sub_best_raw[c_idx]

                base_score = round(eff_score, 4)
                if (
                    len(primary_content_tokens) == 1
                    and float(d.get("prim_token_cov", 0.0)) >= 0.75
                    and float(d.get("raw_cos", 0.0)) >= 0.45
                ):
                    token_floor = round(
                        min(
                            0.50,
                            0.30
                            + 0.08 * float(d.get("prim_token_cov", 0.0))
                            + 0.12 * eff_score,
                        ),
                        4,
                    )
                    base_score = max(base_score, token_floor)
                if lexical_anchors and dense_semantic_match and d.get("cos_score", 0.0) >= 0.15:
                    txt_low = (d.get("text") or "").lower()
                    if any(re.search(rf"\b{re.escape(a)}\b", txt_low) for a in lexical_anchors):
                        base_score = round(min(0.95, max(base_score, float(d.get("cos_score", 0.0)) + 0.25)), 4)

                d["score"] = base_score
                d["raw_rerank"] = float(best_raw)

            top_candidates.sort(key=lambda x: x["score"], reverse=True)
            max_score = top_candidates[0]["score"] if top_candidates else 0.0

            if max_score < gate_threshold:
                logger.info(
                    f"[PERF][qdrant_reranker] Fail-closed: max_score={max_score:.4f} < gate_threshold={gate_threshold:.4f} "
                    f"in {rerank_ms:.1f}ms hits=0"
                )
                return [], float(max_score)

            floor = chunk_floor if chunk_floor is not None else settings.RERANKER_CHUNK_FLOOR
            effective_floor = max(float(floor), round(max_score * 0.25, 4)) if float(floor) > 0.0 else 0.0
            # Strictly filter every chunk against effective_floor (NEVER backfill sub-floor or unreranked chunks)
            surviving = [d for d in top_candidates if d["score"] >= effective_floor]
            docs = _apply_section_diversity(surviving, eff_top_k, max_per_section=max_per_section)

            for d in docs:
                d.pop("best_subquery", None)

            t_total_ms = (time.perf_counter() - t_total_start) * 1000
            logger.info(
                f"[PERF][qdrant_reranker] profile={eff_profile} queries={len(clean_queries)} candidates={len(top_candidates)} "
                f"pairs={total_pairs_scored} t_embed_ms={t_embed_ms:.1f} t_qdrant_ms={t_query_ms:.1f} "
                f"t_rerank_ms={rerank_ms:.1f} t_total_ms={t_total_ms:.1f} "
                f"hits={len(docs)} max_score={max_score:.3f} (gate={gate_threshold:.2f}, eff_floor={effective_floor:.3f})"
            )
            return docs, float(max_score)
        except Exception as e:
            logger.warning(f"[WARN] Cross-Encoder reranking failed/timed out ({e}), falling back to fused RRF+cosine+token ranking.")

    # Graceful fallback (no reranker or voice 3.5s CPU budget exceeded): keep RBAC/is_active/strict_local_only & diversity
    for d in candidate_docs:
        fused_fallback = round(
            min(0.95, 0.55 * min(1.0, float(d.get("pre_rank", 0.0))) + 0.30 * float(d.get("cos_score", 0.0)) + 0.25 * float(d.get("token_cov", 0.0))),
            4,
        )
        if float(d.get("cos_score", 0.0)) > 0.0 or float(d.get("token_cov", 0.0)) > 0.0:
            d["score"] = max(float(d.get("score", 0.0)), fused_fallback)
    candidate_docs.sort(key=lambda x: x["score"], reverse=True)
    max_score = candidate_docs[0]["score"] if candidate_docs else 0.0
    dense_threshold = min_score_threshold if min_score_threshold is not None else settings.FALLBACK_SCORE_THRESHOLD
    if max_score < dense_threshold:
        return [], float(max_score)
    eff_dense_floor = max(float(dense_threshold), round(max_score * 0.25, 4)) if float(dense_threshold) > 0.0 else 0.0
    surviving_dense = [d for d in candidate_docs if d["score"] >= eff_dense_floor]
    docs = _apply_section_diversity(surviving_dense, eff_top_k, max_per_section=max_per_section)
    for d in docs:
        d.pop("best_subquery", None)

    logger.info(
        f"[PERF][qdrant_hybrid_calibrated] profile={eff_profile} queries={len(clean_queries)} init_ms={t_init_ms:.2f}ms "
        f"embed_ms={t_embed_ms:.1f}ms query_ms={t_query_ms:.2f}ms "
        f"total_ms={(time.perf_counter() - t_total_start)*1000:.1f}ms hits={len(docs)} max_score={max_score:.3f}"
    )
    return docs, float(max_score)


async def search_qdrant(
    query: str,
    top_k: int = 4,
    min_score_threshold: Optional[float] = None,
    chunk_floor: Optional[float] = None,
    allow_proxy: bool = True,
    user_role: str = "user",
    allowed_visibilities: Optional[Tuple[str, ...]] = None,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    channel: Optional[str] = None,
    is_local_llm: bool = False,
    doc_family_ids: Optional[List[str]] = None,
    max_per_section: int = 2,
    queries: Optional[List[str]] = None,
    primary_query: Optional[str] = None,
    latency_profile: Literal["text", "voice"] = "text",
) -> Tuple[List[Dict[str, Any]], float]:
    """Single-or-multi-query convenience wrapper over multi_query_search_qdrant."""
    return await multi_query_search_qdrant(
        queries=queries or [query],
        top_k=top_k,
        min_score_threshold=min_score_threshold,
        chunk_floor=chunk_floor,
        allow_proxy=allow_proxy,
        user_role=user_role,
        allowed_visibilities=allowed_visibilities,
        user_id=user_id,
        session_id=session_id,
        channel=channel,
        is_local_llm=is_local_llm,
        primary_query=primary_query or query,
        doc_family_ids=doc_family_ids,
        max_per_section=max_per_section,
        latency_profile=latency_profile,
        _forward_queries=(queries is not None),
    )
