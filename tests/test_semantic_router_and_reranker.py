"""tests/test_semantic_router_and_reranker.py

Consolidated automated tests covering:
1. Social small talk / conversational utterances:
   ("Hi, how are you doing?", "Very nice.", "This is amazing.", "Sure, I will let you know.")
   -> routed to social (needs_retrieval=False, zero filler, zero Qdrant search, citations=[]).
2. Factual / elliptical / adversarial queries:
   ("In condition mein request ko reject kiya ja sakta hai?", "What about compressed delivery?",
    "Your SLA is amazing, how many days for annual reports?", "Okay" after an assistant question)
   -> 0% leak to social, 100% routed to RAG.
3. Semantic router timeout / HTTP error:
   -> fails closed to RAG (Gate 3).
4. Reranker active check:
   -> legitimate SLA query scores above threshold; off-topic query fails below threshold.
"""

import os
import sys
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings
from app.core.semantic_router import (
    SemanticRouter,
    get_semantic_router,
    SemanticRouteResult,
)
from app.graph.nodes import translate_query_node
from app.core.qdrant_client import (
    search_qdrant,
    get_reranker,
    init_reranker,
    check_model_files_exist,
    RERANKER_MODEL_NAME,
)

pytestmark = pytest.mark.anyio


# ============================================================================
# 1. Social Small Talk / Conversational Utterances -> Social (Zero Retrieval)
# ============================================================================

@pytest.mark.parametrize("social_utterance", [
    "Hi, how are you doing?",
    "Very nice.",
    "This is amazing.",
    "Sure, I will let you know.",
])
async def test_conversational_utterances_routed_to_social(social_utterance):
    """Conversational small talk must route to social with needs_retrieval=False,

    zero Qdrant search, and empty citations.
    """
    sr = get_semantic_router()
    sr.initialize()

    # Verify at semantic router layer
    route_res = sr.route(social_utterance)
    assert route_res.matched is True, f"Expected matched=True for '{social_utterance}'"
    assert route_res.route == "social", f"Expected route='social' for '{social_utterance}'"
    assert route_res.needs_retrieval is False

    # Verify at LangGraph translate_query_node layer
    initial_state = {
        "question": social_utterance,
        "raw_query": social_utterance,
        "language": "en",
        "messages": [],
    }

    with patch("app.graph.nodes.search_qdrant") as mock_search:
        result_state = await translate_query_node(initial_state)

        # Qdrant must NEVER be called
        mock_search.assert_not_called()

        assert result_state.get("route") == "social"
        assert result_state.get("needs_retrieval") is False
        assert result_state.get("citations") == []


# ============================================================================
# 2. Factual / Elliptical / Adversarial Queries -> 0% Social Leak (100% RAG)
# ============================================================================

@pytest.mark.parametrize("query,last_assistant_msg", [
    ("In condition mein request ko reject kiya ja sakta hai?", None),
    ("What about compressed delivery?", None),
    ("Your SLA is amazing, how many days for annual reports?", None),
    ("Okay", "Would you like me to look up the SLA for annual reports?"),
    ("Section 2.3 compressed delivery", None),
])
def test_factual_adversarial_queries_never_leak_to_social(query, last_assistant_msg):
    """Factual, elliptical, or confirmation-following queries must NEVER leak to social.

    Must fail closed 100% to RAG.
    """
    sr = get_semantic_router()
    sr.initialize()

    res = sr.route(query, last_assistant_message=last_assistant_msg)
    assert res.matched is False, (
        f"Query '{query}' leaked to social! Matched category: {res.category}, "
        f"score: {res.score}, reason: {res.reason}"
    )
    assert res.route == "rag", f"Query '{query}' expected route='rag', got '{res.route}'"
    assert res.needs_retrieval is True


# ============================================================================
# 3. Semantic Router Timeout / HTTP Error -> Fails Closed to RAG
# ============================================================================

async def test_semantic_router_timeout_or_error_fails_closed():
    """If the /api/internal-route call times out (> 50ms) or encounters an HTTP error,
    the system must fail closed (return None) directly to RAG.
    """
    orig_worker = os.environ.get("IS_WORKER")
    try:
        from app.worker.livekit_worker import check_semantic_route

        # Mock in-memory router as uninitialized to force HTTP proxy path
        with patch("app.core.semantic_router.get_semantic_router") as mock_get_sr:
            mock_sr = MagicMock()
            mock_sr.is_initialized = False
            mock_get_sr.return_value = mock_sr

            # 1. Simulate HTTP timeout (e.g., TimeoutException)
            with patch("app.core.qdrant_client.get_http_client") as mock_get_client:
                mock_client = AsyncMock()
                mock_client.post = AsyncMock(side_effect=Exception("Request timed out after 50ms"))
                mock_get_client.return_value = mock_client

                res = await check_semantic_route(
                    "This is amazing.",
                    last_assistant_message=None,
                )
                # Must return None (fail closed to Gate 3 / RAG)
                assert res is None

            # 2. Simulate HTTP 500 internal error response
            with patch("app.core.qdrant_client.get_http_client") as mock_get_client:
                mock_resp = MagicMock()
                mock_resp.status_code = 500
                mock_client = AsyncMock()
                mock_client.post = AsyncMock(return_value=mock_resp)
                mock_get_client.return_value = mock_client

                res = await check_semantic_route(
                    "Very nice.",
                    last_assistant_message=None,
                )
                # Must return None (fail closed to Gate 3 / RAG)
                assert res is None
    finally:
        if orig_worker is not None:
            os.environ["IS_WORKER"] = orig_worker
        else:
            os.environ.pop("IS_WORKER", None)


# ============================================================================
# 4. Reranker Active Check -> Legitimate SLA vs Off-Topic Relevance Gating
# ============================================================================

async def test_reranker_active_and_calibrated_scoring():
    """Verify BAAI/bge-reranker-base is active from .models_cache/fastembed and

    correctly separates legitimate SLA queries from off-topic chit-chat.
    """
    # Verify cache and model files
    assert settings.FASTEMBED_CACHE_DIR.exists()
    assert check_model_files_exist(settings.FASTEMBED_CACHE_DIR, RERANKER_MODEL_NAME) is True

    reranker = get_reranker()
    if reranker is None:
        reranker = init_reranker()
    assert reranker is not None, "Reranker singleton failed to initialize"

    # 1. Legitimate SLA query (including short keyword lookup)
    sla_query = "Section 2.3 compressed delivery"
    docs_sla, score_sla = await search_qdrant(sla_query, top_k=3, allow_proxy=False)
    assert len(docs_sla) > 0, f"Expected SLA query '{sla_query}' to return hits"
    assert score_sla >= settings.FALLBACK_SCORE_THRESHOLD, (
        f"Expected SLA score >= {settings.FALLBACK_SCORE_THRESHOLD}, got {score_sla}"
    )

    # 2. Off-topic phrases must return hits=0 and score strictly below threshold
    off_topic_utterances = [
        "Very nice.",
        "Sure, I will let you know.",
        "That is great weather today.",
    ]
    for off_utt in off_topic_utterances:
        docs_off, score_off = await search_qdrant(off_utt, top_k=3, allow_proxy=False)
        assert len(docs_off) == 0, (
            f"Expected hits=0 for off-topic utterance '{off_utt}', got {len(docs_off)}"
        )
        assert score_off < settings.FALLBACK_SCORE_THRESHOLD, (
            f"Expected score < {settings.FALLBACK_SCORE_THRESHOLD} for '{off_utt}', got {score_off}"
        )
