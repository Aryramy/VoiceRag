"""tests/test_retrieval_recall_and_gating.py

Comprehensive regression test suite for Step 2 (Decouple Hallucination Gate from Context Inclusion)
and Step 3 (Verification & Regression Tests):

1. Positive SLA queries (all 4 domain scenarios):
   - Multi-chunk recall (hits >= 2, top chunks relevant to target sections).
   - High relevance scores passing RERANKER_GATE_THRESHOLD (0.28).
   - is_context_relevant == True.
2. Negative out-of-domain queries (all 3 negative scenarios):
   - Strict fail-closed behavior (hits == 0).
   - Scores below RERANKER_GATE_THRESHOLD (0.28).
   - is_context_relevant == False and citations == [].
3. Decoupled Gating invariant:
   - Once chunk #1 passes RERANKER_GATE_THRESHOLD, supporting chunks above RERANKER_CHUNK_FLOOR are retained.
   - If chunk #1 fails RERANKER_GATE_THRESHOLD, strictly 0 chunks are returned (fail-closed).
4. Threshold hot-reloading & configuration:
   - RERANKER_GATE_THRESHOLD, RERANKER_CHUNK_FLOOR, and FALLBACK_SCORE_THRESHOLD are properly defined in settings.
"""

import os
import sys
from pathlib import Path
import pytest
from unittest.mock import patch, MagicMock

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings
from app.core.qdrant_client import search_qdrant, get_reranker, init_reranker
from app.graph.nodes import retrieve_node
from app.graph.workflow import graph

pytestmark = pytest.mark.anyio


# ============================================================================
# 1. Configuration & Threshold Invariants
# ============================================================================

def test_retrieval_thresholds_configured():
    """Verify calibrated thresholds exist in settings with expected defaults."""
    assert hasattr(settings, "RERANKER_GATE_THRESHOLD")
    assert hasattr(settings, "RERANKER_CHUNK_FLOOR")
    assert hasattr(settings, "FALLBACK_SCORE_THRESHOLD")

    assert settings.RERANKER_GATE_THRESHOLD == 0.28
    assert settings.RERANKER_CHUNK_FLOOR == 0.15
    assert settings.FALLBACK_SCORE_THRESHOLD == 0.30


# ============================================================================
# 2. Positive SLA Queries -> Multi-Chunk Recall & Relevant Section Extraction
# ============================================================================

@pytest.mark.parametrize("query,expected_section_substrings", [
    (
        "What if I could not complete the request on time, what will happen?",
        ["4.6", "Request Status", "Decline", "Expiration", "Level 2"],
    ),
    (
        "What if there is a major event and someone is requesting me for urgent task, what should I do?",
        ["2.4", "2.5", "Timeline", "Decline", "Event", "Reporting"],
    ),
    (
        "Urgent task rejection policy",
        ["4.5", "Declined", "Status", "4.4", "Expiration"],
    ),
    (
        "Section 2.3 compressed delivery",
        ["2.3", "Compressed", "Delivery", "Declined"],
    ),
])
async def test_positive_sla_queries_multi_chunk_recall(query, expected_section_substrings):
    """Positive SLA queries must retrieve at least 2 relevant chunks above gate threshold."""
    state = {
        "question": query,
        "raw_query": query,
        "needs_retrieval": True,
        "route": "rag",
    }

    result = await retrieve_node(state)
    assert result.get("is_context_relevant") is True, f"Query '{query}' expected is_context_relevant=True"
    
    retrieved = result.get("retrieved_context", [])
    assert len(retrieved) >= 2, f"Query '{query}' expected multi-chunk recall (>=2), got {len(retrieved)}"

    # Top chunk must pass gate threshold
    top_score = retrieved[0].get("score", 0.0)
    assert top_score >= settings.RERANKER_GATE_THRESHOLD, (
        f"Query '{query}' top score {top_score} < gate threshold {settings.RERANKER_GATE_THRESHOLD}"
    )

    # Supporting chunks must satisfy chunk floor
    for chunk in retrieved[1:]:
        assert chunk.get("score", 0.0) >= settings.RERANKER_CHUNK_FLOOR, (
            f"Supporting chunk score {chunk.get('score')} < floor {settings.RERANKER_CHUNK_FLOOR}"
        )

    # Content verification: at least one chunk header / text mentions target section concepts
    all_text = " ".join([c.get("text", "") for c in retrieved])
    assert any(sub.lower() in all_text.lower() for sub in expected_section_substrings), (
        f"Expected at least one of {expected_section_substrings} in retrieved chunks for '{query}'"
    )


