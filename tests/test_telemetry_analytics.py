"""Comprehensive tests for modality-aware pricing, telemetry capture, DB migration, and admin analytics."""

import asyncio
import csv
import io
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app.core.database as app_db
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.dependencies import AuthenticatedUser, get_capabilities_for_role
from app.auth.invitations import accept_invitation_transactional, create_invitation
from app.auth.models import User
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.core.pricing import (
    calculate_cost_detailed,
    extract_gemini_usage,
    extract_openai_usage,
)
from app.main import app


@pytest.fixture
def telemetry_env(tmp_path, monkeypatch):
    auth_file = tmp_path / "telemetry_auth.db"
    auth_url = f"sqlite:///{auth_file.as_posix()}"
    app_file = tmp_path / "telemetry_app.db"

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "8d" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)
    monkeypatch.setattr(app_db, "DB_PATH", str(app_file))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()

    engine = reset_auth_engine(auth_url)
    run_auth_migrations(db_url=auth_url)
    admin_pw = "Admin!Telemetry#2026"
    admin_id = bootstrap_initial_admin(engine, email="admin@tel.test", password=admin_pw, is_production=True)
    SessionFactory = get_session_factory()

    user_pw = "User!Telemetry#2026"
    with SessionFactory() as db:
        admin_obj = db.get(User, admin_id)
        actor = AuthenticatedUser(
            id=admin_obj.id,
            email=admin_obj.email,
            full_name=admin_obj.full_name,
            role="admin",
            is_active=True,
            token_version=admin_obj.token_version,
            jti="seed-jti",
            session_created_at=admin_obj.created_at,
            capabilities=get_capabilities_for_role("admin"),
        )
        _inv, raw_tok, _ = create_invitation(db, email="member@tel.test", assigned_role="user", invited_by_user=actor)
        member_dict, _, _ = accept_invitation_transactional(db, raw_token=raw_tok, full_name="Member One", password=user_pw)

    try:
        yield {
            "app_db_path": str(app_file),
            "admin_id": admin_id,
            "admin_email": "admin@tel.test",
            "admin_pw": admin_pw,
            "member_id": member_dict["id"],
            "member_email": "member@tel.test",
            "member_pw": user_pw,
        }
    finally:
        app_db._loop_connections.clear()


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert res.status_code == 200, res.text


def test_pricing_no_double_counting_cached_and_audio_tokens():
    """Cached tokens must be deducted from text input, and Gemini text vs audio tokens must be strictly disjoint."""
    gemini_meta = SimpleNamespace(
        prompt_token_count=120,
        candidates_token_count=90,
        cached_content_token_count=50,
        thoughts_token_count=20,
        prompt_tokens_details=[
            SimpleNamespace(modality="TEXT", token_count=80),
            SimpleNamespace(modality="AUDIO", token_count=40),
        ],
        response_tokens_details=[
            SimpleNamespace(modality="TEXT", token_count=30),
            SimpleNamespace(modality="AUDIO", token_count=60),
        ],
    )
    parsed = extract_gemini_usage(gemini_meta)
    assert parsed["has_usage"] is True
    assert parsed["input_tokens"] == 80
    assert parsed["audio_input_tokens"] == 40
    assert parsed["output_tokens"] == 30
    assert parsed["audio_output_tokens"] == 60
    assert parsed["cached_tokens"] == 50
    assert parsed["thinking_tokens"] == 20

    # When details list is absent, fallback subtracts audio_in from total prompt_token_count
    fallback_meta = SimpleNamespace(
        prompt_token_count=100,
        candidates_token_count=60,
        cached_content_token_count=25,
        thoughts_token_count=10,
        prompt_tokens_details=[SimpleNamespace(modality="AUDIO", token_count=40)],
        response_tokens_details=[SimpleNamespace(modality="AUDIO", token_count=20)],
    )
    fb = extract_gemini_usage(fallback_meta)
    assert fb["input_tokens"] == 60
    assert fb["audio_input_tokens"] == 40
    assert fb["output_tokens"] == 40
    assert fb["audio_output_tokens"] == 20

    # Cached token subtraction in calculate_cost_detailed:
    # gemini-2.5-flash text_in=$0.15/1M, cached=$0.0375/1M, text_out=$0.60/1M
    res = calculate_cost_detailed(
        model_id="gemini-2.5-flash",
        service_type="llm",
        provider="gemini",
        input_tokens=1_000_000,
        output_tokens=500_000,
        cached_tokens=400_000,
    )
    expected = (600_000 / 1_000_000) * 0.15 + (400_000 / 1_000_000) * 0.0375 + (500_000 / 1_000_000) * 0.60
    assert pytest.approx(expected, rel=1e-6) == res["cost_usd"]
    assert res["pricing_status"] == "estimated"


