"""tests/test_gemini_live_realtime.py

Verifies protocol guardrails, system instruction wiring, thinking_config isolation,
and NON_BLOCKING tool behavior for VOICE_MODE=gemini_live RealtimeModel.
"""

import asyncio
import time
import pytest
from google.genai import types as genai_types
from livekit.agents import llm
from livekit.agents.utils import is_given

from app.config import settings
from app.worker.adapters import (
    create_realtime_model,
    create_tts_adapter,
    build_gemini_live_instructions,
    GeminiTTSAdapter,
)


def test_realtime_model_guardrails_standard_live(monkeypatch):
    """gemini-3.8-live MUST omit thinking_config, wire GEMINI_LIVE_SYSTEM_INSTRUCTION,
    and avoid deprecated flags (enable_affective_dialog, proactivity, tool_response_scheduling)."""
    monkeypatch.setattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live")
    monkeypatch.setattr(settings, "GEMINI_LIVE_VOICE", "Aoede")
    monkeypatch.setattr(settings, "VOICE_DELIVERY_NOTES", "")
    monkeypatch.setattr(
        settings,
        "GEMINI_LIVE_SYSTEM_INSTRUCTION",
        "Speak warmly like a friendly peer with natural pacing.",
    )

    rm = create_realtime_model()
    assert rm.model == "gemini-3.8-live"
    assert rm._opts.voice == "Aoede"
    assert rm._opts.api_version == "v1alpha"
    assert rm._opts.tool_behavior == genai_types.Behavior.NON_BLOCKING
    assert not is_given(rm._opts.thinking_config)
    assert not is_given(rm._opts.enable_affective_dialog)
    assert not is_given(rm._opts.proactivity)
    assert not is_given(rm._opts.tool_response_scheduling)
    assert "Speak warmly like a friendly peer" in rm._opts.instructions
    assert "search_knowledge_base" in rm._opts.instructions
    assert is_given(rm._opts.realtime_input_config)
    aad = rm._opts.realtime_input_config.automatic_activity_detection
    assert aad.silence_duration_ms == 700
    assert aad.prefix_padding_ms == 300
    assert aad.start_of_speech_sensitivity == genai_types.StartSensitivity.START_SENSITIVITY_LOW
    assert aad.end_of_speech_sensitivity == genai_types.EndSensitivity.END_SENSITIVITY_LOW
    assert "Spanish" in rm._opts.instructions
    assert "English, Arabic, or Hinglish" in rm._opts.instructions
    assert "PROPORTIONAL VOICE LENGTH" in rm._opts.instructions
    assert "SPECIFIC-OVER-GENERAL" in rm._opts.instructions


@pytest.mark.anyio
async def test_retrieve_kb_tool_payload_preserves_sla_same_day(monkeypatch):
    """retrieve_kb_tool_payload must preserve full Markdown SLA rows like 'Same day' without 360-char truncation."""
    from app.worker import livekit_worker

    long_markdown_chunk = (
        "|Task Type|Priority|Response|Completion SLA|\n"
        "|---|---|---|---|\n"
        + "\n".join(f"|Routine Task {i}|LOW|24 hours|5 business days|" for i in range(22))
        + "\n|Direct Task|URGENT|<= 2 hours|Same day|"
    )
    assert len(long_markdown_chunk) > 1000

    captured = {}

    async def fake_search_qdrant(*, query, top_k, min_score_threshold, chunk_floor, **kwargs):
        captured["query"] = query
        captured["top_k"] = top_k
        return (
            [
                {
                    "id": "chunk-sla-1",
                    "source_file": "sla_policy.md",
                    "score": 0.9964,
                    "text": long_markdown_chunk,
                }
            ],
            0.9964,
        )

    monkeypatch.setattr(livekit_worker, "search_qdrant", fake_search_qdrant)
    payload, cites, hit_count = await livekit_worker.retrieve_kb_tool_payload(
        "Emergency Direct Task SLA completion time"
    )
    assert hit_count == 1
    assert captured["top_k"] == 6
    assert len(cites) == 1
    assert "Same day" in payload
    assert "\n|Direct Task|URGENT|<= 2 hours|Same day|" in payload