# ============================================================================
# 3. Negative Out-of-Domain Queries -> Strict Fail-Closed (Zero Hits & Empty Citations)
# ============================================================================

@pytest.mark.parametrize("neg_query", [
    "What is the weather in Doha today?",
    "Who won the football match last night?",
    "How do I bake a chocolate cake?",
])
async def test_negative_queries_fail_closed_in_retrieve_node(neg_query):
    """Negative queries must fail-closed at retrieve_node with zero hits and is_context_relevant=False."""
    state = {
        "question": neg_query,
        "raw_query": neg_query,
        "needs_retrieval": True,
        "route": "rag",
    }

    result = await retrieve_node(state)
    assert result.get("is_context_relevant") is False
    assert result.get("retrieved_context") == []


@pytest.mark.parametrize("neg_query", [
    "What is the weather in Doha today?",
    "Who won the football match last night?",
    "How do I bake a chocolate cake?",
])
async def test_negative_queries_strict_fallback_and_zero_citations_end_to_end(neg_query):
    """Negative queries must execute end-to-end through LangGraph with strictly empty citations."""
    session_id = f"neg-test-{abs(hash(neg_query)) % 10000}"
    inputs = {
        "question": neg_query,
        "raw_query": neg_query,
        "messages": [],
        "session_id": session_id,
    }

    graph_res = await graph.ainvoke(
        inputs,
        config={"configurable": {"thread_id": session_id}}
    )
    assert graph_res.get("is_context_relevant") is False
    assert graph_res.get("citations") == []
    answer = graph_res.get("final_answer", "")
    assert len(answer) > 0
    # Must contain standard fallback wording
    assert any(phrase in answer.lower() for phrase in ["couldn't find", "could not find", "knowledge base", "not found", "sorry"])


# ============================================================================
# 4. Decoupled Gating Invariant: Chunk #1 Pass vs Fail
# ============================================================================

async def test_decoupled_gating_chunk1_pass_retains_supporting_chunks():
    """When chunk #1 passes RERANKER_GATE_THRESHOLD, supporting chunks above RERANKER_CHUNK_FLOOR are retained."""
    docs, max_score = await search_qdrant(
        "Section 2.3 compressed delivery",
        top_k=4,
        min_score_threshold=settings.RERANKER_GATE_THRESHOLD,
        chunk_floor=settings.RERANKER_CHUNK_FLOOR,
        allow_proxy=False,
    )
    assert max_score >= settings.RERANKER_GATE_THRESHOLD
    assert len(docs) >= 2
    for d in docs:
        assert d["score"] >= settings.RERANKER_CHUNK_FLOOR


async def test_decoupled_gating_chunk1_fail_returns_zero_chunks():
    """When chunk #1 fails RERANKER_GATE_THRESHOLD, strictly 0 chunks are returned."""
    # Even if an off-topic query has a candidate at score 0.05, since 0.05 < 0.28, exactly 0 hits returned
    docs, max_score = await search_qdrant(
        "What is the weather in Doha today?",
        top_k=4,
        min_score_threshold=settings.RERANKER_GATE_THRESHOLD,
        chunk_floor=settings.RERANKER_CHUNK_FLOOR,
        allow_proxy=False,
    )
    assert max_score < settings.RERANKER_GATE_THRESHOLD
    assert docs == []


async def test_decoupled_gating_custom_threshold_override():
    """search_qdrant honors caller-supplied min_score_threshold and chunk_floor."""
    # With strict gate 0.99999, positive query with score ~0.9998 fails gate and returns 0 hits
    docs_strict, score = await search_qdrant(
        "Section 2.3 compressed delivery",
        top_k=4,
        min_score_threshold=0.99999,  # Impossibly high threshold
        chunk_floor=0.15,
        allow_proxy=False,
    )
    assert docs_strict == []
