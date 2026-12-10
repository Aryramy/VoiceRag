"""tests/test_openai_realtime_and_persona.py

Comprehensive Phase 5 tests for:
1. Decoupled Settings Schema & Backward-Compatible Migration
2. Independent Vault Key Validation (400 errors on missing/cleared key)
3. Provider Independence Matrix (Text LLM x Voice Engine)
4. Single Source of Truth Persona Compiler & /api/admin/persona/preview
5. OpenAIRealtimeAdapter (GA v1 modalities, VAD, 10 voices, mid-session voice lock, 55m limit)
6. Separate cached text vs cached audio pricing & api_usage_records telemetry
7. /api/admin/voice/test-live validation & mocked handshake
"""

import base64
import json
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

import app.api.admin as admin_api
import app.api.settings as settings_api
from app.auth.dependencies import AuthenticatedUser, require_admin
from app.config import Settings, settings
from app.core.persona_compiler import AgentPersona, compile_preview_bundle, compile_system_prompt
from app.core.pricing import calculate_cost_detailed
from app.main import app
from app.voice.factory import VoiceEngineFactory, validate_voice_engine_requirements
from app.voice.openai_realtime import (
    OPENAI_REALTIME_MAX_SESSION_SECONDS,
    OPENAI_REALTIME_MODELS,
    OPENAI_REALTIME_VOICES,
    OpenAIRealtimeAdapter,
)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    original_env_path = settings_api.ENV_FILE_PATH
    temp_env = tmp_path / ".env.test"
    content = """# Providers
LLM_PROVIDER=gemini
STT_PROVIDER=gemini
TTS_PROVIDER=gemini
VOICE_ENGINE_MODE=modular_tts
VOICE_MODE=standard
GEMINI_LIVE_ENABLED=false
GEMINI_API_KEY=AIzaFakeGeminiTestKey000000000000000000
OPENAI_API_KEY=sk-test-openai-key-0000000000000000000
OPENROUTER_API_KEY=sk-or-test-key-0000000000000000000
AGENT_NAME=Nova
SPEAKING_STYLE=friendly
CUSTOM_SPEAKING_STYLE_DESC=
VOICE_DELIVERY_NOTES=
GEMINI_LIVE_SYSTEM_INSTRUCTION=
"""
    temp_env.write_text(content, encoding="utf-8")
    monkeypatch.setattr(settings_api, "ENV_FILE_PATH", str(temp_env))
    # Snapshot settings attributes mutated during endpoint tests so suite stays clean
    tracked_keys = [
        "LLM_PROVIDER",
        "STT_PROVIDER",
        "TTS_PROVIDER",
        "VOICE_ENGINE_MODE",
        "VOICE_MODE",
        "GEMINI_LIVE_ENABLED",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "OPENAI_REALTIME_MODEL",
        "OPENAI_REALTIME_VOICE",
        "OPENAI_REALTIME_VAD_MODE",
        "OPENAI_REALTIME_VAD_EAGERNESS",
        "CUSTOM_SPEAKING_STYLE_DESC",
        "VOICE_DELIVERY_NOTES",
        "GEMINI_LIVE_SYSTEM_INSTRUCTION",
        "AGENT_NAME",
        "SPEAKING_STYLE",
    ]
    saved_vals = {k: getattr(settings, k, None) for k in tracked_keys}
    # Align in-memory settings with isolated .env defaults so tests don't inherit host .env live state
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "STT_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "TTS_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "VOICE_ENGINE_MODE", "modular_tts")
    monkeypatch.setattr(settings, "VOICE_MODE", "standard")
    monkeypatch.setattr(settings, "GEMINI_LIVE_ENABLED", False)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaFakeGeminiTestKey000000000000000000")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-openai-key-0000000000000000000")
    yield temp_env
    monkeypatch.setattr(settings_api, "ENV_FILE_PATH", original_env_path)
    for k, v in saved_vals.items():
        setattr(settings, k, v)


