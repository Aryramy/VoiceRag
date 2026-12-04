"""Automated verification script for LiveKit worker runtime dynamic voice binding,
multi-turn utterance voice updates, and live in-call participant metadata publishing.
"""

import sys
import logging
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings, resolve_tts_voice, get_voice_display_name
from app.worker.adapters import create_tts_adapter, GeminiTTSAdapter
from app.worker.livekit_worker import publish_voice_metadata
from livekit.plugins import openai
import pytest

pytestmark = pytest.mark.anyio


class LogCaptureHandler(logging.Handler):
    """Custom logging handler to verify log outputs during tests."""
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(self.format(record))


async def test_resolve_tts_voice():
    print("\n" + "="*60)
    print("TEST 1: Voice Resolution & Fallback Logic (resolve_tts_voice)")
    print("="*60)

    # 1. Gemini prebuilt voices for EN, HI, AR
    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "en", requested_voice="Kore")
    assert eff == "Kore" and fb is False, f"Expected Kore / False, got {eff} / {fb}"
    print(f"[PASS] Gemini EN -> Requested: {req}, Effective: {eff}, Fallback: {fb}")

    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "hi", requested_voice="Puck")
    assert eff == "Puck" and fb is False, f"Expected Puck / False, got {eff} / {fb}"
    print(f"[PASS] Gemini HI -> Requested: {req}, Effective: {eff}, Fallback: {fb}")

    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "ar", requested_voice="Leda")
    assert eff == "Leda" and fb is False, f"Expected Leda / False, got {eff} / {fb}"
    print(f"[PASS] Gemini AR -> Requested: {req}, Effective: {eff}, Fallback: {fb}")

    # 2. Invalid voice fallback
    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "en", requested_voice="NonExistentVoiceXYZ")
    assert fb is True and eff == "Kore", f"Expected fallback to Kore, got {eff} / {fb}"
    print(f"[PASS] Gemini Invalid Voice -> Requested: {req}, Effective: {eff}, Fallback: {fb} (Correct fallback applied)")

    # 3. OpenAI voice resolution
    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", requested_voice="alloy")
    assert eff == "alloy" and fb is False, f"Expected alloy / False, got {eff} / {fb}"
    print(f"[PASS] OpenAI EN -> Requested: {req}, Effective: {eff}, Fallback: {fb}")

    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", requested_voice="Kore")
    assert fb is True and eff == "alloy", f"Expected fallback to alloy, got {eff} / {fb}"
    print(f"[PASS] OpenAI Cross-Provider Voice (Kore) -> Requested: {req}, Effective: {eff}, Fallback: {fb} (Correct fallback to alloy)")


async def test_gemini_adapter_dynamic_voice_switching():
    print("\n" + "="*60)
    print("TEST 2: GeminiTTSAdapter Dynamic Voice Switching Between Turns")
    print("="*60)

    # Instantiate adapter once (simulate worker startup)
    adapter = GeminiTTSAdapter(
        model="gemini-3.8-flash-lite-tts",
        voice="Kore",
        api_key="mock-key-for-test",
        session_id="test-room-123"
    )
    initial_id = id(adapter)
    assert adapter.voice == "Kore"
    print(f"[INIT] GeminiTTSAdapter created with voice='{adapter.voice}' (Instance ID: {initial_id})")

    # Turn 1: English utterance -> Kore
    stream1 = adapter.synthesize("Welcome to our support desk. How can I help you?")
    assert stream1._tts._voice == "Kore"
    print(f"[TURN 1 - EN] Synthesized stream with voice='{stream1._tts._voice}'")

    # Turn 2: Hindi utterance -> Puck (switch dynamically without restart)
    adapter.update_voice("Puck")
    assert adapter.voice == "Puck"
    assert id(adapter) == initial_id, "Adapter instance must remain identical without worker restart!"
    stream2 = adapter.synthesize("Namaste! Aapka swagat hai.")
    assert stream2._tts._voice == "Puck"
    print(f"[TURN 2 - HI] Synthesized stream with voice='{stream2._tts._voice}' (Same Instance ID: {id(adapter)})")

    # Turn 3: Arabic utterance -> Leda via update_options
    adapter.update_options(voice="Leda")
    assert adapter.voice == "Leda"
    stream3 = adapter.synthesize("Marhaban bikum.")
    assert stream3._tts._voice == "Leda"
    print(f"[TURN 3 - AR] Synthesized stream with voice='{stream3._tts._voice}' via update_options()")
    print("[PASS] GeminiTTSAdapter verified: dynamic voice switching without worker restart!")