def test_pricing_catalog_modalities_and_honest_unpriced():
    """Verify pricing across Gemma 4, Gemini Live thinking, OpenRouter exact, TTS chars, Whisper, local free, and unpriced."""
    # 1. Gemma 4 text LLM
    gemma = calculate_cost_detailed(
        model_id="gemma-4-26b-a4b-it",
        service_type="llm",
        provider="gemini",
        input_tokens=500_000,
        output_tokens=200_000,
    )
    assert gemma["cost_usd"] > 0
    assert gemma["pricing_status"] == "estimated"

    # 2. Gemini 3.8 Live extended thinking (text + audio + thinking + cached)
    live = calculate_cost_detailed(
        model_id="gemini-3.8-live-extended-thinking",
        service_type="live_model",
        provider="gemini",
        input_tokens=100_000,
        output_tokens=50_000,
        cached_tokens=20_000,
        thinking_tokens=30_000,
        audio_input_tokens=200_000,
        audio_output_tokens=150_000,
    )
    assert live["cost_usd"] > 0
    assert live["pricing_status"] == "estimated"

    # 3. OpenRouter exact provider cost wins cleanly
    exact = calculate_cost_detailed(
        model_id="openai/gpt-4o-mini",
        service_type="llm",
        provider="openrouter",
        input_tokens=1000,
        output_tokens=500,
        provider_cost_usd=0.004321,
    )
    assert exact["cost_usd"] == pytest.approx(0.004321, rel=1e-6)
    assert exact["pricing_status"] == "exact"
    assert exact["is_estimated"] is False

    # 4. OpenAI tts-1 characters
    tts_chars = calculate_cost_detailed(
        model_id="tts-1",
        service_type="tts",
        provider="openai",
        character_count=1000,
    )
    assert tts_chars["unit_type"] == "characters"
    assert tts_chars["billable_units"] == 1000.0
    assert tts_chars["cost_usd"] == pytest.approx(0.015, rel=1e-6)

    # 5. Whisper STT audio seconds
    stt_sec = calculate_cost_detailed(
        model_id="whisper-1",
        service_type="stt",
        provider="openai",
        audio_duration_seconds=30.0,
    )
    assert stt_sec["unit_type"] == "audio_seconds"
    assert stt_sec["cost_usd"] == pytest.approx(0.003, rel=1e-6)

    # 6. Local offline embeddings free
    local_emb = calculate_cost_detailed(
        model_id="qwen3-embedding:0.6b",
        service_type="embedding",
        provider="local",
        input_tokens=5000,
    )
    assert local_emb["cost_usd"] == 0.0
    assert local_emb["pricing_status"] == "local_free"

    # 7. Unknown cloud model must honestly report unpriced ($0.0)
    unknown = calculate_cost_detailed(
        model_id="mystery-cloud-model-2099",
        service_type="llm",
        provider="openai",
        input_tokens=10_000,
        output_tokens=2_000,
    )
    assert unknown["cost_usd"] == 0.0
    assert unknown["pricing_status"] == "unpriced"


