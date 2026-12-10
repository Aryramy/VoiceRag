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
from fastembed.rerank.cross_encoder import TextCrossEncoder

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
    doc_version: int = 1
    source_locator: str = ""
    effective_date: str = ""
    doc_family_id: str = ""
    display_name: str = ""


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

    def _get_reranker(self, model_name: str, offline_only: bool = False) -> TextCrossEncoder:
        """
        Lazy-loads FastEmbed ONNX TextCrossEncoder, falling back gracefully to
        BAAI/bge-reranker-base if the configured model is not supported by FastEmbed.
        """
        fallback_model = "BAAI/bge-reranker-base"
        supported_map = {
            m["model"].lower(): m["model"]
            for m in TextCrossEncoder.list_supported_models()
            if m.get("model")
        }
        requested = (model_name or "").strip()
        resolved_model = supported_map.get(requested.lower())
        if not resolved_model:
            logger.warning(
                f"[OfflineRAG] Rerank model '{model_name}' is not supported by FastEmbed TextCrossEncoder; "
                f"falling back to '{fallback_model}'."
            )
            resolved_model = supported_map.get(fallback_model.lower(), fallback_model)

        cache_key = (resolved_model, offline_only)
        if cache_key in self._reranker_cache:
            return self._reranker_cache[cache_key]

        try:
            encoder = TextCrossEncoder(
                model_name=resolved_model,
                cache_dir=self.fastembed_cache_dir,
                local_files_only=offline_only,
            )
        except TypeError:
            if offline_only:
                raise
            encoder = TextCrossEncoder(
                model_name=resolved_model,
                cache_dir=self.fastembed_cache_dir,
            )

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
            ("doc_family_id", PayloadSchemaType.KEYWORD),
            ("is_active", PayloadSchemaType.BOOL),
            ("strict_local_only", PayloadSchemaType.BOOL),
            ("doc_version", PayloadSchemaType.INTEGER),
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

    async def delete_document_family(
        self,
        cfg: OfflineRAGConfig,
        *,
        doc_family_id: Optional[str] = None,
        doc_title: Optional[str] = None,
    ) -> None:
        slug = re.sub(r"[^a-z0-9]+", "_", cfg.embed_model.lower()).strip("_")
        # Attempt cleanup across known cached collections matching embed model or existing collections
        try:
            collections_resp = await self._call_qdrant("get_collections")
            coll_names = [c.name for c in getattr(collections_resp, "collections", []) if c.name.startswith("kb_offline_")]
        except Exception:
            coll_names = []
        if cfg.embed_model in self._dim_cache:
            target = f"kb_offline_{slug}_{self._dim_cache[cfg.embed_model]}d"
            if target not in coll_names:
                coll_names.append(target)

        should = []
        if doc_family_id:
            should.append(FieldCondition(key="doc_family_id", match=MatchValue(value=str(doc_family_id))))
        if doc_title:
            should.append(FieldCondition(key="doc_title", match=MatchValue(value=str(doc_title))))
        if not should or not coll_names:
            return
        flt = Filter(should=should)
        for cname in coll_names:
            try:
                await self._call_qdrant("delete", collection_name=cname, points_selector=flt)
            except Exception:
                pass

    async def sync_chunks_delta(
        self,
        cfg: OfflineRAGConfig,
        *,
        chunks: List[Dict[str, Any]],
        doc_family_id: str,
        doc_title: str,
        display_name: Optional[str] = None,
        doc_version: int = 1,
        visibility: str = "admin_only",
        is_approved: bool = True,
        strict_local_only: bool = False,
        effective_date: str = "",
    ) -> Dict[str, Any]:
        """Delta-sync pre-parsed chunks into kb_offline_* with zero-downtime staged cutover."""
        if not chunks:
            return {"success": True, "indexed_chunks": 0, "reused_chunks": 0, "embedded_chunks": 0, "deleted_chunks": 0, "collection": ""}

        from app.core.delta_sync import compute_chunk_hashes
        chunk_hashes = [c.get("chunk_hash") for c in chunks]
        if any(not h for h in chunk_hashes):
            chunk_hashes = compute_chunk_hashes(chunks)

        coll_name = await self._ensure_collection(cfg)
        vis_val = visibility if visibility in ("public", "admin_only") else "admin_only"
        disp = display_name or doc_title

        # Scroll existing active points for this family or legacy doc_title
        should_flt = [FieldCondition(key="doc_family_id", match=MatchValue(value=doc_family_id))]
        if doc_title:
            should_flt.append(FieldCondition(key="doc_title", match=MatchValue(value=doc_title)))
        existing_by_hash: Dict[str, List[Any]] = {}
        all_existing_ids: List[Any] = []
        offset = None
        while True:
            pts, next_offset = await self._call_qdrant(
                "scroll",
                collection_name=coll_name,
                scroll_filter=Filter(should=should_flt),
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for pt in pts:
                pl = pt.payload or {}
                if pl.get("is_active") is False:
                    continue
                all_existing_ids.append(pt.id)
                ch = pl.get("chunk_hash")
                if ch:
                    existing_by_hash.setdefault(str(ch), []).append(pt.id)
            if next_offset is None:
                break
            offset = next_offset

        reused_updates: List[Tuple[Any, Dict[str, Any]]] = []
        to_embed: List[Tuple[int, Dict[str, Any], str]] = []
        kept_ids: set = set()
        for idx, (c, chash) in enumerate(zip(chunks, chunk_hashes)):
            pool = existing_by_hash.get(chash)
            loc = c.get("source_locator") or c.get("section_path") or c.get("section_title") or "General"
            meta_payload = {
                "doc_family_id": doc_family_id,
                "doc_title": doc_title,
                "display_name": disp,
                "doc_version": int(doc_version),
                "source_locator": loc,
                "section_title": c.get("section_path") or c.get("section_title") or "General",
                "chunk_index": int(c.get("chunk_index", idx)),
                "chunk_hash": chash,
                "is_approved": bool(is_approved),
                "visibility": vis_val,
                "strict_local_only": bool(strict_local_only),
                "effective_date": effective_date,
                "is_active": True,
            }
            if pool:
                pid = pool.pop(0)
                kept_ids.add(pid)
                reused_updates.append((pid, meta_payload))
            else:
                to_embed.append((idx, c, chash))

        obsolete_ids = [pid for pid in all_existing_ids if pid not in kept_ids]
        staged_ids: List[Any] = []

        try:
            if to_embed:
                batch_sz = 32
                for start in range(0, len(to_embed), batch_sz):
                    batch = to_embed[start : start + batch_sz]
                    b_texts = [item[1]["text"] for item in batch]
                    dense_vecs = await self._embed_dense(cfg, b_texts, is_query=False)
                    sparse_embs = await asyncio.to_thread(lambda t=b_texts: list(self._bm25.embed(t)))
                    points: List[PointStruct] = []
                    for (idx, c, chash), d_vec, s_emb in zip(batch, dense_vecs, sparse_embs):
                        pid = str(uuid.uuid4())
                        staged_ids.append(pid)
                        loc = c.get("source_locator") or c.get("section_path") or c.get("section_title") or "General"
                        points.append(
                            PointStruct(
                                id=pid,
                                vector={
                                    "dense": [float(x) for x in d_vec],
                                    "bm25": SparseVector(
                                        indices=list(s_emb.indices),
                                        values=[float(v) for v in s_emb.values],
                                    ),
                                },
                                payload={
                                    "chunk_id": c.get("chunk_id") or f"{doc_family_id}_v{doc_version}_c{idx}",
                                    "doc_family_id": doc_family_id,
                                    "doc_title": doc_title,
                                    "display_name": disp,
                                    "doc_version": int(doc_version),
                                    "source_locator": loc,
                                    "section_title": c.get("section_path") or c.get("section_title") or "General",
                                    "text": c["text"],
                                    "body": c.get("body", ""),
                                    "chunk_index": int(c.get("chunk_index", idx)),
                                    "chunk_hash": chash,
                                    "is_approved": bool(is_approved),
                                    "visibility": vis_val,
                                    "strict_local_only": bool(strict_local_only),
                                    "effective_date": effective_date,
                                    "is_active": False,
                                },
                            )
                        )
                    await self._call_qdrant("upsert", collection_name=coll_name, points=points)

            # Activate staged points & refresh reused payloads
            if staged_ids:
                await self._call_qdrant(
                    "set_payload",
                    collection_name=coll_name,
                    payload={"is_active": True},
                    points=staged_ids,
                )
            for pid, pl in reused_updates:
                await self._call_qdrant(
                    "set_payload",
                    collection_name=coll_name,
                    payload=pl,
                    points=[pid],
                )
            if obsolete_ids:
                await self._call_qdrant(
                    "set_payload",
                    collection_name=coll_name,
                    payload={"is_active": False},
                    points=obsolete_ids,
                )
                await self._call_qdrant(
                    "delete",
                    collection_name=coll_name,
                    points_selector=obsolete_ids,
                )
        except Exception:
            if staged_ids:
                try:
                    await self._call_qdrant("delete", collection_name=coll_name, points_selector=staged_ids)
                except Exception:
                    pass
            raise

        return {
            "success": True,
            "indexed_chunks": len(reused_updates) + len(staged_ids),
            "reused_chunks": len(reused_updates),
            "embedded_chunks": len(staged_ids),
            "deleted_chunks": len(obsolete_ids),
            "collection": coll_name,
        }

    async def index_document(
        self,
        cfg: OfflineRAGConfig,
        text: str,
        doc_title: str,
        section_title: str = "General",
        visibility: str = "admin_only",
        strict_local_only: bool = False,
        doc_family_id: Optional[str] = None,
        doc_version: int = 1,
    ) -> Dict[str, Any]:
        """
        Chunks text, computes dense embeddings and BM25 sparse vectors with delta-sync cutover,
        and upserts points into offline Qdrant collection via asyncio.to_thread.
        """
        chunks = chunk_with_parent_titles(
            text=text,
            doc_title=doc_title,
            section_title=section_title
        )
        if not chunks:
            return {"success": True, "indexed_chunks": 0, "collection": ""}

        vis_val = visibility if visibility in ("public", "admin_only") else "admin_only"
        fam_id = doc_family_id or str(uuid.uuid5(uuid.NAMESPACE_URL, f"voicerag:offline:{doc_title}"))
        for c in chunks:
            c["section_path"] = c.get("section_title", section_title)
            c["source_locator"] = c.get("section_title", section_title)

        res = await self.sync_chunks_delta(
            cfg,
            chunks=chunks,
            doc_family_id=fam_id,
            doc_title=doc_title,
            display_name=doc_title,
            doc_version=doc_version,
            visibility=vis_val,
            is_approved=True,
            strict_local_only=strict_local_only,
        )
        try:
            from app.core.database import record_document
            await record_document(
                doc_title,
                res.get("indexed_chunks", len(chunks)),
                status="indexed",
                is_approved=1,
                visibility=vis_val,
                doc_family_id=fam_id,
                doc_version=doc_version,
                strict_local_only=1 if strict_local_only else 0,
            )
        except Exception:
            pass
        logger.info(
            f"[OfflineRAG] Delta-synced {res.get('indexed_chunks')} chunks into '{res.get('collection')}' "
            f"for '{doc_title}' (reused={res.get('reused_chunks')}, embedded={res.get('embedded_chunks')}, deleted={res.get('deleted_chunks')})"
        )
        return res

    async def retrieve(
        self,
        cfg: OfflineRAGConfig,
        query: str,
        user_role: str = "user",
        allowed_visibilities: Optional[Tuple[str, ...]] = None,
        is_local_llm: bool = True,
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

        # 3. Hybrid Qdrant search with RRF fusion and pre-retrieval authorization + freshness + privacy filter
        must_not = [FieldCondition(key="is_active", match=MatchValue(value=False))]
        if not is_local_llm:
            must_not.append(FieldCondition(key="strict_local_only", match=MatchValue(value=True)))
        auth_filter = Filter(
            must=[
                FieldCondition(key="is_approved", match=MatchValue(value=True)),
                FieldCondition(key="visibility", match=MatchAny(any=list(eff_visibilities))),
            ],
            must_not=must_not,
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
        lookup_keys = []
        for pt in raw_points:
            pl = pt.payload or {}
            if pl.get("doc_family_id"):
                lookup_keys.append(str(pl["doc_family_id"]).strip())
            dt = str(pl.get("doc_title") or "").strip()
            if dt:
                lookup_keys.append(dt)
        auth_map = await get_documents_auth_map(lookup_keys)
        points = []
        for pt in raw_points:
            pl = pt.payload or {}
            if pl.get("is_active") is False:
                continue
            if pl.get("is_approved") is not True or pl.get("visibility") not in eff_visibilities:
                continue
            if not is_local_llm and pl.get("strict_local_only") is True:
                continue
            fam_id = str(pl.get("doc_family_id") or "").strip()
            dt = str(pl.get("doc_title") or "").strip()
            row = (auth_map.get(fam_id) if fam_id else None) or auth_map.get(dt)
            if row is None or int(row.get("is_approved", 0) or 0) != 1 or row.get("visibility") not in eff_visibilities:
                continue
            if not is_local_llm and bool(int(row.get("strict_local_only", 0) or 0)):
                continue
            points.append((pt, row))
        if not points:
            return []

        # 4. CrossEncoder reranking (if enabled)
        if cfg.rerank_enabled and cfg.rerank_model:
            pairs = [(query, pt.payload.get("text", "")) for pt, _ in points]
            try:
                t_rerank0 = time.perf_counter()
                encoder = self._get_reranker(cfg.rerank_model, cfg.offline_only)
                logits = await asyncio.to_thread(lambda: list(encoder.rerank_pairs(pairs)))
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
                        model_id=getattr(encoder, "model_name", cfg.rerank_model),
                        input_tokens=rerank_tokens,
                        usage_source="estimated_chars",
                        latency_ms=rerank_ms,
                        status="success",
                    )
                except Exception as tel_err:
                    logger.warning(f"[Telemetry] OfflineRAG rerank telemetry failed: {tel_err}")

                scored_candidates: List[Tuple[float, Any, Dict[str, Any]]] = []
                for (pt, row), logit in zip(points, logits):
                    prob = 1.0 / (1.0 + math.exp(-float(logit)))
                    if prob >= cfg.rerank_threshold:
                        scored_candidates.append((prob, pt, row))

                scored_candidates.sort(key=lambda x: x[0], reverse=True)
                top_candidates = scored_candidates[:cfg.final_top_k]

                return [
                    RetrievedChunk(
                        chunk_id=pt.payload.get("chunk_id", str(pt.id)),
                        doc_title=row.get("filename") or pt.payload.get("doc_title", ""),
                        section_title=pt.payload.get("section_title", "General"),
                        text=pt.payload.get("text", ""),
                        score=prob,
                        doc_version=int(row.get("doc_version") or pt.payload.get("doc_version") or 1),
                        source_locator=pt.payload.get("source_locator") or pt.payload.get("section_title", "General"),
                        effective_date=row.get("effective_date") or pt.payload.get("effective_date") or str(row.get("updated_at") or "")[:10],
                        doc_family_id=row.get("doc_family_id") or pt.payload.get("doc_family_id") or "",
                        display_name=row.get("display_name") or pt.payload.get("display_name") or pt.payload.get("doc_title", ""),
                    )
                    for prob, pt, row in top_candidates
                ]
            except Exception as e:
                logger.warning(f"[OfflineRAG] Reranking failed with '{cfg.rerank_model}': {e}. Falling back to RRF rank.")

        # Fallback / reranker disabled: return top RRF results
        top_points = points[:cfg.final_top_k]
        return [
            RetrievedChunk(
                chunk_id=pt.payload.get("chunk_id", str(pt.id)),
                doc_title=row.get("filename") or pt.payload.get("doc_title", ""),
                section_title=pt.payload.get("section_title", "General"),
                text=pt.payload.get("text", ""),
                score=float(getattr(pt, "score", 0.0) or 0.0),
                doc_version=int(row.get("doc_version") or pt.payload.get("doc_version") or 1),
                source_locator=pt.payload.get("source_locator") or pt.payload.get("section_title", "General"),
                effective_date=row.get("effective_date") or pt.payload.get("effective_date") or str(row.get("updated_at") or "")[:10],
                doc_family_id=row.get("doc_family_id") or pt.payload.get("doc_family_id") or "",
                display_name=row.get("display_name") or pt.payload.get("display_name") or pt.payload.get("doc_title", ""),
            )
            for pt, row in top_points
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

        # Context assembly citing freshness & chunk IDs
        context_parts = []
        for c in chunks:
            disp = c.display_name or c.doc_title or "Local Document"
            loc = c.source_locator or c.section_title or "General"
            upd = c.effective_date or "N/A"
            context_parts.append(
                f"[{c.chunk_id}] [Source: {disp} | v{c.doc_version} | {loc} | Updated: {upd}]\n{c.text}"
            )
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

        usage_out: Dict[str, Any] = {}
        collected_tokens: List[str] = []
        t_llm0 = time.perf_counter()
        try:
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
                usage_out=usage_out,
            ):
                collected_tokens.append(token)
                yield token
        finally:
            try:
                from app.core.database import get_telemetry_context, record_usage_background
                ctx = get_telemetry_context()
                in_tok = int(usage_out.get("input_tokens") or 0)
                out_tok = int(usage_out.get("output_tokens") or 0)
                has_exact = bool(usage_out.get("has_usage"))
                if not has_exact:
                    in_tok = max(1, len(user_content) // 4)
                    out_tok = max(0, len("".join(collected_tokens)) // 4)
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    session_id=ctx.get("session_id"),
                    user_id=ctx.get("user_id"),
                    channel=ctx.get("channel") or "text",
                    capability="llm",
                    operation="offline_rag_synthesis",
                    provider="local",
                    model_id=cfg.chat_model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    usage_source="provider_exact" if has_exact else "estimated_chars",
                    latency_ms=(time.perf_counter() - t_llm0) * 1000,
                    status="success",
                )
            except Exception as tel_err:
                logger.warning(f"[Telemetry] OfflineRAG LLM telemetry failed: {tel_err}")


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
                fastembed_cache_dir=str(getattr(settings, "FASTEMBED_CACHE_DIR", "./.fastembed_cache")),
                offline_only=bool(getattr(settings, "OFFLINE_MODELS_ONLY", False)),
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