def test_realtime_model_guardrails_extended_thinking(monkeypatch):
    """gemini-3.8-live-extended-thinking MUST pass valid ThinkingConfig (never MINIMAL or None)."""
    monkeypatch.setattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live-extended-thinking")
    monkeypatch.setattr(settings, "GEMINI_LIVE_THINKING_LEVEL", "MINIMAL")

    rm = create_realtime_model()
    assert rm.model == "gemini-3.8-live-extended-thinking"
    assert is_given(rm._opts.thinking_config)
    # Invalid 'MINIMAL' must be sanitized to 'LOW'
    assert rm._opts.thinking_config.thinking_level == genai_types.ThinkingLevel.LOW


def test_create_tts_adapter_never_returns_gemini_live_wrapper(monkeypatch):
    """create_tts_adapter must return GeminiTTSAdapter (never misuse GeminiLiveTTSAdapter)."""
    monkeypatch.setattr(settings, "TTS_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "VOICE_MODE", "standard")
    adapter = create_tts_adapter()
    assert isinstance(adapter, GeminiTTSAdapter)


@pytest.mark.anyio
async def test_realtime_model_live_social_and_tool_handshake(monkeypatch):
    """Smoke-tests create_realtime_model against live Gemini WebSocket for social + tool setup."""
    if not settings.GEMINI_API_KEY:
        pytest.skip("GEMINI_API_KEY not configured")

    monkeypatch.setattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live")
    monkeypatch.setattr(settings, "GEMINI_LIVE_VOICE", "Aoede")
    rm = create_realtime_model()

    @llm.function_tool(
        name="search_knowledge_base",
        description="Search enterprise SLA policies.",
    )
    async def search_knowledge_base(query: str) -> str:
        return "Emergency Direct Task SLA is within 2 hours response and same-day completion."

    sess = rm.session()
    await sess.update_tools([search_knowledge_base])
    try:
        t0 = time.perf_counter()
        fut = sess.generate_reply(instructions="The user said: Hi, how are you?")
        gen = await asyncio.wait_for(fut, timeout=10.0)
        first_frame_ms = None
        frame_count = 0
        async for msg in gen.message_stream:
            async for _ in msg.audio_stream:
                if first_frame_ms is None:
                    first_frame_ms = (time.perf_counter() - t0) * 1000
                frame_count += 1
        assert frame_count > 0
        assert first_frame_ms is not None
    finally:
        await sess.aclose()


@pytest.mark.anyio
async def test_gemini_live_five_policy_regression_cases(monkeypatch):
    """Verifies all 5 policy questions end-to-end across retrieve_kb_tool_payload and Gemini Live RealtimeModel."""
    import re
    from livekit.agents import Agent, AgentSession
    from app.core.qdrant_client import get_reranker, init_qdrant, get_qdrant_client, COLLECTION_NAME
    from app.worker import livekit_worker

    if not settings.GEMINI_API_KEY:
        pytest.skip("GEMINI_API_KEY not configured")

    await init_qdrant()
    qc = get_qdrant_client()
    if qc is None:
        pytest.skip("Qdrant client unavailable")
    cnt = await qc.count(collection_name=COLLECTION_NAME, exact=False)
    if getattr(cnt, "count", 0) == 0:
        pytest.skip("Qdrant collection is empty")

    get_reranker()
    monkeypatch.setattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live")
    monkeypatch.setattr(settings, "GEMINI_LIVE_VOICE", "Aoede")
    instructions = build_gemini_live_instructions()

    cases = [
        {
            "name": "1_emergency_direct_task_sla",
            "question": "What is the emergency direct task SLA completion time?",
            "kb_checks": [lambda p: "same day" in p.lower(), lambda p: "urgent" in p.lower()],
            "ans_checks": [
                lambda a: ("same day" in a.lower() or "same-day" in a.lower()),
                lambda a: ("urgent" in a.lower() or "two hour" in a.lower() or "2 hour" in a.lower()),
            ],
            "min_words": 10,
            "max_words": 65,
        },
        {
            "name": "2_arabic_english_4500_word_translation",
            "question": "How many business days does it take to translate a 4,500-word Arabic report into English?",
            "kb_checks": [lambda p: ("10–12" in p or "10-12" in p)],
            "ans_checks": [
                lambda a: ("10" in a or "ten" in a.lower()) and ("12" in a or "twelve" in a.lower()),
                lambda a: not re.search(r"\b(5|five)\s*(to|-|–)\s*(7|seven)\s+business\s+days", a.lower()),
            ],
            "min_words": 10,
            "max_words": 65,
        },
        {
            "name": "3_ramadan_sla_extension",
            "question": "What happens to SLA timeframes during Ramadan?",
            "kb_checks": [lambda p: "50%" in p, lambda p: "not apply to urgent" in p.lower()],
            "ans_checks": [
                lambda a: ("50" in a or "fifty" in a.lower()),
                lambda a: "urgent" in a.lower(),
            ],
            "min_words": 12,
            "max_words": 65,
        },
        {
            "name": "4_email_6_scenario",
            "question": "In what exact scenario do I need to send Email 6?",
            "kb_checks": [
                lambda p: "compressed delivery not granted" in p.lower(),
                lambda p: "prc coordinator" in p.lower(),
                lambda p: "remains active" in p.lower(),
            ],
            "ans_checks": [
                lambda a: "compressed" in a.lower() or "shortened" in a.lower() or "earlier" in a.lower(),
                lambda a: "coordinator" in a.lower(),
                lambda a: "not" in a.lower() and ("decline" in a.lower() or "active" in a.lower() or "standard" in a.lower()),
                lambda a: any(w in a.lower() for w in ("capacity", "work in progress", "work already in progress", "quality")),
            ],
            "min_words": 20,
            "max_words": 75,
        },
        {
            "name": "5_974_form_purpose_and_sla",
            "question": "What is the 974 form used for?",
            "kb_checks": [
                lambda p: "performance marketing" in p.lower(),
                lambda p: ("5–7" in p or "5-7" in p),
                lambda p: "creatives, links, and approvals" in p.lower(),
            ],
            "ans_checks": [
                lambda a: "performance marketing" in a.lower() or "campaign" in a.lower(),
                lambda a: ("5" in a or "five" in a.lower()) and ("7" in a or "seven" in a.lower()),
                lambda a: ("approval" in a.lower() and ("creative" in a.lower() or "detail" in a.lower() or "link" in a.lower())),
            ],
            "min_words": 20,
            "max_words": 75,
        },
    ]

    for case in cases:
        # Step 1: Direct retrieval verification
        direct_payload, _, direct_hits = await livekit_worker.retrieve_kb_tool_payload(case["question"], timeout=12.0)
        hdrs = [ln for ln in direct_payload.splitlines() if ln.startswith("[PRC SLA Internal.pdf")]
        print(f"\n=== CASE {case['name']} ===")
        print(f"[KB Direct] hits={direct_hits} returned_chars={len(direct_payload)} headers={hdrs}")
        assert direct_hits >= 1, f"{case['name']} returned {direct_hits} hits"
        for idx, chk in enumerate(case["kb_checks"]):
            assert chk(direct_payload), f"{case['name']} KB payload check #{idx} failed"

        # Step 2: End-to-end RealtimeModel + AgentSession verification
        rm = create_realtime_model(instructions=instructions)
        tool_queries = []
        tool_payloads = []

        @llm.function_tool(
            name="search_knowledge_base",
            description=livekit_worker.SEARCH_KB_TOOL_DESCRIPTION,
        )
        async def search_knowledge_base(query: str) -> str:
            tool_queries.append(query)
            p, _, n = await livekit_worker.retrieve_kb_tool_payload(query, timeout=12.0)
            tool_payloads.append((n, len(p), [ln for ln in p.splitlines() if ln.startswith("[PRC SLA Internal.pdf")]))
            return p

        agent = Agent(instructions=instructions, tools=[search_knowledge_base])
        async with AgentSession(llm=rm) as sess:
            await sess.start(agent)
            res = await sess.run(user_input=case["question"])

        asst_msgs = [
            " ".join(str(c) for c in ev.item.content)
            for ev in res.events
            if getattr(ev, "type", None) == "message" and getattr(ev.item, "role", None) == "assistant"
        ]
        answer = " ".join(asst_msgs).strip()
        word_count = len(answer.split())
        print(f"[Live Query] {tool_queries} -> {tool_payloads}")
        print(f"[Live Answer] ({word_count} words): {answer}")

        assert tool_queries, f"{case['name']} did not invoke search_knowledge_base"
        assert answer, f"{case['name']} returned empty assistant response"
        assert case["min_words"] <= word_count <= case["max_words"], (
            f"{case['name']} word_count={word_count} outside [{case['min_words']}, {case['max_words']}]: {answer}"
        )
        for idx, chk in enumerate(case["ans_checks"]):
            assert chk(answer), f"{case['name']} answer check #{idx} failed: {answer}"