def test_realtime_thinking_hook_crash_safe_and_non_mutating():
    """Verify RealtimeSession thinking hook preserves thoughts_token_count via side-channel without mutating metrics."""
    from livekit.agents.metrics import RealtimeModelMetrics
    import app.worker.adapters as adapters

    class FakeSession:
        def __init__(self, resp_id: str):
            self._current_generation = SimpleNamespace(response_id=resp_id)
            self.called_with = []

        def _handle_usage_metadata(self, usage_metadata):
            self.called_with.append(usage_metadata)

    orig_available = adapters._GEMINI_REALTIME_AVAILABLE
    orig_installed = adapters._REALTIME_HOOK_INSTALLED
    orig_gr = adapters.google_realtime
    try:
        adapters.google_realtime = SimpleNamespace(RealtimeSession=FakeSession)
        adapters._GEMINI_REALTIME_AVAILABLE = True
        adapters._REALTIME_HOOK_INSTALLED = False

        adapters.install_realtime_thinking_hook()
        assert adapters._REALTIME_HOOK_INSTALLED is True

        sess = FakeSession("resp-xyz-123")
        sess._handle_usage_metadata(SimpleNamespace(thoughts_token_count=142))
        assert adapters.pop_realtime_thinking_tokens("resp-xyz-123") == 142
        assert adapters.pop_realtime_thinking_tokens("resp-xyz-123") == 0

        # Confirm missing/corrupt _current_generation cannot crash _handle_usage_metadata
        sess._current_generation = None
        sess._handle_usage_metadata(SimpleNamespace(thoughts_token_count="not-an-int"))

        # Confirm RealtimeModelMetrics has no thinking_tokens field and rejects arbitrary undeclared fields
        assert "thinking_tokens" not in RealtimeModelMetrics.model_fields
        m = RealtimeModelMetrics(
            request_id="req-1",
            timestamp=0.0,
            duration=0.5,
            ttft=0.1,
            cancelled=False,
            label="test",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            tokens_per_second=10.0,
            input_token_details={"text_tokens": 10, "audio_tokens": 0, "cached_tokens": 0, "image_tokens": 0},
            output_token_details={"text_tokens": 5, "audio_tokens": 0, "image_tokens": 0},
        )
        with pytest.raises((ValueError, AttributeError, TypeError)):
            setattr(m, "thinking_tokens_extra", 99)
    finally:
        adapters.google_realtime = orig_gr
        adapters._GEMINI_REALTIME_AVAILABLE = orig_available
        adapters._REALTIME_HOOK_INSTALLED = orig_installed
        adapters._REALTIME_THINKING_TOKENS.clear()


def test_migration_normalizes_timestamps_backfills_honestly_and_uses_index(tmp_path, monkeypatch):
    """Verify legacy migration converts space timestamps to ISO Z, marks unpriced/local_free honestly, and keeps index active."""
    legacy_db = tmp_path / "legacy_app.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.execute(
            """
            CREATE TABLE api_usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT,
                conversation_id TEXT,
                service_type TEXT,
                provider TEXT,
                model_id TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cached_tokens INTEGER DEFAULT 0,
                audio_input_tokens INTEGER DEFAULT 0,
                audio_output_tokens INTEGER DEFAULT 0,
                audio_duration_seconds REAL DEFAULT 0.0,
                character_count INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0.0,
                pricing_version TEXT,
                is_estimated INTEGER DEFAULT 1,
                status TEXT DEFAULT 'success',
                error_message TEXT,
                metadata_json TEXT,
                user_id TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO api_usage_records (request_id, conversation_id, service_type, provider, model_id, timestamp, input_tokens, output_tokens, cost_usd, status)
            VALUES ('r-local', 'c1', 'embedding', 'ollama', 'qwen3-embedding:0.6b', '2026-12-04 10:30:57', 250, 0, 0.0, 'success')
            """
        )
        conn.execute(
            """
            INSERT INTO api_usage_records (request_id, conversation_id, service_type, provider, model_id, timestamp, input_tokens, output_tokens, cost_usd, status)
            VALUES ('r-cloud-zero', 'c1', 'llm', 'google-gemini', 'gemini-3.8-unknown', '2026-12-04 11:00:00', 100, 50, 0.0, 'success')
            """
        )
        conn.commit()

    monkeypatch.setattr(app_db, "DB_PATH", str(legacy_db))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    with sqlite3.connect(legacy_db) as conn:
        conn.row_factory = sqlite3.Row
        rows = {
            r["request_id"]: dict(r)
            for r in conn.execute("SELECT * FROM api_usage_records").fetchall()
        }
        assert rows["r-local"]["timestamp"] == "2026-12-04T10:30:57Z"
        assert rows["r-local"]["provider"] == "local"
        assert rows["r-local"]["pricing_status"] == "local_free"

        assert rows["r-cloud-zero"]["timestamp"] == "2026-12-04T11:00:00Z"
        assert rows["r-cloud-zero"]["provider"] == "gemini"
        assert rows["r-cloud-zero"]["pricing_status"] == "unpriced"

        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM api_usage_records WHERE timestamp >= ?",
            ("2026-12-01T00:00:00Z",),
        ).fetchall()
        plan_text = " ".join(str(tuple(r)) for r in plan)
        assert "idx_api_usage_ts" in plan_text