@pytest.fixture
def admin_client(isolated_env):
    async def fake_admin():
        return AuthenticatedUser(
            id="test-admin-1",
            email="admin@voicerag.local",
            full_name="Test Admin",
            role="admin",
            is_active=True,
            token_version=1,
            jti="test-jti-1",
            session_created_at=datetime.now(timezone.utc),
            capabilities=["settings:edit"],
        )

    app.dependency_overrides[require_admin] = fake_admin
    client = TestClient(app)
    yield client
    app.dependency_overrides.pop(require_admin, None)


# ---------------------------------------------------------------------------
# 1. Backward Compatibility & Schema Migration
# ---------------------------------------------------------------------------

def test_backward_compatible_voice_engine_mapping():
    """Legacy VOICE_MODE / GEMINI_LIVE_ENABLED map cleanly when VOICE_ENGINE_MODE is unset."""
    s_legacy_live = Settings(VOICE_ENGINE_MODE="", VOICE_MODE="gemini_live", GEMINI_LIVE_ENABLED=False)
    assert s_legacy_live.effective_voice_engine_mode == "gemini_live"
    assert s_legacy_live.is_gemini_live_active is True
    assert s_legacy_live.is_openai_realtime_active is False

    s_bool_live = Settings(VOICE_ENGINE_MODE="", VOICE_MODE="standard", GEMINI_LIVE_ENABLED=True)
    assert s_bool_live.effective_voice_engine_mode == "gemini_live"

    s_std = Settings(VOICE_ENGINE_MODE="", VOICE_MODE="standard", GEMINI_LIVE_ENABLED=False)
    assert s_std.effective_voice_engine_mode == "modular_tts"
    assert s_std.is_live_voice_active is False

    s_oai = Settings(VOICE_ENGINE_MODE="openai_realtime", VOICE_MODE="gemini_live", GEMINI_LIVE_ENABLED=True)
    assert s_oai.effective_voice_engine_mode == "openai_realtime"
    assert s_oai.is_openai_realtime_active is True
    assert s_oai.is_gemini_live_active is False


def test_effective_chat_model_not_overridden_by_live_voice():
    """Text/RAG LLM provider & model stay decoupled from active Live Voice engine."""
    s = Settings(
        LLM_PROVIDER="openai",
        OPENAI_CHAT_MODEL="gpt-4o-mini",
        VOICE_ENGINE_MODE="gemini_live",
        GEMINI_LIVE_MODEL="gemini-3.8-live",
    )
    assert s.effective_llm_provider == "openai"
    assert s.effective_chat_model == "gpt-4o-mini"


# ---------------------------------------------------------------------------
# 2. Independent Vault Key Validation & Provider Matrix
# ---------------------------------------------------------------------------

def test_vault_validation_respects_explicit_empty_override(monkeypatch):
    """validate_voice_engine_requirements must never fall back to in-memory settings when key is cleared."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "in-memory-still-populated")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "in-memory-still-populated")

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        validate_voice_engine_requirements("gemini_live", {"GEMINI_API_KEY": ""})

    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        validate_voice_engine_requirements("openai_realtime", {"OPENAI_API_KEY": ""})

    # Independent: OpenAI key not required for gemini_live, Gemini key not required for openai_realtime
    validate_voice_engine_requirements(
        "gemini_live", {"GEMINI_API_KEY": "AIzaRealKey", "OPENAI_API_KEY": ""}
    )
    validate_voice_engine_requirements(
        "openai_realtime", {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "sk-RealKey"}
    )


@pytest.mark.parametrize(
    "llm_provider,voice_engine",
    [
        ("openai", "gemini_live"),
        ("gemini", "openai_realtime"),
        ("local", "openai_realtime"),
        ("openrouter", "gemini_live"),
        ("cheaper_inference", "openai_realtime"),
    ],
)
def test_provider_independence_matrix(admin_client, isolated_env, llm_provider, voice_engine):
    """Any LLM provider can combine freely with any Voice Engine when the voice engine's Vault key exists."""
    resp = admin_client.post(
        "/api/settings",
        json={
            "settings": {
                "LLM_PROVIDER": llm_provider,
                "VOICE_ENGINE_MODE": voice_engine,
            }
        },
    )
    assert resp.status_code == 200, resp.text
    expected_llm = "cheaperinference" if llm_provider == "cheaper_inference" else llm_provider
    assert settings.effective_llm_provider == expected_llm
    assert settings.effective_voice_engine_mode == voice_engine


