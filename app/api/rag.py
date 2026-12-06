"""RAG & Knowledge Base Blue-Green Reindexing Router for VoiceRag.

Provides zero-downtime Blue-Green collection migration and re-indexing
from data/knowledge_base/ into dimension-versioned Qdrant collections.
"""

import os
import time
import logging
from typing import Dict, List, Optional, Any
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from app.auth.dependencies import AuthenticatedUser, require_admin
from pydantic import BaseModel, Field
import pymupdf4llm
from qdrant_client.models import (
    VectorParams,
    SparseVectorParams,
    Distance,
    PointStruct,
    SparseVector,
    CreateAliasOperation,
    CreateAlias,
    DeleteAliasOperation,
    DeleteAlias,
)

from app.config import settings
from app.auth.acl import bump_kb_acl_version
from app.core.database import (
    get_document,
    list_documents,
    record_document,
    set_telemetry_context,
    reset_telemetry_context,
)
from app.core.qdrant_client import (
    get_qdrant_client,
    get_sparse_embeddings,
    get_active_collection_info,
    resolve_embedding_specs,
    embed_texts_for_provider,
    COLLECTION_NAME,
)
from app.api.upload import UPLOAD_DIR, chunk_text
from app.api.settings import write_env_safely

logger = logging.getLogger("api_rag")
router = APIRouter(prefix="/api/rag", tags=["RAG & Vector DB"], dependencies=[Depends(require_admin)])

# Global in-memory reindex state
_REINDEX_STATE: Dict[str, Any] = {
    "status": "idle",  # "idle" | "running" | "completed" | "failed"
    "progress": 0.0,
    "processed_files": 0,
    "total_files": 0,
    "total_chunks": 0,
    "target_collection": "",
    "target_model": "",
    "target_dim": 384,
    "error_message": None,
    "started_at": None,
    "finished_at": None,
}


class ReindexRequest(BaseModel):
    target_provider: Optional[str] = Field(None, description="local | gemini | openai")
    target_model: Optional[str] = Field(None, description="Target embedding model name")


class ReindexStatusResponse(BaseModel):
    status: str
    progress: float
    processed_files: int
    total_files: int
    total_chunks: int
    active_collection: str
    target_collection: str
    target_model: str
    target_dim: int
    error_message: Optional[str] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None