def test_analytics_api_reconciliation_filtering_and_csv_sanitization(telemetry_env):
    """End-to-end test: write events across modalities, verify API reconciliation, RBAC, filters, events, and safe CSV."""
    uid = telemetry_env["member_id"]

    async def _seed_events():
        await app_db.record_usage_event(
            request_id="req-text-llm",
            session_id="sess-1",
            user_id=uid,
            channel="text",
            capability="llm",
            operation="rag_synthesis",
            provider="gemini",
            model_id="gemma-4-26b-a4b-it",
            input_tokens=4000,
            output_tokens=800,
            latency_ms=420.5,
        )
        await app_db.record_usage_event(
            request_id="req-live-turn",
            session_id="sess-2",
            user_id=uid,
            channel="voice_live",
            capability="live_model",
            operation="live_audio_turn",
            provider="gemini",
            model_id="gemini-3.8-live-extended-thinking",
            input_tokens=500,
            output_tokens=100,
            audio_input_tokens=1500,
            audio_output_tokens=2000,
            thinking_tokens=350,
            cached_tokens=100,
            latency_ms=610.0,
        )
        await app_db.record_usage_event(
            request_id="req-tts-preview",
            session_id=None,
            user_id=telemetry_env["admin_id"],
            channel="system",
            capability="tts",
            operation="voice_preview",
            provider="openai",
            model_id="tts-1",
            character_count=120,
            latency_ms=190.0,
        )
        await app_db.record_usage_event(
            request_id="=SUM(1+1)",
            session_id="+cmd|' /C calc'!A0",
            user_id=uid,
            channel="ingestion",
            capability="embedding",
            operation="kb_embed_ingest",
            provider="local",
            model_id="qwen3-embedding:0.6b",
            input_tokens=600,
            error_message="@HYPERLINK(\"http://evil\",\"click\")",
            status="success",
            latency_ms=45.0,
        )

    asyncio.run(_seed_events())

    # 1. Non-admin member cannot access analytics or CSV export
    with TestClient(app) as client:
        assert client.get("/api/admin/analytics/export").status_code in (401, 403)
        _login(client, telemetry_env["member_email"], telemetry_env["member_pw"])
        assert client.get("/api/admin/analytics").status_code == 403
        assert client.get("/api/admin/analytics/events").status_code == 403
        assert client.get("/api/admin/analytics/export").status_code == 403

    # 2. Admin query, reconciliation, filtering, pagination, and CSV export
    with TestClient(app) as client:
        _login(client, telemetry_env["admin_email"], telemetry_env["admin_pw"])

        res = client.get("/api/admin/analytics?range=30d")
        assert res.status_code == 200, res.text
        data = res.json()
        ov = data["overview"]

        assert ov["total_requests"] == 4
        assert ov["total_thinking_tokens"] == 350
        assert ov["total_cached_tokens"] == 100
        assert ov["total_audio_input_tokens"] == 1500
        assert ov["total_audio_output_tokens"] == 2000
        assert ov["total_characters"] == 120
        assert ov["local_free_requests"] == 1

        mod_sum = (
            ov["llm_cost_usd"]
            + ov["live_model_cost_usd"]
            + ov["stt_cost_usd"]
            + ov["tts_cost_usd"]
            + ov["embedding_cost_usd"]
            + ov["rerank_cost_usd"]
        )
        assert ov["total_cost_usd"] > 0
        assert pytest.approx(ov["total_cost_usd"], abs=1e-5) == mod_sum

        # User attribution resolved from auth DB
        emails = {u["user_email"] for u in ov["user_breakdown"]}
        assert telemetry_env["member_email"] in emails
        assert telemetry_env["admin_email"] in emails

        # Filter by capability=live_model
        live_only = client.get("/api/admin/analytics?range=30d&capability=live_model").json()["overview"]
        assert live_only["total_requests"] == 1
        assert live_only["total_cost_usd"] == pytest.approx(ov["live_model_cost_usd"], abs=1e-5)

        # Events pagination
        ev_res = client.get("/api/admin/analytics/events?range=30d&limit=2&offset=0")
        assert ev_res.status_code == 200
        ev_json = ev_res.json()
        assert ev_json["total"] == 4
        assert len(ev_json["items"]) == 2

        # CSV export + formula neutralization
        csv_res = client.get("/api/admin/analytics/export?range=30d")
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers.get("content-type", "")
        parsed_rows = list(csv.reader(io.StringIO(csv_res.text)))
        headers = parsed_rows[0]
        req_idx = headers.index("request_id")
        sess_idx = headers.index("session_id")
        err_idx = headers.index("error_message")
        flat_vals = {(r[req_idx], r[sess_idx], r[err_idx]) for r in parsed_rows[1:]}
        assert ("'=SUM(1+1)", "'+cmd|' /C calc'!A0", "'@HYPERLINK(\"http://evil\",\"click\")") in flat_vals


