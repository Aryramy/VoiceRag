import asyncio
import pytest
import uuid
import time
from fastapi.testclient import TestClient
from app.main import app
from app.core.database import (
    init_db,
    record_api_usage,
    get_analytics_overview,
    get_analytics_conversations,
    get_conversation_usage,
    get_provider_breakdown,
)
from app.core.pricing import (
    calculate_cost,
    extract_gemini_usage,
    extract_openai_usage,
    ACTIVE_PRICING_VERSION,
)


def test_pricing_and_missing_metadata_invariants():
    """Verify pricing calculations and strict invariant: never estimate missing tokens as actual usage."""
    # 1. Exact Gemini Text & Audio calculation
    cost, is_est = calculate_cost(
        model_id="gemini-3.1-flash-lite",
        service_type="llm",
        input_tokens=1000,
        output_tokens=500,
        audio_input_tokens=2000,
        audio_output_tokens=1000,
    )
    # Expected: (1000/1M * 0.075) + (500/1M * 0.30) + (2000/1M * 2.0) + (1000/1M * 8.0)
    # = 0.000075 + 0.000150 + 0.004000 + 0.008000 = 0.012225
    assert cost == pytest.approx(0.012225, rel=1e-4)
    assert not is_est

    # 2. Invariant: Missing token metadata is never estimated as actual tokens
    empty_usage = extract_gemini_usage(None)
    assert empty_usage["has_usage"] is False
    assert empty_usage["input_tokens"] == 0
    assert empty_usage["output_tokens"] == 0
    assert empty_usage["audio_input_tokens"] == 0
    assert empty_usage["audio_output_tokens"] == 0

    cost_empty, is_est_empty = calculate_cost(
        model_id="gemini-3.1-flash-lite",
        service_type="llm",
        input_tokens=empty_usage["input_tokens"],
        output_tokens=empty_usage["output_tokens"],
    )
    assert cost_empty == 0.0
    assert not is_est_empty

    # 3. Whisper STT duration rate
    cost_whisper, is_est_whisper = calculate_cost(
        model_id="whisper-1",
        service_type="stt",
        audio_duration_seconds=30.0,
    )
    # 30.0 * 0.0001 = 0.003
    assert cost_whisper == pytest.approx(0.003, rel=1e-4)


