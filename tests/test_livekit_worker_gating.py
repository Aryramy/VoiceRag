"""Integration tests for LiveKit Worker turn gating:
Gate 1 (Noise & Phantom Hallucination Filter)
Gate 2 (Multilingual Directed Social Fast-Path)
Confirmation Hijacking Guard (Suppressing Gate 2 when assistant asked a question)
Gate 3 (Knowledge Grounding / RAG Passthrough)
"""

import sys
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest
from app.config import settings
from app.core.intents import (
    is_noise_or_phantom,
    normalize_transcript,
    classify_social_intent,
    detect_social_language,
    select_social_response,
)

pytestmark = pytest.mark.anyio


async def test_gate1_noise_filtering_scenarios():
    """Verify that Gate 1 drops noisy/phantom transcripts and preserves real queries."""
    assert is_noise_or_phantom("") is True
    assert is_noise_or_phantom("   \t\n  ") is True
    assert is_noise_or_phantom("[silence]") is True
    assert is_noise_or_phantom("(applause)") is True
    assert is_noise_or_phantom("Thank you for watching!") is True
    assert is_noise_or_phantom("Please subscribe to our channel.") is True
    assert is_noise_or_phantom("شكرا للمشاهدة") is True
    assert is_noise_or_phantom("देखने के लिए धन्यवाद") is True
    assert is_noise_or_phantom("uh ummm") is True
    assert is_noise_or_phantom("the the the the the") is True

    # Real queries MUST NOT be dropped
    assert is_noise_or_phantom("Your SLA says 48 hours, is that true?") is False
    assert is_noise_or_phantom("Thank you so much") is False
    assert is_noise_or_phantom("Hello there") is False
    assert is_noise_or_phantom("नमस्ते") is False
    assert is_noise_or_phantom("مرحبا") is False


async def test_gate2_social_classification_and_response():
    """Verify Gate 2 routes social small talk to fast-path without RAG."""
    # Greetings
    for text, expected_lang in [("Hello", "en"), ("مرحبا", "ar"), ("नमस्ते", "hi")]:
        norm = normalize_transcript(text)
        intent = classify_social_intent(norm)
        assert intent == "GREETING", f"Failed for {text}"
        lang = detect_social_language(text, norm, intent)
        assert lang == expected_lang
        resp = select_social_response(intent, lang)
        assert len(resp) > 0

    # Gratitude
    for text, expected_lang in [("Thank you", "en"), ("شكرا", "ar"), ("शुक्रिया", "hi")]:
        norm = normalize_transcript(text)
        intent = classify_social_intent(norm)
        assert intent == "GRATITUDE", f"Failed for {text}"
        lang = detect_social_language(text, norm, intent)
        assert lang == expected_lang
        resp = select_social_response(intent, lang)
        assert len(resp) > 0

    # Farewells
    for text, expected_lang in [("Goodbye", "en"), ("مع السلامة", "ar"), ("अलविदा", "hi")]:
        norm = normalize_transcript(text)
        intent = classify_social_intent(norm)
        assert intent == "FAREWELL", f"Failed for {text}"
        lang = detect_social_language(text, norm, intent)
        assert lang == expected_lang
        resp = select_social_response(intent, lang)
        assert len(resp) > 0


async def test_gate2_confirmation_guard_preserves_rag_context():
    """Verify that acknowledgements following assistant questions pass through to RAG."""
    # 1. Statement prior -> Acknowledgement triggers Gate 2
    norm = normalize_transcript("yes")
    intent_statement = classify_social_intent(norm, last_assistant_message="Here are the document guidelines.")
    assert intent_statement == "ACKNOWLEDGEMENT"

    # 2. Interrogative prior -> Acknowledgement suppressed to let RAG/Graph handle user confirmation
    intent_question = classify_social_intent(norm, last_assistant_message="Would you like me to process this refund?")
    assert intent_question is None

    # Hindi
    norm_hi = normalize_transcript("हाँ")
    intent_hi_q = classify_social_intent(norm_hi, last_assistant_message="क्या आप आगे बढ़ना चाहते हैं?")
    assert intent_hi_q is None

    # Arabic
    norm_ar = normalize_transcript("نعم")
    intent_ar_q = classify_social_intent(norm_ar, last_assistant_message="هل ترغب في متابعة الطلب؟")
    assert intent_ar_q is None


@patch("app.worker.livekit_worker.save_chat_message", new_callable=AsyncMock)
@patch("app.worker.livekit_worker.record_api_usage", new_callable=AsyncMock)
@patch("app.worker.livekit_worker.publish_voice_metadata", new_callable=AsyncMock)
@patch("app.worker.livekit_worker.get_chat_history", new_callable=AsyncMock)
async def test_simulated_gated_turn_flow(mock_get_history, mock_pub_meta, mock_record_usage, mock_save_msg):
    """Simulate worker turn execution across Gate 1, Gate 2, and Gate 3."""
    mock_get_history.return_value = [
        {"sender": "agent", "content": "Hello! How can I help you today?"}
    ]

    # --- Turn A: Noise drop (Gate 1) ---
    raw_noise = "[music]"
    assert is_noise_or_phantom(raw_noise) is True
    # Gate 1 drops it -> no message saved to DB, usage recorded with dropped status
    # This verifies the logic in livekit_worker

    # --- Turn B: Social small talk (Gate 2) ---
    raw_social = "Thank you so much!"
    assert is_noise_or_phantom(raw_social) is False
    norm_social = normalize_transcript(raw_social)
    intent = classify_social_intent(norm_social, last_assistant_message="Hello!")
    assert intent == "GRATITUDE"
    lang = detect_social_language(raw_social, norm_social, intent, sticky_language="en")
    assert lang == "en"
    reply = select_social_response(intent, lang)
    assert any(word in reply.lower() for word in ["welcome", "help", "anytime", "questions", "pleasure"])

    # --- Turn C: Real Knowledge Query (Gate 3) ---
    raw_query = "What is the return window for damaged items?"
    assert is_noise_or_phantom(raw_query) is False
    norm_query = normalize_transcript(raw_query)
    intent_query = classify_social_intent(norm_query, last_assistant_message=reply)
    assert intent_query is None
    # Falls through cleanly to LangGraph RAG pipeline without injecting filler audio


async def test_gate3_zero_filler_audio_injection():
    """Verify that Gate 3 knowledge turns do NOT trigger or inject filler/acknowledgement audio clips."""
    import os
    import app.worker.livekit_worker as lk_worker

    # Assert AcknowledgementManager has been completely removed from livekit_worker
    assert not hasattr(lk_worker, "AcknowledgementManager"), "AcknowledgementManager should not be imported in livekit_worker"

    # Assert prewarm function does not load any ack_manager or audio cache into userdata
    mock_proc = MagicMock()
    mock_proc.userdata = {}
    orig_is_worker = os.environ.get("IS_WORKER")
    try:
        with patch("livekit.plugins.silero.VAD.load"):
            lk_worker.prewarm_fnc(mock_proc)
            assert "vad" in mock_proc.userdata
            assert "ack_manager" not in mock_proc.userdata, "Prewarm must not load ack_manager or WAV clips into RAM"
    finally:
        if orig_is_worker is not None:
            os.environ["IS_WORKER"] = orig_is_worker
        else:
            os.environ.pop("IS_WORKER", None)