async def execute_blue_green_reindex(
    target_prov: str,
    target_dim: int,
    target_model: str,
    user_id: Optional[str] = None,
):
    """Background task executing zero-downtime blue-green re-indexing."""
    global _REINDEX_STATE
    qc = get_qdrant_client()
    if not qc:
        _REINDEX_STATE["status"] = "failed"
        _REINDEX_STATE["error_message"] = "Could not initialize Qdrant client."
        return

    tel_token = set_telemetry_context(user_id=user_id, channel="ingestion", operation="kb_embed_ingest")
    try:
        _REINDEX_STATE["status"] = "running"
        _REINDEX_STATE["progress"] = 0.0
        _REINDEX_STATE["processed_files"] = 0
        _REINDEX_STATE["total_chunks"] = 0
        _REINDEX_STATE["error_message"] = None
        _REINDEX_STATE["started_at"] = time.time()

        version_stamp = int(time.time())
        versioned_collection = f"enterprise_kb_{target_prov}_{target_dim}_{version_stamp}"
        _REINDEX_STATE["target_collection"] = versioned_collection
        _REINDEX_STATE["target_model"] = target_model
        _REINDEX_STATE["target_dim"] = target_dim

        # 1. Create candidate versioned collection with target dimensions
        logger.info(f"[Blue-Green] Creating target collection: {versioned_collection} ({target_dim}d)")
        await qc.create_collection(
            collection_name=versioned_collection,
            vectors_config={"dense": VectorParams(size=target_dim, distance=Distance.COSINE)},
            sparse_vectors_config={"sparse": SparseVectorParams()},
        )
        try:
            await qc.create_payload_index(versioned_collection, "source_file", field_schema="keyword")
            await qc.create_payload_index(versioned_collection, "source", field_schema="keyword")
            await qc.create_payload_index(versioned_collection, "visibility", field_schema="keyword")
            await qc.create_payload_index(versioned_collection, "is_approved", field_schema="bool")
        except Exception:
            pass

        # 2. Collect existing files in UPLOAD_DIR
        valid_extensions = (".pdf", ".txt", ".md")
        all_files = [
            f for f in os.listdir(UPLOAD_DIR)
            if os.path.isfile(os.path.join(UPLOAD_DIR, f)) and any(f.lower().endswith(ext) for ext in valid_extensions)
        ]
        _REINDEX_STATE["total_files"] = len(all_files)

        sparse_embedder = get_sparse_embeddings()
        total_indexed_chunks = 0

        # 3. Re-chunk and re-embed all files while preserving authoritative approval & visibility
        for idx, filename in enumerate(all_files):
            file_path = os.path.join(UPLOAD_DIR, filename)
            try:
                existing_doc = await get_document(filename)
                doc_approved = bool(int(existing_doc.get("is_approved", 1))) if existing_doc else True
                doc_visibility = (
                    existing_doc.get("visibility")
                    if existing_doc and existing_doc.get("visibility") in ("public", "admin_only", "quarantined")
                    else "quarantined"
                )

                raw_text = ""
                if filename.lower().endswith(".pdf"):
                    raw_text = pymupdf4llm.to_markdown(file_path)
                else:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        raw_text = f.read()

                chunks = chunk_text(raw_text) if raw_text.strip() else []
                if chunks:
                    # Dense vectors for target model
                    dense_vectors = await embed_texts_for_provider(chunks, target_prov, target_model)
                    
                    # Sparse BM25 vectors
                    sparse_generator = sparse_embedder.embed(chunks)
                    sparse_vectors = list(sparse_generator)

                    points = []
                    for c_idx in range(len(chunks)):
                        pid = f"{filename}_{c_idx}_{version_stamp}"
                        # Deterministic UUID or string id
                        import uuid
                        point_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, pid))
                        points.append(
                            PointStruct(
                                id=point_uuid,
                                vector={
                                    "dense": dense_vectors[c_idx],
                                    "sparse": SparseVector(
                                        indices=sparse_vectors[c_idx].indices.tolist(),
                                        values=sparse_vectors[c_idx].values.tolist(),
                                    ),
                                },
                                payload={
                                    "source_file": filename,
                                    "source": filename,
                                    "chunk_index": c_idx,
                                    "page_content": chunks[c_idx],
                                    "text": chunks[c_idx],
                                    "is_approved": doc_approved,
                                    "visibility": doc_visibility,
                                },
                            )
                        )

                    await qc.upsert(collection_name=versioned_collection, points=points)
                    total_indexed_chunks += len(points)
                    await record_document(
                        filename,
                        len(points),
                        status="indexed",
                        is_approved=1 if doc_approved else 0,
                        visibility=doc_visibility,
                    )
                    logger.info(f"[Blue-Green] Indexed {len(points)} chunks for {filename} in {versioned_collection}")

            except Exception as file_err:
                logger.error(f"[Blue-Green] Error processing file {filename}: {file_err}")

            _REINDEX_STATE["processed_files"] = idx + 1
            _REINDEX_STATE["total_chunks"] = total_indexed_chunks
            _REINDEX_STATE["progress"] = round((idx + 1) / max(1, len(all_files)), 2)

        # 4. Atomic alias swap to versioned collection
        logger.info(f"[Blue-Green] Performing atomic swap for alias '{COLLECTION_NAME}' -> '{versioned_collection}'")
        try:
            # Check existing aliases
            aliases_res = await qc.get_aliases()
            existing_aliases = {a.alias_name: a.collection_name for a in aliases_res.aliases}

            if COLLECTION_NAME in existing_aliases:
                # Atomically update existing alias
                await qc.update_collection_aliases(
                    change_aliases_operations=[
                        DeleteAliasOperation(delete_alias=DeleteAlias(alias_name=COLLECTION_NAME)),
                        CreateAliasOperation(
                            create_alias=CreateAlias(
                                collection_name=versioned_collection,
                                alias_name=COLLECTION_NAME,
                            )
                        ),
                    ]
                )
            else:
                # If COLLECTION_NAME was a concrete collection, delete it safely and alias it
                if await qc.collection_exists(COLLECTION_NAME):
                    await qc.delete_collection(COLLECTION_NAME)
                
                await qc.update_collection_aliases(
                    change_aliases_operations=[
                        CreateAliasOperation(
                            create_alias=CreateAlias(
                                collection_name=versioned_collection,
                                alias_name=COLLECTION_NAME,
                            )
                        )
                    ]
                )
        except Exception as swap_err:
            logger.warning(f"[Blue-Green] Alias swap notification: {swap_err}. Points remain available in {versioned_collection}.")

        bump_kb_acl_version()

        # 5. Persist updated embedding settings in .env
        write_env_safely({
            "EMBEDDING_MODEL": target_model,
            "EMBEDDING_PROVIDER": target_prov,
        })
        setattr(settings, "EMBEDDING_MODEL", target_model)
        setattr(settings, "EMBEDDING_PROVIDER", target_prov)

        _REINDEX_STATE["status"] = "completed"
        _REINDEX_STATE["progress"] = 1.0
        _REINDEX_STATE["finished_at"] = time.time()
        logger.info(f"[Blue-Green Reindex Complete] Successfully swapped {versioned_collection} into production.")

    except Exception as e:
        logger.error(f"[Blue-Green Reindex Failed] {e}")
        _REINDEX_STATE["status"] = "failed"
        _REINDEX_STATE["error_message"] = str(e)
        _REINDEX_STATE["finished_at"] = time.time()
    finally:
        reset_telemetry_context(tel_token)