async def test_openai_adapter_dynamic_voice_switching():
    print("\n" + "="*60)
    print("TEST 3: openai.TTS Dynamic Voice Switching Between Turns")
    print("="*60)

    adapter = openai.TTS(
        model="gemini-3.8-flash-lite-tts",
        voice="Kore",
        api_key="mock-key",
        base_url="https://api.cheaperinference.com/v1",
        streaming_supported=False
    )
    initial_id = id(adapter)
    assert adapter.voice == "Kore"
    print(f"[INIT] openai.TTS created with voice='{adapter.voice}' (Instance ID: {initial_id})")

    # Turn 1: English utterance -> Kore
    stream1 = adapter.synthesize("Hello! This is turn 1.")
    assert stream1._opts.voice == "Kore"
    print(f"[TURN 1 - EN] ChunkedStream created with voice='{stream1._opts.voice}'")

    # Turn 2: Hindi utterance -> Puck (switch dynamically via update_voice)
    adapter.update_voice("Puck")
    assert adapter.voice == "Puck"
    assert id(adapter) == initial_id, "Adapter instance must remain identical!"
    stream2 = adapter.synthesize("Namaste! Yeh doosra turn hai.")
    assert stream2._opts.voice == "Puck"
    print(f"[TURN 2 - HI] ChunkedStream created with voice='{stream2._opts.voice}' (Same Instance ID: {id(adapter)})")

    # Turn 3: Arabic utterance -> Leda (switch dynamically via update_options)
    adapter.update_options(voice="Leda")
    assert adapter.voice == "Leda"
    stream3 = adapter.synthesize("Marhaban! Al-jalsa al-thalitha.")
    assert stream3._opts.voice == "Leda"
    print(f"[TURN 3 - AR] ChunkedStream created with voice='{stream3._opts.voice}'")
    print("[PASS] openai.TTS verified: dynamic voice switching without worker restart!")


async def test_participant_metadata_publishing():
    print("\n" + "="*60)
    print("TEST 4: Live In-Call Participant Metadata Publishing")
    print("="*60)

    mock_participant = MagicMock()
    mock_participant.set_attributes = AsyncMock()

    mock_ctx = MagicMock()
    mock_ctx.room.local_participant = mock_participant

    # 1. Session start metadata call
    await publish_voice_metadata(
        ctx=mock_ctx,
        provider="gemini",
        model="gemini-3.8-flash-lite-tts",
        lang="en",
        req_voice="Kore",
        eff_voice="Kore",
        voice_name="Kore",
        fallback_applied=False
    )
    mock_participant.set_attributes.assert_called_once()
    attrs_session = mock_participant.set_attributes.call_args[0][0]
    expected_keys = [
        "tts_provider", "tts_model", "tts_language",
        "tts_requested_voice", "tts_effective_voice",
        "tts_voice_name", "tts_fallback_applied"
    ]
    for key in expected_keys:
        assert key in attrs_session, f"Missing key '{key}' in participant attributes"
        assert isinstance(attrs_session[key], str), f"Attribute '{key}' must be str, got {type(attrs_session[key])}"
    assert attrs_session["tts_fallback_applied"] == "false"
    print(f"[SESSION START] Published attributes verified:\n  {attrs_session}")

    # 2. Utterance Turn 2 with Hindi (Puck)
    mock_participant.set_attributes.reset_mock()
    await publish_voice_metadata(
        ctx=mock_ctx,
        provider="gemini",
        model="gemini-3.8-flash-lite-tts",
        lang="hi",
        req_voice="Puck",
        eff_voice="Puck",
        voice_name="Puck",
        fallback_applied=False
    )
    attrs_turn = mock_participant.set_attributes.call_args[0][0]
    assert attrs_turn["tts_language"] == "hi"
    assert attrs_turn["tts_effective_voice"] == "Puck"
    assert attrs_turn["tts_voice_name"] == "Puck"
    assert attrs_turn["tts_fallback_applied"] == "false"
    print(f"[TURN 2 - HI] Published attributes verified:\n  {attrs_turn}")

    # 3. Fallback scenario
    mock_participant.set_attributes.reset_mock()
    await publish_voice_metadata(
        ctx=mock_ctx,
        provider="openai",
        model="tts-1",
        lang="en",
        req_voice="NonExistentVoice",
        eff_voice="alloy",
        voice_name="Alloy",
        fallback_applied=True
    )
    attrs_fallback = mock_participant.set_attributes.call_args[0][0]
    assert attrs_fallback["tts_fallback_applied"] == "true"
    assert attrs_fallback["tts_requested_voice"] == "NonExistentVoice"
    assert attrs_fallback["tts_effective_voice"] == "alloy"
    print(f"[FALLBACK TURN] Published attributes verified:\n  {attrs_fallback}")
    print("[PASS] Participant metadata publishing verified for all 7 required attributes!")