def test_missing_and_cleared_vault_keys_return_400(admin_client, isolated_env):
    """Activating a Live Engine without its key, or clearing the key while active, returns 400 and rolls back."""
    # Clear OPENAI_API_KEY first while modular_tts is active -> allowed
    r1 = admin_client.post("/api/admin/settings", json={"settings": {"OPENAI_API_KEY": ""}})
    assert r1.status_code == 200

    # Now attempt to activate openai_realtime without OPENAI_API_KEY -> 400
    r2 = admin_client.post(
        "/api/admin/settings",
        json={"settings": {"VOICE_ENGINE_MODE": "openai_realtime"}},
    )
    assert r2.status_code == 400
    assert "OPENAI_API_KEY" in r2.json()["detail"]
    assert settings.effective_voice_engine_mode == "modular_tts"

    # Activate gemini_live (GEMINI_API_KEY exists), then attempt to clear GEMINI_API_KEY -> 400
    r3 = admin_client.post("/api/settings", json={"settings": {"VOICE_ENGINE_MODE": "gemini_live"}})
    assert r3.status_code == 200
    r4 = admin_client.post("/api/settings", json={"settings": {"GEMINI_API_KEY": ""}})
    assert r4.status_code == 400
    assert "GEMINI_API_KEY" in r4.json()["detail"]
    assert settings.effective_voice_engine_mode == "gemini_live"


# ---------------------------------------------------------------------------
# 3. Single Source of Truth Persona Compiler & Voice Delivery Notes Sync
# ---------------------------------------------------------------------------

def test_persona_compiler_all_channels_and_layer_precedence():
    persona = AgentPersona(
        name="Aria",
        role="Enterprise Support Specialist",
        speaking_style="custom",
        custom_style_desc="crisp, executive, and reassuring",
        greeting="Welcome to Enterprise Support.",
        behavior_instructions="Always confirm ticket priority level.",
        custom_system_prompt="",
        voice_delivery_notes="Keep pauses natural around numbers.",
    )
    bundle = compile_preview_bundle(persona)
    assert set(bundle.keys()) == {"text", "voice", "gemini_live", "openai_realtime"}

    for channel_key, prompt in bundle.items():
        assert "Aria (Enterprise Support Specialist)" in prompt
        assert "crisp, executive, and reassuring" in prompt
        assert "Always confirm ticket priority level." in prompt
        assert "LAYER 3 — HIGHEST PRIORITY RAG GROUNDING & SAFETY RULES" in prompt
        assert prompt.index("LAYER 1") < prompt.index("LAYER 2") < prompt.index("LAYER 3")

    assert "~800 characters" in bundle["text"]
    assert "Never read markdown" not in bundle["text"]
    assert "VOICE DELIVERY NOTES" not in bundle["text"]

    for v_key in ("voice", "gemini_live", "openai_realtime"):
        assert "Keep pauses natural around numbers." in bundle[v_key]
        assert "SPOKEN PROSE ONLY" in bundle[v_key] or "Output spoken prose only" in bundle[v_key]

    assert "TOOL-CALL PREAMBLE & UNCLEAR AUDIO (OPENAI REALTIME)" in bundle["openai_realtime"]

    detailed = compile_system_prompt(persona, "text", wants_detailed_text=True)
    assert "TEXT CHAT — DETAILED MODE" in detailed


