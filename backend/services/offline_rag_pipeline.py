"""
Physical shim module forwarding backend.services.offline_rag_pipeline to app.services.offline_rag_pipeline.
"""
from app.services.offline_rag_pipeline import (
    OfflineRAGConfig,
    RetrievedChunk,
    chunk_with_parent_titles,
    OfflineRAGPipeline,
    init_offline_rag_pipeline,
    get_offline_rag_pipeline,
    close_offline_rag_pipeline,
)

__all__ = [
    "OfflineRAGConfig",
    "RetrievedChunk",
    "chunk_with_parent_titles",
    "OfflineRAGPipeline",
    "init_offline_rag_pipeline",
    "get_offline_rag_pipeline",
    "close_offline_rag_pipeline",
]