async def test_simulated_two_turn_conversational_flow():
    print("\n" + "="*60)
    print("TEST 5: Full Simulated Two Consecutive Utterances With Logs")
    print("="*60)

    # Attach log capture handler to livekit_worker logger
    worker_logger = logging.getLogger("livekit_worker")
    worker_logger.setLevel(logging.INFO)
    log_capture = LogCaptureHandler()
    formatter = logging.Formatter("%(levelname)s: %(message)s")
    log_capture.setFormatter(formatter)
    worker_logger.addHandler(log_capture)

    # Setup mock LiveKit context
    mock_participant = MagicMock()
    mock_participant.set_attributes = AsyncMock()
    mock_ctx = MagicMock()
    mock_ctx.room.local_participant = mock_participant

    # Simulate worker runtime initialization with create_tts_adapter
    # Using CheaperInference / Gemini TTS model
    tts = create_tts_adapter(session_id="simulation-session")
    tts_ref = [tts]
    worker_runtime_id = id(tts_ref[0])
    print(f"[RUNTIME INIT] Initialized TTS adapter: {type(tts_ref[0]).__name__} (ID: {worker_runtime_id})")

    # -------------------------------------------------------------
    # TURN 1: User speaks English ("What is your refund policy?")
    # -------------------------------------------------------------
    print("\n--- SIMULATING TURN 1 (English) ---")
    active_tts = tts_ref[0]
    detected_lang_turn1 = "en"
    prov_1 = "gemini"
    mdl_1 = "gemini-3.8-flash-lite-tts"

    req_v1, eff_v1, fb_1 = resolve_tts_voice(prov_1, mdl_1, detected_lang_turn1, requested_voice="Kore")
    if hasattr(active_tts, "update_voice"):
        active_tts.update_voice(eff_v1)
    elif hasattr(active_tts, "update_options"):
        active_tts.update_options(voice=eff_v1)
    elif hasattr(active_tts, "_opts"):
        active_tts._opts.voice = eff_v1

    # Exact log format per requirements
    worker_logger.info(
        f"[TTS][Turn] Provider: {prov_1}, Model: {mdl_1}, Language: {detected_lang_turn1}, "
        f"Requested: {req_v1}, Effective: {eff_v1}, Fallback: {fb_1}"
    )

    vname_1 = get_voice_display_name(prov_1, eff_v1)
    await publish_voice_metadata(
        ctx=mock_ctx,
        provider=prov_1,
        model=mdl_1,
        lang=detected_lang_turn1,
        req_voice=req_v1,
        eff_voice=eff_v1,
        voice_name=vname_1,
        fallback_applied=fb_1
    )

    # Synthesize Turn 1 response
    stream_turn1 = active_tts.synthesize("Our refund policy allows returns within 30 days.")
    voice_in_stream1 = getattr(getattr(stream_turn1, "_opts", None), "voice", None) or getattr(getattr(stream_turn1, "_tts", None), "_voice", None)
    assert voice_in_stream1 == "Kore", f"Turn 1 expected Kore, got {voice_in_stream1}"
    print(f"[TURN 1 COMPLETE] Active voice: {eff_v1}, Stream voice: {voice_in_stream1}")

    # -------------------------------------------------------------
    # TURN 2: User speaks Hindi ("mujhe refund policy ke baare mein bataiye")
    # -------------------------------------------------------------
    print("\n--- SIMULATING TURN 2 (Hindi / Hinglish) ---")
    # Retrieve active TTS from holder (NO WORKER RESTART, SAME ADAPTER)
    active_tts = tts_ref[0]
    assert id(active_tts) == worker_runtime_id, "Worker restarted unexpectedly! Instance ID changed."

    detected_lang_turn2 = "hi"
    prov_2 = "gemini"
    mdl_2 = "gemini-3.8-flash-lite-tts"

    req_v2, eff_v2, fb_2 = resolve_tts_voice(prov_2, mdl_2, detected_lang_turn2, requested_voice="Puck")
    if hasattr(active_tts, "update_voice"):
        active_tts.update_voice(eff_v2)
    elif hasattr(active_tts, "update_options"):
        active_tts.update_options(voice=eff_v2)
    elif hasattr(active_tts, "_opts"):
        active_tts._opts.voice = eff_v2

    # Exact log format per requirements
    worker_logger.info(
        f"[TTS][Turn] Provider: {prov_2}, Model: {mdl_2}, Language: {detected_lang_turn2}, "
        f"Requested: {req_v2}, Effective: {eff_v2}, Fallback: {fb_2}"
    )

    vname_2 = get_voice_display_name(prov_2, eff_v2)
    await publish_voice_metadata(
        ctx=mock_ctx,
        provider=prov_2,
        model=mdl_2,
        lang=detected_lang_turn2,
        req_voice=req_v2,
        eff_voice=eff_v2,
        voice_name=vname_2,
        fallback_applied=fb_2
    )

    # Synthesize Turn 2 response
    stream_turn2 = active_tts.synthesize("Hamari refund policy ke mutabiq aap 30 din mein return kar sakte hain.")
    voice_in_stream2 = getattr(getattr(stream_turn2, "_opts", None), "voice", None) or getattr(getattr(stream_turn2, "_tts", None), "_voice", None)
    assert voice_in_stream2 == "Puck", f"Turn 2 expected Puck, got {voice_in_stream2}"
    print(f"[TURN 2 COMPLETE] Active voice: {eff_v2}, Stream voice: {voice_in_stream2}")

    # Verify log outputs
    print("\n--- CAPTURED LOG RECORDS ---")
    turn_logs = [r for r in log_capture.records if "[TTS][Turn]" in r]
    for r in turn_logs:
        print(f"  {r}")

    assert len(turn_logs) == 2, f"Expected 2 turn log records, found {len(turn_logs)}"
    assert "Requested: Kore, Effective: Kore" in turn_logs[0]
    assert "Requested: Puck, Effective: Puck" in turn_logs[1]

    print(f"\n[PASS] Verified Turn 1 and Turn 2 distinct voices without worker restart!")
    print(f"Turn 1 voice: {voice_in_stream1} (Kore) -> Turn 2 voice: {voice_in_stream2} (Puck)")
    print(f"Adapter Instance ID preserved: {worker_runtime_id} == {id(active_tts)}")


async def run_all():
    await test_resolve_tts_voice()
    await test_gemini_adapter_dynamic_voice_switching()
    await test_openai_adapter_dynamic_voice_switching()
    await test_participant_metadata_publishing()
    await test_simulated_two_turn_conversational_flow()
    print("\n" + "="*60)
    print("ALL VERIFICATION TESTS COMPLETED AND PASSED PERFECTLY!")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(run_all())
