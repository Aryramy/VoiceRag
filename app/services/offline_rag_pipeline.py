import os
import re
import math
import time
import uuid
import inspect
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any, Union, Tuple, AsyncGenerator

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    SparseVectorParams,
    SparseVector,
    PointStruct,
    Prefetch,
    FusionQuery,
    Fusion,
    Modifier,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
    PayloadSchemaType,
)
from fastembed import SparseTextEmbedding

logger = logging.getLogger("offline_rag_pipeline")


@dataclass
class OfflineRAGConfig:
    ollama_base_url: str = "http://127.0.0.1:11434"
    chat_runtime: str = "ollama"
    chat_base_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen3.5:4b"
    embed_model: str = "qwen3-embedding:0.6b"
    embed_query_instruction: str = "Instruct: Given a user question, retrieve relevant passages that answer it.\nQuery: "
    rerank_enabled: bool = True
    rerank_model: Optional[str] = "BAAI/bge-reranker-v2-m3"
    rerank_threshold: float = 0.35
    prefetch_limit: int = 30
    fusion_limit: int = 15
    final_top_k: int = 4
    qdrant_path: str = "./qdrant_local_db"
    fastembed_cache_dir: str = "./.fastembed_cache"
    offline_only: bool = False
    chat_api_key: Optional[str] = None
    disable_thinking: bool = True
    scrub_think_tags: bool = True
    max_tokens: int = 250
    num_ctx: int = 8192


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_title: str
    section_title: str
    text: str
    score: float


def chunk_with_parent_titles(
    text: str,
    doc_title: str,
    section_title: str = "General",
    chunk_words: int = 350,
    overlap_words: int = 50
) -> List[Dict[str, Any]]:
    """
    Chunks document text by word count with specified overlap.
    Prefixes each chunk body with: [Document: {doc_title} | Section: {section_title}]\n{body}
    Assigns each chunk a unique chunk_id like: {slug}_c{idx}
    """
    if not text or not text.strip():
        return []

    clean_slug = re.sub(r'[^a-zA-Z0-9_-]', '_', doc_title.lower()).strip('_')
    if not clean_slug:
        clean_slug = "doc"

    words = text.split()
    if not words:
        return []

    chunks: List[Dict[str, Any]] = []
    step = max(1, chunk_words - overlap_words)

    idx = 0
    for i in range(0, len(words), step):
        chunk_slice = words[i:i + chunk_words]
        body = " ".join(chunk_slice)
        chunk_id = f"{clean_slug}_c{idx}"
        prefixed_text = f"[Document: {doc_title} | Section: {section_title}]\n{body}"
        chunks.append({
            "chunk_id": chunk_id,
            "doc_title": doc_title,
            "section_title": section_title,
            "text": prefixed_text,
            "body": body,
            "chunk_index": idx,
        })
        idx += 1
        if i + chunk_words >= len(words):
            break

    return chunks