def test_rag_generate_answer_node_writes_reconciled_telemetry(telemetry_env, monkeypatch):
    """Simulate a text RAG synthesis turn in app.graph.nodes and confirm it lands in api_usage_records."""
    import app.graph.nodes as nodes

    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "LLM_CHAT_MODEL", "gpt-4o-mini")
    monkeypatch.setattr(settings, "OPENAI_CHAT_MODEL", "gpt-4o-mini")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-123")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.openai.com/v1")

    fake_ai_msg = SimpleNamespace(
        content="Here is the concise policy answer.",
        usage_metadata={"input_tokens": 320, "output_tokens": 64, "input_token_details": {"cache_read": 40}},
        response_metadata={},
    )
    fake_llm = SimpleNamespace(ainvoke=AsyncMock(return_value=fake_ai_msg))

    async def _run_turn():
        with patch.object(nodes, "ChatOpenAI", return_value=fake_llm):
            state = {
                "question": "What is the escalation SLA?",
                "raw_query": "What is the escalation SLA?",
                "user_id": telemetry_env["member_id"],
                "session_id": "rag-sess-e2e",
                "route": "rag",
                "needs_retrieval": True,
                "is_context_relevant": True,
                "retrieved_docs": [
                    {"id": "c1", "source_file": "sla.pdf", "text": "Escalate urgent incidents in 30 minutes."}
                ],
                "citations": [],
            }
            out = await nodes.generate_answer_node(
                state,
                config={"configurable": {"response_mode": "text"}},
            )
            assert "concise policy answer" in out["final_answer"]
            if app_db._BACKGROUND_TELEMETRY_TASKS:
                await asyncio.gather(*list(app_db._BACKGROUND_TELEMETRY_TASKS))

    asyncio.run(_run_turn())

    with TestClient(app) as client:
        _login(client, telemetry_env["admin_email"], telemetry_env["admin_pw"])
        res = client.get("/api/admin/analytics?range=30d&channel=text")
        assert res.status_code == 200
        ov = res.json()["overview"]
        assert ov["total_requests"] == 1
        assert ov["llm_cost_usd"] > 0
        assert ov["total_input_tokens"] == 320
        assert ov["total_output_tokens"] == 64
        assert ov["total_cached_tokens"] == 40
