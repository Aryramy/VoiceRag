import pytest
from pathlib import Path
from app.config import settings, PROJECT_ROOT
from app.core.qdrant_client import (
    search_qdrant,
    get_reranker,
    init_reranker,
    get_dense_embeddings,
    get_sparse_embeddings,
    check_model_files_exist,
    RERANKER_MODEL_NAME,
)

pytestmark = pytest.mark.anyio


def test_fastembed_cache_dir_configuration():
    """Verify FASTEMBED_CACHE_DIR is set to PROJECT_ROOT / .models_cache / fastembed."""
    expected = PROJECT_ROOT / ".models_cache" / "fastembed"
    assert settings.FASTEMBED_CACHE_DIR == expected
    assert settings.FASTEMBED_CACHE_DIR.exists()
    assert check_model_files_exist(settings.FASTEMBED_CACHE_DIR, RERANKER_MODEL_NAME) is True


def test_reranker_singleton():
    """Verify reranker initializes once as a singleton and does not reload on subsequent calls."""
    r1 = init_reranker()
    r2 = get_reranker()
    assert r1 is not None
    assert r2 is not None
    assert r1 is r2


async def test_calibrated_relevance_gating_sla_vs_offtopic():
    """Verify legitimate SLA queries pass threshold and off-topic phrases return hits=0."""
    # 1. Legitimate SLA query
    sla_query = "What is the SLA response time for critical issues?"
    docs_sla, score_sla = await search_qdrant(sla_query, top_k=3, allow_proxy=False)
    assert len(docs_sla) > 0, f"Expected hits for SLA query, got {len(docs_sla)}"
    assert score_sla >= settings.FALLBACK_SCORE_THRESHOLD, f"Expected score >= {settings.FALLBACK_SCORE_THRESHOLD}, got {score_sla}"
    assert any("sla" in d["text"].lower() or "critical" in d["text"].lower() or "response" in d["text"].lower() for d in docs_sla)

    # 2. Off-topic phrases must return hits=0 and score < FALLBACK_SCORE_THRESHOLD
    off_topic_queries = [
        "You are very nice.",
        "What is your favorite ice cream flavor?",
        "The quick brown fox jumps over the lazy dog.",
        "Tell me a joke about pizza and cats."
    ]

    for off_query in off_topic_queries:
        docs_off, score_off = await search_qdrant(off_query, top_k=3, allow_proxy=False)
        assert len(docs_off) == 0, f"Expected 0 hits for off-topic query '{off_query}', got {len(docs_off)}"
        assert score_off < settings.FALLBACK_SCORE_THRESHOLD, (
            f"Expected score < {settings.FALLBACK_SCORE_THRESHOLD} for '{off_query}', got {score_off}"
        )