class OfflineRAGPipeline:
    def __init__(
        self,
        qdrant_client: QdrantClient,
        fastembed_cache_dir: str = "./.fastembed_cache",
        offline_only: bool = False,
        **kwargs: Any,
    ):
        """
        Initializes the Offline RAG Pipeline.
        Accepts an injected QdrantClient singleton (never calls QdrantClient(path=...) internally).
        """
        self.qdrant = qdrant_client
        self.fastembed_cache_dir = fastembed_cache_dir
        self.offline_only = offline_only

        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        try:
            self._bm25 = SparseTextEmbedding(
                model_name="Qdrant/bm25",
                cache_dir=fastembed_cache_dir,
                local_files_only=offline_only,
            )
        except Exception as e:
            logger.warning(f"[OfflineRAG] BM25 init with local_files_only={offline_only} failed: {e}. Retrying default init...")
            self._bm25 = SparseTextEmbedding(
                model_name="Qdrant/bm25",
                cache_dir=fastembed_cache_dir,
            )

        self._reranker_cache: Dict[Tuple[str, bool], Any] = {}
        self._dim_cache: Dict[str, int] = {}

    async def _call_qdrant(self, method_name: str, *args, **kwargs) -> Any:
        """
        Executes a Qdrant client call safely without blocking the event loop.
        Wraps synchronous QdrantClient methods in asyncio.to_thread.
        """
        method = getattr(self.qdrant, method_name)
        if inspect.iscoroutinefunction(method):
            return await method(*args, **kwargs)
        res = await asyncio.to_thread(method, *args, **kwargs)
        if inspect.isawaitable(res):
            return await res
        return res

    def _get_reranker(self, model_name: str, offline_only: bool = False) -> Any:
        """
        Lazy-loads CrossEncoder from sentence_transformers with seq length capped at 1024.
        """
        cache_key = (model_name, offline_only)
        if cache_key in self._reranker_cache:
            return self._reranker_cache[cache_key]

        from sentence_transformers import CrossEncoder

        try:
            encoder = CrossEncoder(model_name, max_length=1024, local_files_only=offline_only)
        except TypeError:
            try:
                encoder = CrossEncoder(model_name, max_length=1024)
            except TypeError:
                encoder = CrossEncoder(model_name)

        if hasattr(encoder, "max_length") and (encoder.max_length is None or encoder.max_length > 1024):
            encoder.max_length = 1024
        if hasattr(encoder, "tokenizer") and hasattr(encoder.tokenizer, "model_max_length"):
            if encoder.tokenizer.model_max_length > 1024:
                encoder.tokenizer.model_max_length = 1024

        self._reranker_cache[cache_key] = encoder
        return encoder

    async def _embed_dense(
        self,
        cfg: OfflineRAGConfig,
        texts: Union[str, List[str]],
        is_query: bool = False
    ) -> List[List[float]]:
        """
        Calls Ollama /api/embed with validated URL and optional query instruction prefix.
        """
        from app.services.local_llm_service import validate_and_normalize_local_url

        clean_url = validate_and_normalize_local_url(cfg.ollama_base_url, require_v1=False)
        embed_url = f"{clean_url}/api/embed"

        raw_texts = [texts] if isinstance(texts, str) else list(texts)
        if is_query and cfg.embed_query_instruction:
            input_texts = [f"{cfg.embed_query_instruction}{t}" for t in raw_texts]
        else:
            input_texts = raw_texts

        payload: Dict[str, Any] = {
            "model": cfg.embed_model,
            "input": input_texts,
        }

        timeout_cfg = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
            resp = await client.post(embed_url, json=payload)
            if resp.status_code != 200:
                err_text = resp.text
                raise RuntimeError(f"Ollama embed call failed ({resp.status_code}): {err_text}")
            data = resp.json()
            latency_ms = (time.perf_counter() - t0) * 1000

            if raw_texts != ["dimension probe"]:
                try:
                    from app.core.database import get_telemetry_context, record_usage_background
                    ctx = get_telemetry_context()
                    prompt_eval_count = int(data.get("prompt_eval_count") or 0)
                    est_tokens = prompt_eval_count if prompt_eval_count > 0 else sum(
                        max(1, len(t) // 4) for t in input_texts
                    )
                    record_usage_background(
                        request_id=str(uuid.uuid4()),
                        session_id=ctx.get("session_id"),
                        user_id=ctx.get("user_id"),
                        channel=ctx.get("channel") or ("text" if is_query else "ingestion"),
                        capability="embedding",
                        operation="kb_embed_query" if is_query else "kb_embed_ingest",
                        provider="local",
                        model_id=cfg.embed_model,
                        input_tokens=est_tokens,
                        usage_source="provider_exact" if prompt_eval_count > 0 else "estimated_chars",
                        latency_ms=latency_ms,
                        status="success",
                    )
                except Exception as tel_err:
                    logger.warning(f"[Telemetry] OfflineRAG embed telemetry failed: {tel_err}")

            if "embeddings" in data:
                return data["embeddings"]
            elif "embedding" in data:
                return [data["embedding"]]
            else:
                raise ValueError(f"Unexpected response structure from Ollama /api/embed: {data}")

    async def _ensure_collection(self, cfg: OfflineRAGConfig) -> str:
        """
        Auto-detects dense embedding dimension via test probe on first call,
        constructs dynamic collection name kb_offline_{slug}_{embed_dim}d,
        and verifies or creates collection with hybrid dense and sparse (BM25 IDF) vector configs.
        """
        if cfg.embed_model in self._dim_cache:
            embed_dim = self._dim_cache[cfg.embed_model]
        else:
            probe = await self._embed_dense(cfg, ["dimension probe"], is_query=False)
            if not probe or not probe[0]:
                raise ValueError(f"Failed to probe embedding dimension for model '{cfg.embed_model}'")
            embed_dim = len(probe[0])
            self._dim_cache[cfg.embed_model] = embed_dim
            logger.info(f"[OfflineRAG] Auto-detected embedding dimension for '{cfg.embed_model}': {embed_dim}d")

        slug = re.sub(r"[^a-z0-9]+", "_", cfg.embed_model.lower()).strip("_")
        collection_name = f"kb_offline_{slug}_{embed_dim}d"

        exists = await self._call_qdrant("collection_exists", collection_name=collection_name)
        if not exists:
            logger.info(f"[OfflineRAG] Creating hybrid collection '{collection_name}' with dense={embed_dim}d and sparse BM25")
            await self._call_qdrant(
                "create_collection",
                collection_name=collection_name,
                vectors_config={"dense": VectorParams(size=embed_dim, distance=Distance.COSINE)},
                sparse_vectors_config={"bm25": SparseVectorParams(modifier=Modifier.IDF)},
            )
        for idx_field, idx_schema in (
            ("visibility", PayloadSchemaType.KEYWORD),
            ("is_approved", PayloadSchemaType.BOOL),
            ("doc_title", PayloadSchemaType.KEYWORD),
        ):
            try:
                await self._call_qdrant(
                    "create_payload_index",
                    collection_name=collection_name,
                    field_name=idx_field,
                    field_schema=idx_schema,
                )
            except Exception:
                pass
        return collection_name

    async def index_document(
        self,
        cfg: OfflineRAGConfig,
        text: str,
        doc_title: str,
        section_title: str = "General",
        visibility: str = "admin_only",
    ) -> Dict[str, Any]:
        """
        Chunks text, computes dense embeddings and BM25 sparse vectors, builds PointStructs,
        and upserts points into Qdrant collection via asyncio.to_thread.
        """
        chunks = chunk_with_parent_titles(
            text=text,
            doc_title=doc_title,
            section_title=section_title
        )
        if not chunks:
            return {"success": True, "indexed_chunks": 0, "collection": ""}

        coll_name = await self._ensure_collection(cfg)
        chunk_texts = [c["text"] for c in chunks]

        # 1. Compute dense embeddings via Ollama /api/embed
        dense_vectors = await self._embed_dense(cfg, chunk_texts, is_query=False)

        # 2. Compute BM25 sparse vectors in background worker thread
        def _compute_bm25_batch(texts: List[str]):
            return list(self._bm25.embed(texts))

        sparse_embeddings = await asyncio.to_thread(_compute_bm25_batch, chunk_texts)

        vis_val = visibility if visibility in ("public", "admin_only") else "admin_only"
        # 3. Assemble PointStruct list
        points: List[PointStruct] = []
        for c, dense_vec, sparse_emb in zip(chunks, dense_vectors, sparse_embeddings):
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, c["chunk_id"]))
            sparse_vector = SparseVector(
                indices=list(sparse_emb.indices),
                values=[float(v) for v in sparse_emb.values],
            )
            pt = PointStruct(
                id=point_id,
                vector={
                    "dense": [float(x) for x in dense_vec],
                    "bm25": sparse_vector,
                },
                payload={
                    "chunk_id": c["chunk_id"],
                    "doc_title": c["doc_title"],
                    "section_title": c["section_title"],
                    "text": c["text"],
                    "body": c.get("body", ""),
                    "chunk_index": c.get("chunk_index", 0),
                    "is_approved": True,
                    "visibility": vis_val,
                }
            )
            points.append(pt)

        # 4. Upsert points into Qdrant
        await self._call_qdrant("upsert", collection_name=coll_name, points=points)
        try:
            from app.core.database import record_document
            await record_document(doc_title, len(points), status="indexed", is_approved=1, visibility=vis_val)
        except Exception:
            pass
        logger.info(f"[OfflineRAG] Upserted {len(points)} chunks into '{coll_name}' for '{doc_title}' (visibility={vis_val})")

        return {
            "success": True,
            "indexed_chunks": len(points),
            "collection": coll_name,
        }

    async def retrieve(
        self,
        cfg: OfflineRAGConfig,
        query: str,
        user_role: str = "user",
        allowed_visibilities: Optional[Tuple[str, ...]] = None,
    ) -> List[RetrievedChunk]:
        """
        Executes hybrid dense + BM25 search fused with RRF and pre-retrieval visibility filter,
        followed by authoritative metadata verification and optional CrossEncoder reranking.
        """
        from app.auth.acl import allowed_visibilities_for_role
        role_scope = allowed_visibilities_for_role(user_role)
        eff_visibilities = (
            tuple(v for v in allowed_visibilities if v in role_scope)
            if allowed_visibilities is not None
            else role_scope
        )
        if not eff_visibilities:
            return []

        coll_name = await self._ensure_collection(cfg)

        # 1. Compute query dense embedding
        dense_embeds = await self._embed_dense(cfg, [query], is_query=True)
        if not dense_embeds or not dense_embeds[0]:
            return []
        dense_query_vec = [float(x) for x in dense_embeds[0]]

        # 2. Compute query BM25 sparse vector
        def _embed_query_sparse(q: str):
            if hasattr(self._bm25, "query_embed"):
                return list(self._bm25.query_embed(q))
            return list(self._bm25.embed([q]))

        sparse_res = await asyncio.to_thread(_embed_query_sparse, query)
        sparse_emb = sparse_res[0]
        sparse_query_vec = SparseVector(
            indices=list(sparse_emb.indices),
            values=[float(v) for v in sparse_emb.values],
        )

        # 3. Hybrid Qdrant search with RRF fusion and pre-retrieval authorization filter
        auth_filter = Filter(
            must=[
                FieldCondition(key="is_approved", match=MatchValue(value=True)),
                FieldCondition(key="visibility", match=MatchAny(any=list(eff_visibilities))),
            ]
        )
        prefetch_dense = Prefetch(
            query=dense_query_vec,
            using="dense",
            filter=auth_filter,
            limit=cfg.prefetch_limit,
        )
        prefetch_bm25 = Prefetch(
            query=sparse_query_vec,
            using="bm25",
            filter=auth_filter,
            limit=cfg.prefetch_limit,
        )

        query_resp = await self._call_qdrant(
            "query_points",
            collection_name=coll_name,
            prefetch=[prefetch_dense, prefetch_bm25],
            query=FusionQuery(fusion=Fusion.RRF),
            query_filter=auth_filter,
            limit=cfg.fusion_limit,
            with_payload=True,
        )

        raw_points = getattr(query_resp, "points", query_resp)
        if not raw_points:
            return []

        # Authoritative post-retrieval verification before reranking
        from app.core.database import get_documents_auth_map
        doc_titles = [str((pt.payload or {}).get("doc_title") or "").strip() for pt in raw_points]
        auth_map = await get_documents_auth_map(doc_titles)
        points = []
        for pt in raw_points:
            pl = pt.payload or {}
            if pl.get("is_approved") is not True or pl.get("visibility") not in eff_visibilities:
                continue
            dt = str(pl.get("doc_title") or "").strip()
            row = auth_map.get(dt)
            if row is None or int(row.get("is_approved", 0) or 0) != 1 or row.get("visibility") not in eff_visibilities:
                continue
            points.append(pt)
        if not points:
            return []

        # 4. CrossEncoder reranking (if enabled)
        if cfg.rerank_enabled and cfg.rerank_model:
            pairs = [(query, pt.payload.get("text", "")) for pt in points]
            try:
                t_rerank0 = time.perf_counter()
                encoder = self._get_reranker(cfg.rerank_model, cfg.offline_only)
                logits = await asyncio.to_thread(encoder.predict, pairs)
                rerank_ms = (time.perf_counter() - t_rerank0) * 1000
                try:
                    from app.core.database import get_telemetry_context, record_usage_background
                    ctx = get_telemetry_context()
                    rerank_tokens = sum(max(1, (len(q) + len(d)) // 4) for q, d in pairs)
                    record_usage_background(
                        request_id=str(uuid.uuid4()),
                        session_id=ctx.get("session_id"),
                        user_id=ctx.get("user_id"),
                        channel=ctx.get("channel") or "text",
                        capability="rerank",
                        operation="rerank",
                        provider="local",
                        model_id=cfg.rerank_model,
                        input_tokens=rerank_tokens,
                        usage_source="estimated_chars",
                        latency_ms=rerank_ms,
                        status="success",
                    )
                except Exception as tel_err:
                    logger.warning(f"[Telemetry] OfflineRAG rerank telemetry failed: {tel_err}")

                scored_candidates: List[Tuple[float, Any]] = []
                for pt, logit in zip(points, logits):
                    prob = 1.0 / (1.0 + math.exp(-float(logit)))
                    if prob >= cfg.rerank_threshold:
                        scored_candidates.append((prob, pt))

                scored_candidates.sort(key=lambda x: x[0], reverse=True)
                top_candidates = scored_candidates[:cfg.final_top_k]

                return [
                    RetrievedChunk(
                        chunk_id=pt.payload.get("chunk_id", str(pt.id)),
                        doc_title=pt.payload.get("doc_title", ""),
                        section_title=pt.payload.get("section_title", "General"),
                        text=pt.payload.get("text", ""),
                        score=prob,
                    )
                    for prob, pt in top_candidates
                ]
            except Exception as e:
                logger.warning(f"[OfflineRAG] Reranking failed with '{cfg.rerank_model}': {e}. Falling back to RRF rank.")

        # Fallback / reranker disabled: return top RRF results
        top_points = points[:cfg.final_top_k]
        return [
            RetrievedChunk(
                chunk_id=pt.payload.get("chunk_id", str(pt.id)),
                doc_title=pt.payload.get("doc_title", ""),
                section_title=pt.payload.get("section_title", "General"),
                text=pt.payload.get("text", ""),
                score=float(getattr(pt, "score", 0.0) or 0.0),
            )
            for pt in top_points
        ]

    async def stream_answer(
        self,
        cfg: OfflineRAGConfig,
        query: str,
        user_role: str = "user",
    ) -> AsyncGenerator[str, None]:
        """
        Retrieves grounded chunks for query and streams LLM answer.
        CRITICAL RULE: If 0 chunks return / survive threshold, immediately yields refusal
        and returns immediately without calling LLM.
        """
        chunks = await self.retrieve(cfg, query, user_role=user_role)

        # Critical short-circuit rule
        if not chunks:
            yield "I could not find relevant information in your local documents to answer that."
            return

        # Context assembly citing chunk IDs
        context_parts = []
        for c in chunks:
            context_parts.append(f"[{c.chunk_id}]\n{c.text}")
        context_block = "\n\n".join(context_parts)

        system_prompt = (
            "You are an assistant answering questions strictly based on the provided local reference documents.\n"
            "Strict Grounding Rules:\n"
            "1. Rely solely on the provided context passages to formulate your answer.\n"
            "2. Cite your sources using the chunk IDs like [chunk_id].\n"
            "3. Language mirroring: Always reply in the exact same language as the user query.\n"
            "4. If the context does not contain the answer, say: 'I could not find relevant information in your local documents to answer that.'\n"
            "5. Keep the response concise, clear, and factual."
        )

        user_content = f"Reference Documents:\n{context_block}\n\nUser Question: {query}"
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        from app.services.local_llm_service import stream_local_chat

        async for token in stream_local_chat(
            runtime=cfg.chat_runtime,
            base_url=cfg.chat_base_url,
            model=cfg.chat_model,
            messages=messages,
            max_tokens=cfg.max_tokens,
            disable_thinking=cfg.disable_thinking,
            scrub_think_tags=cfg.scrub_think_tags,
            api_key=cfg.chat_api_key or "",
            num_ctx=cfg.num_ctx,
        ):
            yield token


# Module Singletons
_instance: Optional[OfflineRAGPipeline] = None


def init_offline_rag_pipeline(
    qdrant_client: Any,
    fastembed_cache_dir: str = "./.fastembed_cache",
    offline_only: bool = False,
    **kwargs: Any,
) -> OfflineRAGPipeline:
    """
    Initializes and sets the singleton OfflineRAGPipeline instance.
    """
    global _instance
    _instance = OfflineRAGPipeline(
        qdrant_client=qdrant_client,
        fastembed_cache_dir=fastembed_cache_dir,
        offline_only=offline_only,
        **kwargs,
    )
    return _instance


def get_offline_rag_pipeline() -> OfflineRAGPipeline:
    """
    Retrieves the singleton OfflineRAGPipeline instance or initializes it lazily.
    """
    global _instance
    if _instance is None:
        try:
            from qdrant_client import QdrantClient
            from app.config import settings
            offline_path = getattr(settings, "OFFLINE_QDRANT_PATH", "./qdrant_local_db") or "./qdrant_local_db"
            os.makedirs(offline_path, exist_ok=True)
            offline_client = QdrantClient(path=offline_path)
            _instance = init_offline_rag_pipeline(
                qdrant_client=offline_client,
                embed_model=getattr(settings, "OFFLINE_EMBED_MODEL", "qwen3-embedding:0.6b"),
                rerank_model=getattr(settings, "OFFLINE_RERANK_MODEL", "BAAI/bge-reranker-v2-m3"),
                rerank_threshold=getattr(settings, "OFFLINE_RERANK_THRESHOLD", 0.35),
            )
        except Exception as e:
            raise RuntimeError(f"OfflineRAGPipeline initialization failed: {e}") from e
    return _instance


def close_offline_rag_pipeline():
    """
    Closes the underlying Qdrant client connection and resets singleton.
    """
    global _instance
    if _instance is not None:
        if hasattr(_instance, "qdrant") and _instance.qdrant is not None:
            try:
                close_fn = getattr(_instance.qdrant, "close", None)
                if callable(close_fn):
                    res = close_fn()
                    if inspect.isawaitable(res):
                        try:
                            loop = asyncio.get_running_loop()
                            loop.create_task(res)
                        except RuntimeError:
                            asyncio.run(res)
            except Exception as e:
                logger.warning(f"[OfflineRAG] Error closing qdrant client: {e}")
        _instance = None


# Export shim so backend.services.offline_rag_pipeline resolves cleanly
import sys
import types

if "backend" not in sys.modules:
    backend_mod = types.ModuleType("backend")
    backend_mod.__path__ = []
    sys.modules["backend"] = backend_mod
if "backend.services" not in sys.modules:
    services_mod = types.ModuleType("backend.services")
    services_mod.__path__ = []
    sys.modules["backend.services"] = services_mod
    setattr(sys.modules["backend"], "services", services_mod)

sys.modules["backend.services.offline_rag_pipeline"] = sys.modules[__name__]
setattr(sys.modules["backend.services"], "offline_rag_pipeline", sys.modules[__name__])