def test_local_compact_persona_compilation_text_and_voice():
    """Local LLM compact compilation shares AgentPersona + grounding while staying concise for TTFT."""
    persona = AgentPersona(
        name="Kora",
        role="Local Support Assistant",
        speaking_style="custom",
        custom_style_desc="direct and crisp",
        behavior_instructions="Keep steps actionable.",
        voice_delivery_notes="Speak numbers clearly.",
    )
    compact_text = compile_system_prompt(persona, "text", compact=True)
    compact_detailed = compile_system_prompt(persona, "text", wants_detailed_text=True, compact=True)
    compact_voice = compile_system_prompt(persona, "voice", compact=True)
    full_text = compile_system_prompt(persona, "text", compact=False)

    for p in (compact_text, compact_detailed, compact_voice):
        assert "Kora (Local Support Assistant)" in p
        assert "direct and crisp" in p
        assert "Keep steps actionable." in p
        assert "Answer using ONLY the provided context." in p
        assert "Grounding (Highest Priority" in p

    assert "~800 characters" in compact_text
    assert "Cite [1], [2]" in compact_text
    assert "Channel (Text Detailed)" in compact_detailed
    assert "Channel (Voice Spoken)" in compact_voice
    assert "Speak numbers clearly." in compact_voice
    assert "No Markdown" in compact_voice
    assert len(compact_text) < len(full_text)
    assert len(compact_voice) < 600


def test_persona_preview_and_deleted_delivery_notes_no_resurrection(admin_client, isolated_env):
    """Saving VOICE_DELIVERY_NOTES='' must also clear legacy GEMINI_LIVE_SYSTEM_INSTRUCTION so notes stay deleted."""
    # Seed legacy live instruction
    r_seed = admin_client.post(
        "/api/settings",
        json={"settings": {"GEMINI_LIVE_SYSTEM_INSTRUCTION": "Legacy note that should be cleared"}},
    )
    assert r_seed.status_code == 200
    assert settings.effective_voice_delivery_notes == "Legacy note that should be cleared"

    # Update via agent settings with custom_speaking_style_desc and delivery notes
    r_agent = admin_client.post(
        "/api/settings/agent",
        json={
            "agent_name": "Atlas",
            "speaking_style": "custom",
            "custom_speaking_style_desc": "analytical yet warm",
            "voice_delivery_notes": "Enunciate SLA numbers clearly.",
        },
    )
    assert r_agent.status_code == 200
    assert settings.CUSTOM_SPEAKING_STYLE_DESC == "analytical yet warm"
    assert settings.VOICE_DELIVERY_NOTES == "Enunciate SLA numbers clearly."

    # Verify /api/admin/persona/preview reflects custom_speaking_style_desc query param & saved fields
    r_prev = admin_client.get(
        "/api/admin/persona/preview",
        params={"custom_speaking_style_desc": "concise boardroom tone", "speaking_style": "custom"},
    )
    assert r_prev.status_code == 200
    prev_data = r_prev.json()
    assert prev_data["persona"]["custom_style_desc"] == "concise boardroom tone"
    assert "concise boardroom tone" in prev_data["prompts"]["openai_realtime"]

    # Now explicitly delete voice_delivery_notes -> must NOT resurrect legacy GEMINI_LIVE_SYSTEM_INSTRUCTION
    r_clear = admin_client.post(
        "/api/settings/agent",
        json={"voice_delivery_notes": ""},
    )
    assert r_clear.status_code == 200
    assert settings.VOICE_DELIVERY_NOTES == ""
    assert settings.GEMINI_LIVE_SYSTEM_INSTRUCTION == ""
    assert settings.effective_voice_delivery_notes == ""


# ---------------------------------------------------------------------------
# 4. OpenAI Realtime Adapter, Voices, VAD, Mid-Session Lock, Factory
# ---------------------------------------------------------------------------

