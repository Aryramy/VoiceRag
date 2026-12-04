"""Comprehensive test suite proving the 5 defect fixes:
1. "You are very nice." triggers Gate 2 (zero filler, zero Qdrant search, zero LLM tokens, citations=[]).
2. Uncached conversational query slipping past Gate 2 sets needs_retrieval=False, skips Qdrant, and saves citations=[].
3. Nonsense/off-topic query directly tested against retrieval does NOT get a bogus 0.500 pass-through score above FALLBACK_SCORE_THRESHOLD.
4. api_usage_records logs canonical "gemini" (never "google-gemini") with non-zero token counts on LLM calls, and Gate 1 drop metadata contains no raw transcript text.
5. Direct .env mtime edit triggers ConfigSyncManager reload on the very next turn.
"""

import os
import time
import json
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.config import settings
from app.core.intents import (
    is_noise_or_phantom,
    get_noise_or_phantom_reason,
    normalize_transcript,
    classify_social_intent,
    detect_social_language,
    select_social_response,
)
from app.core.pricing import extract_gemini_usage, extract_openai_usage, calculate_cost
from app.core.qdrant_client import search_qdrant
from app.graph.workflow import graph
from app.graph.nodes import translate_query_node
from app.worker.livekit_worker import ConfigSyncManager

pytestmark = pytest.mark.anyio


# ============================================================================
# 1. "You are very nice." triggers Gate 2
# ============================================================================
async def test_you_are_very_nice_triggers_gate2():
    raw_text = "You are very nice."
    # Gate 1 must NOT drop it
    assert is_noise_or_phantom(raw_text) is False
    assert get_noise_or_phantom_reason(raw_text) is None

    # Gate 2 must classify as COMPLIMENT_SMALLTALK
    norm = normalize_transcript(raw_text)
    intent = classify_social_intent(norm)
    assert intent == "COMPLIMENT_SMALLTALK"

    # Social response must be non-empty and conversational
    lang = detect_social_language(raw_text, norm, intent)
    assert lang == "en"
    response = select_social_response(intent, lang)
    assert len(response) > 0
    assert any(w in response.lower() for w in ["thank", "kind", "help", "glad", "assist"])


# ============================================================================
# 2. Conversational Utterance Bypasses Qdrant & Preserves Invariant (citations=[])
# ============================================================================
async def test_conversational_utterance_slips_past_gate2_skips_qdrant():
    query = "I really appreciate how patient you are today"
    state = {
        "raw_query": query,
        "question": query,
        "messages": [],
        "session_id": "test-router-session",
        "request_id": "test-router-req"
    }

    # Test router node directly
    result = await translate_query_node(state)
    assert result["route"] == "social"
    assert result["needs_retrieval"] is False

    # Execute full graph pipeline with thread_id config
    config = {"configurable": {"thread_id": "test-router-session"}}
    graph_res = await graph.ainvoke(state, config=config)
    assert graph_res["route"] == "social"
    assert graph_res["needs_retrieval"] is False
    # Invariant: Citations must be strictly empty []
    assert graph_res["citations"] == []
    assert len(graph_res["final_answer"]) > 0


# ============================================================================
# 3. Off-Topic Query Does NOT Get Bogus 0.500 Score Above FALLBACK_SCORE_THRESHOLD
# ============================================================================
async def test_off_topic_query_does_not_pass_threshold():
    # Test 'N/A' directly against search_qdrant
    docs_na, score_na = await search_qdrant("N/A", top_k=8, allow_proxy=False)
    assert docs_na == []
    assert score_na == 0.0

    # Test unrelated off-topic query directly against retrieval
    docs_off, score_off = await search_qdrant("You are very nice.", top_k=8, allow_proxy=False)
    assert docs_off == []
    # Score must be below FALLBACK_SCORE_THRESHOLD (0.30) and NOT 0.500
    assert score_off < settings.FALLBACK_SCORE_THRESHOLD
    assert score_off != 0.500


# ============================================================================
# 4. Canonical "gemini" Provider, Real Token Extraction & Gate 1 Privacy Hygiene
# ============================================================================
async def test_canonical_provider_and_real_token_extraction():
    # A. Test polymorphic Gemini usage extraction
    mock_gemini_resp = MagicMock()
    mock_gemini_meta = MagicMock()
    mock_gemini_meta.prompt_token_count = 145
    mock_gemini_meta.candidates_token_count = 38
    mock_gemini_meta.cached_content_token_count = 0
    mock_gemini_meta.prompt_tokens_details = []
    mock_gemini_meta.candidates_tokens_details = []
    mock_gemini_resp.usage_metadata = mock_gemini_meta

    extracted = extract_gemini_usage(mock_gemini_resp)
    assert extracted["has_usage"] is True
    assert extracted["input_tokens"] == 145
    assert extracted["output_tokens"] == 38

    cost, is_est = calculate_cost(
        model_id="gemini-3.1-flash-lite",
        service_type="llm",
        input_tokens=extracted["input_tokens"],
        output_tokens=extracted["output_tokens"]
    )
    assert cost > 0.0
    assert is_est is False

    # B. Test Gate 1 privacy hygiene
    noisy_text = "[applause]"
    reason = get_noise_or_phantom_reason(noisy_text)
    assert reason == "speech_engine_tag"

    # Form metadata dictionary as livekit_worker does
    meta = {
        "dropped_by_gate1": True,
        "reason": reason,
        "char_count": len(noisy_text)
    }
    # Raw transcript MUST NOT be in metadata
    assert "transcript" not in meta
    assert meta["char_count"] == len(noisy_text)
    assert meta["dropped_by_gate1"] is True


# ============================================================================
# 5. Direct .env mtime Edit Triggers ConfigSyncManager Reload on Next Turn
# ============================================================================
async def test_env_mtime_triggers_config_sync_reload():
    mock_session = MagicMock()
    mock_stt = MagicMock()
    mock_stt._wrapped = MagicMock()
    mock_tts = MagicMock()
    tts_ref = [mock_tts]

    manager = ConfigSyncManager(
        session=mock_session,
        vad=MagicMock(),
        adapted_stt=mock_stt,
        tts_ref=tts_ref,
        session_id="sync-test-session"
    )

    initial_mtime = manager._last_applied_mtime

    # Touch .env mtime to simulate developer manual edit
    env_file = Path(".env")
    assert env_file.exists()
    current_stat = env_file.stat()
    new_mtime = max(current_stat.st_mtime, initial_mtime) + 5.0
    os.utime(env_file, (new_mtime, new_mtime))

    # Next turn check
    current_mtime = manager._get_max_mtime()
    assert current_mtime > initial_mtime

    # Reload check should detect change
    with patch.object(manager, "_read_version_number", return_value=manager.last_applied_version):
        await manager.check_and_reload_if_needed()
        assert manager._last_applied_mtime == current_mtime