def test_controlled_two_minute_voice_conversation_simulation():
    """Simulates a controlled multi-turn voice session across STT, LLM (rewrite + answer), and TTS.
    
    Verifies:
    1. All STT, LLM, and TTS requests are recorded.
    2. Individual model costs are calculated separately.
    3. The sum of individual costs matches the total conversation cost.
    4. Granular chronological inspection returns all records.
    """
    async def _run_sim():
        convo_id = f"test-voice-session-{uuid.uuid4().hex[:8]}"

        # Turn 1: User says "Hello, what is the warranty policy on mobile devices?" (approx 4.0s audio)
        # 1.1 STT Call
        stt_dur_1 = 4.2
        stt_cost_1, _ = calculate_cost("gemini-3.5-transcribe-live", "stt", audio_duration_seconds=stt_dur_1)
        await record_api_usage(
            request_id=f"{convo_id}_t1_stt",
            conversation_id=convo_id,
            service_type="stt",
            provider="google-gemini",
            model_id="gemini-3.5-transcribe-live",
            audio_duration_seconds=stt_dur_1,
            cost_usd=stt_cost_1,
            status="success",
            metadata_json={"transcript": "Hello, what is the warranty policy on mobile devices?"}
        )

        # 1.2 Query Rewrite LLM Call
        rewrite_cost_1, _ = calculate_cost("gemini-3.1-flash-lite", "llm", input_tokens=150, output_tokens=25)
        await record_api_usage(
            request_id=f"{convo_id}_t1_rewrite",
            conversation_id=convo_id,
            service_type="llm",
            provider="google-gemini",
            model_id="gemini-3.1-flash-lite",
            input_tokens=150,
            output_tokens=25,
            cost_usd=rewrite_cost_1,
            status="success",
        )

        # 1.3 Answer Generation LLM Call
        answer_cost_1, _ = calculate_cost("gemini-3.1-flash-lite", "llm", input_tokens=850, output_tokens=90)
        await record_api_usage(
            request_id=f"{convo_id}_t1_answer",
            conversation_id=convo_id,
            service_type="llm",
            provider="google-gemini",
            model_id="gemini-3.1-flash-lite",
            input_tokens=850,
            output_tokens=90,
            cost_usd=answer_cost_1,
            status="success",
        )

        # 1.4 TTS Synthesis Call (approx 5.5s synthesized audio)
        tts_dur_1 = 5.5
        tts_cost_1, _ = calculate_cost("gemini-3.8-flash-lite-tts", "tts", audio_duration_seconds=tts_dur_1, character_count=120)
        await record_api_usage(
            request_id=f"{convo_id}_t1_tts",
            conversation_id=convo_id,
            service_type="tts",
            provider="google-gemini",
            model_id="gemini-3.8-flash-lite-tts",
            audio_duration_seconds=tts_dur_1,
            character_count=120,
            cost_usd=tts_cost_1,
            status="success",
        )

        # Turn 2: User follow up "Does it cover liquid spills?" (approx 3.0s audio)
        # 2.1 STT Call
        stt_dur_2 = 3.1
        stt_cost_2, _ = calculate_cost("gemini-3.5-transcribe-live", "stt", audio_duration_seconds=stt_dur_2)
        await record_api_usage(
            request_id=f"{convo_id}_t2_stt",
            conversation_id=convo_id,
            service_type="stt",
            provider="google-gemini",
            model_id="gemini-3.5-transcribe-live",
            audio_duration_seconds=stt_dur_2,
            cost_usd=stt_cost_2,
            status="success",
        )

        # 2.2 LLM Answer Call
        answer_cost_2, _ = calculate_cost("gemini-3.1-flash-lite", "llm", input_tokens=950, output_tokens=65)
        await record_api_usage(
            request_id=f"{convo_id}_t2_answer",
            conversation_id=convo_id,
            service_type="llm",
            provider="google-gemini",
            model_id="gemini-3.1-flash-lite",
            input_tokens=950,
            output_tokens=65,
            cost_usd=answer_cost_2,
            status="success",
        )

        # 2.3 TTS Call (approx 4.0s audio)
        tts_dur_2 = 4.1
        tts_cost_2, _ = calculate_cost("gemini-3.8-flash-lite-tts", "tts", audio_duration_seconds=tts_dur_2, character_count=85)
        await record_api_usage(
            request_id=f"{convo_id}_t2_tts",
            conversation_id=convo_id,
            service_type="tts",
            provider="google-gemini",
            model_id="gemini-3.8-flash-lite-tts",
            audio_duration_seconds=tts_dur_2,
            character_count=85,
            cost_usd=tts_cost_2,
            status="success",
        )

        # Fetch drilldown records for this session
        records = await get_conversation_usage(convo_id)
        assert len(records) == 7

        # Verify individual service costs
        expected_stt_cost = round(stt_cost_1 + stt_cost_2, 6)
        expected_llm_cost = round(rewrite_cost_1 + answer_cost_1 + answer_cost_2, 6)
        expected_tts_cost = round(tts_cost_1 + tts_cost_2, 6)
        expected_total_cost = round(expected_stt_cost + expected_llm_cost + expected_tts_cost, 6)

        # Fetch session summary
        convo_summaries = await get_analytics_conversations(limit=100)
        session_summary = next((s for s in convo_summaries if s["conversation_id"] == convo_id), None)
        assert session_summary is not None

        assert session_summary["total_requests"] == 7
        assert session_summary["failed_requests"] == 0
        assert session_summary["stt_cost_usd"] == pytest.approx(expected_stt_cost, rel=1e-4)
        assert session_summary["llm_cost_usd"] == pytest.approx(expected_llm_cost, rel=1e-4)
        assert session_summary["tts_cost_usd"] == pytest.approx(expected_tts_cost, rel=1e-4)

        # Verify sum of individual costs matches total conversation cost
        sum_individual = round(
            session_summary["stt_cost_usd"] + session_summary["llm_cost_usd"] + session_summary["tts_cost_usd"],
            6,
        )
        assert sum_individual == pytest.approx(session_summary["total_cost_usd"], rel=1e-4)
        assert session_summary["total_cost_usd"] == pytest.approx(expected_total_cost, rel=1e-4)

    asyncio.run(_run_sim())


def test_fastapi_analytics_endpoints():
    """Verify that all FastAPI analytics endpoints respond with valid JSON and HTTP 200."""
    with TestClient(app) as client:
        # Overview endpoint
        res_overview = client.get("/api/analytics/overview")
        assert res_overview.status_code == 200
        data_overview = res_overview.json()
        assert "total_cost_usd" in data_overview
        assert "stt_cost_usd" in data_overview
        assert "llm_cost_usd" in data_overview
        assert "tts_cost_usd" in data_overview
        assert "cost_per_conversation" in data_overview
        assert "cost_per_minute" in data_overview
        assert "model_breakdown" in data_overview

        # Conversations endpoint
        res_convos = client.get("/api/analytics/conversations")
        assert res_convos.status_code == 200
        data_convos = res_convos.json()
        assert "conversations" in data_convos

        # Provider breakdown endpoint
        res_breakdown = client.get("/api/analytics/breakdown")
        assert res_breakdown.status_code == 200
        data_breakdown = res_breakdown.json()
        assert "breakdown" in data_breakdown