def test_openai_realtime_adapter_options_and_hot_reload_lock(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-openai-key")
    monkeypatch.setattr(settings, "VOICE_ENGINE_MODE", "openai_realtime")
    monkeypatch.setattr(settings, "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1")
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VOICE", "cedar")
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VAD_MODE", "semantic_vad")
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VAD_EAGERNESS", "high")

    adapter = VoiceEngineFactory.get_live_adapter()
    assert isinstance(adapter, OpenAIRealtimeAdapter)
    assert adapter.max_session_seconds == OPENAI_REALTIME_MAX_SESSION_SECONDS == 3300

    # Verify all 10 OpenAI Realtime voices are accepted
    assert set(OPENAI_REALTIME_VOICES) == {
        "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"
    }
    for v in OPENAI_REALTIME_VOICES:
        assert adapter.resolve_voice(v) == v

    assert set(OPENAI_REALTIME_MODELS) == {"gpt-realtime-2.1-mini", "gpt-realtime-2.1"}

    rm = adapter.create_realtime_model()
    assert rm.model == "gpt-realtime-2.1"
    assert rm._opts.voice == "cedar"
    assert rm._opts.modalities == ["audio"]
    assert rm._opts.max_session_duration == 3300.0
    assert rm._opts.turn_detection.type == "semantic_vad"
    assert rm._opts.turn_detection.eagerness == "high"

    # Switch VAD to server_vad
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VAD_MODE", "server_vad")
    rm_server = adapter.create_realtime_model()
    assert rm_server._opts.turn_detection.type == "server_vad"

    # Mid-session voice lock behavior
    fake_rt = MagicMock()
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VOICE", "marin")
    v1, updated1 = adapter.apply_hot_reload(fake_rt, has_emitted_audio=False)
    assert (v1, updated1) == ("marin", True)
    assert fake_rt.update_options.call_args.kwargs["voice"] == "marin"

    fake_rt.reset_mock()
    monkeypatch.setattr(settings, "OPENAI_REALTIME_VOICE", "sage")
    v2, updated2 = adapter.apply_hot_reload(fake_rt, has_emitted_audio=True)
    assert (v2, updated2) == ("sage", False)
    assert "voice" not in fake_rt.update_options.call_args.kwargs
    assert "turn_detection" in fake_rt.update_options.call_args.kwargs


# ---------------------------------------------------------------------------
# 5. Pricing & Telemetry (Cached Audio vs Cached Text + DB Persistence)
# ---------------------------------------------------------------------------

def test_openai_realtime_pricing_cached_audio_vs_text():
    # gpt-realtime-2.1: text $4/$24, audio $32/$64, cached_text $0.40, cached_audio $3.20 per 1M
    # input_tokens & audio_input_tokens are total inclusive of cached tokens
    res_full = calculate_cost_detailed(
        model_id="gpt-realtime-2.1",
        service_type="live_model",
        input_tokens=2_000_000,
        output_tokens=500_000,
        audio_input_tokens=1_250_000,
        audio_output_tokens=125_000,
        cached_text_tokens=1_000_000,
        cached_audio_tokens=1_000_000,
    )
    # (1M*$4 + 1M*$0.40) + 0.5M*$24 + (0.25M*$32 + 1M*$3.20) + 0.125M*$64 = 35.60
    assert res_full["cost_usd"] == pytest.approx(35.60, rel=1e-6)

    # Verify cached audio ($3.20/M) vs cached text ($0.40/M) are billed separately (not collapsed into one rate)
    only_cached_audio = calculate_cost_detailed(
        model_id="gpt-realtime-2.1",
        service_type="live_model",
        audio_input_tokens=1_000_000,
        cached_text_tokens=0,
        cached_audio_tokens=1_000_000,
    )
    only_cached_text = calculate_cost_detailed(
        model_id="gpt-realtime-2.1",
        service_type="live_model",
        input_tokens=1_000_000,
        cached_text_tokens=1_000_000,
        cached_audio_tokens=0,
    )
    assert only_cached_audio["cost_usd"] == pytest.approx(3.20, rel=1e-6)
    assert only_cached_text["cost_usd"] == pytest.approx(0.40, rel=1e-6)

    # gpt-realtime-2.1-mini: text $0.60/$2.40, audio $10/$20, cached_text $0.06, cached_audio $1.00 per 1M
    res_mini = calculate_cost_detailed(
        model_id="gpt-realtime-2.1-mini",
        service_type="live_model",
        input_tokens=2_000_000,
        output_tokens=1_000_000,
        audio_input_tokens=2_000_000,
        audio_output_tokens=1_000_000,
        cached_text_tokens=1_000_000,
        cached_audio_tokens=1_000_000,
    )
    # (1M*$0.60 + 1M*$0.06) + 1M*$2.40 + (1M*$10 + 1M*$1.00) + 1M*$20 = 34.06
    assert res_mini["cost_usd"] == pytest.approx(34.06, rel=1e-6)


@pytest.mark.anyio
async def test_record_usage_event_persists_openai_realtime_telemetry(tmp_path, monkeypatch):
    import app.core.database as db_mod

    db_file = tmp_path / "telemetry_test.db"
    monkeypatch.setattr(db_mod, "DB_PATH", str(db_file))
    db_mod.init_db_sync()

    await db_mod.record_usage_event(
        request_id="req-oai-rt-1",
        session_id="sess-oai-rt-1",
        user_id="user-1",
        channel="voice_live",
        capability="live_model",
        operation="live_tool_call",
        provider="openai",
        model_id="gpt-realtime-2.1-mini",
        input_tokens=500,
        output_tokens=120,
        cached_tokens=300,
        cached_text_tokens=100,
        cached_audio_tokens=200,
        audio_input_tokens=1000,
        audio_output_tokens=2000,
        usage_source="provider_exact",
        status="success",
    )

    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM api_usage_records WHERE request_id = 'req-oai-rt-1'").fetchone()
    conn.close()

    assert row is not None
    assert row["provider"] == "openai"
    assert row["model_id"] == "gpt-realtime-2.1-mini"
    assert row["capability"] == "live_model"
    assert row["operation"] == "live_tool_call"
    assert row["audio_input_tokens"] == 1000
    assert row["audio_output_tokens"] == 2000
    assert row["cached_tokens"] == 300
    assert row["cost_usd"] > 0


# ---------------------------------------------------------------------------
# 6. /api/admin/voice/test-live Endpoint Validation & Mocked Handshake
# ---------------------------------------------------------------------------

def test_admin_test_live_missing_key_returns_400_and_mocked_handshake_returns_wav(admin_client, isolated_env, monkeypatch):
    # Clear OpenAI key and test openai_realtime -> 400
    r_clear = admin_client.post("/api/settings", json={"settings": {"OPENAI_API_KEY": ""}})
    assert r_clear.status_code == 200
    r_fail = admin_client.post("/api/admin/voice/test-live", json={"engine": "openai_realtime"})
    assert r_fail.status_code == 400
    assert "OPENAI_API_KEY" in r_fail.json()["detail"]

    # Restore key and mock test_openai_realtime_stream to verify routing & payload shape
    r_restore = admin_client.post("/api/settings", json={"settings": {"OPENAI_API_KEY": "sk-mock-oai-key"}})
    assert r_restore.status_code == 200

    import app.api.discovery as discovery_api

    fake_wav_b64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

    async def fake_stream(**kwargs):
        assert kwargs["model"] == "gpt-realtime-2.1-mini"
        assert kwargs["voice_id"] == "marin"
        return {
            "status": "ok",
            "provider": "openai",
            "model": kwargs["model"],
            "voice_id": kwargs["voice_id"],
            "latency_ms": 123.4,
            "audio_base64": fake_wav_b64,
            "audio_mime_type": "audio/wav",
            "message": "OpenAI Realtime Live stream verified",
        }

    monkeypatch.setattr(discovery_api, "test_openai_realtime_stream", fake_stream)
    r_ok = admin_client.post(
        "/api/admin/voice/test-openai-realtime",
        json={"engine": "openai_realtime", "model": "gpt-realtime-2.1-mini", "voice_id": "marin"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["status"] == "ok"
    assert body["provider"] == "openai"
    assert body["audio_mime_type"] == "audio/wav"
    assert body["audio_base64"] == fake_wav_b64