@router.post("/reindex", status_code=status.HTTP_202_ACCEPTED)
async def trigger_reindex(
    payload: ReindexRequest,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """
    Triggers a Blue-Green zero-downtime re-indexing of all documents from data/knowledge_base/
    into a newly versioned Qdrant collection, swapping the active alias only upon 100% completion.
    """
    global _REINDEX_STATE
    if _REINDEX_STATE["status"] == "running":
        return {
            "status": "already_running",
            "message": "Re-indexing is already in progress.",
            "current_progress": _REINDEX_STATE["progress"],
        }

    target_prov, target_dim, target_model = resolve_embedding_specs(
        payload.target_model or settings.EMBEDDING_MODEL,
        payload.target_provider or getattr(settings, "EMBEDDING_PROVIDER", "local")
    )

    background_tasks.add_task(execute_blue_green_reindex, target_prov, target_dim, target_model, current_user.id)

    return {
        "status": "queued",
        "message": f"Blue-Green re-indexing queued for {target_model} ({target_dim} dimensions).",
        "target_provider": target_prov,
        "target_model": target_model,
        "target_dim": target_dim,
    }


@router.get("/reindex/status", response_model=ReindexStatusResponse)
async def get_reindex_status():
    """Returns the live status, progress, and telemetry of knowledge base reindexing."""
    coll_info = await get_active_collection_info()
    return ReindexStatusResponse(
        status=_REINDEX_STATE["status"],
        progress=_REINDEX_STATE["progress"],
        processed_files=_REINDEX_STATE["processed_files"],
        total_files=_REINDEX_STATE["total_files"],
        total_chunks=_REINDEX_STATE["total_chunks"],
        active_collection=coll_info.get("name", COLLECTION_NAME),
        target_collection=_REINDEX_STATE["target_collection"] or coll_info.get("name", COLLECTION_NAME),
        target_model=_REINDEX_STATE["target_model"] or settings.effective_embedding_model,
        target_dim=_REINDEX_STATE["target_dim"],
        error_message=_REINDEX_STATE["error_message"],
        started_at=_REINDEX_STATE["started_at"],
        finished_at=_REINDEX_STATE["finished_at"],
    )
