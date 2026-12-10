"""Comprehensive test suite for Per-User Spend (USD) & Token Quotas, Attribution Fixes & Safety Guards."""

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
from app.auth.models import AuthAuditLog, User, UserQuota
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.core import database as core_db
from app.core.pricing import calculate_cost_detailed
from app.core.quotas import (
    _active_text_streams,
    ensure_utc,
    evaluate_user_quota,
    get_period_key_and_bounds,
    invalidate_quota_cache,
)
from app.main import app


def _login_client(client: TestClient, email: str, password: str) -> Dict[str, Any]:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert res.status_code == 200, res.text
    csrf = res.cookies.get("voicerag_csrf", "")
    client.headers.update({"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:3000"})
    return res.json()


def _create_and_redeem_user(
    client: TestClient,
    admin_creds: Tuple[str, str],
    email: str,
    password: str = "User!QuotaTest#2026",
    role: str = "user",
    initial_quota: Dict[str, Any] | None = None,
) -> Tuple[str, Dict[str, str]]:
    _login_client(client, admin_creds[0], admin_creds[1])
    inv_payload: Dict[str, Any] = {"email": email, "assigned_role": role}
    if role == "admin":
        inv_payload["confirm_password"] = admin_creds[1]
    if initial_quota is not None:
        inv_payload["initial_quota"] = initial_quota

    res = client.post("/api/admin/invitations", json=inv_payload)
    assert res.status_code == 201, res.text
    token = res.json()["invite_url"].split("#token=", 1)[1]

    # Redeem in separate anonymous client
    anon = TestClient(app)
    try:
        red = anon.post(
            "/api/auth/accept-invite",
            json={"token": token, "full_name": email.split("@")[0], "password": password},
            headers={"Origin": "http://127.0.0.1:3000"},
        )
        assert red.status_code == 201, red.text
        user_id = red.json()["user"]["id"]
        csrf = red.cookies.get("voicerag_csrf", "")
        cookies = dict(red.cookies)
        return user_id, {"csrf": csrf, "access": cookies.get("voicerag_session", "")}
    finally:
        anon.close()


def _seed_usage_row(
    db_path: str,
    *,
    user_id: str | None,
    timestamp: str,
    cost_usd: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
    thinking_tokens: int = 0,
    audio_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    pricing_status: str = "exact",
    status: str = "success",
    provider: str = "openai",
    model_id: str = "gpt-4o-mini",
) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO api_usage_records (
                request_id, conversation_id, session_id, service_type, channel, capability, operation,
                provider, model_id, timestamp, input_tokens, output_tokens, cached_tokens, thinking_tokens,
                audio_input_tokens, audio_output_tokens, audio_duration_seconds, character_count,
                billable_units, unit_type, cost_usd, pricing_version, pricing_status, usage_source,
                is_estimated, latency_ms, status, error_message, metadata_json, user_id
            ) VALUES (?, 's1', 's1', 'llm', 'text', 'llm', 'rag_synthesis', ?, ?, ?, ?, ?, 0, ?, ?, ?, 0.0, 0,
                      0.0, 'tokens', ?, '2026-04-v2', ?, 'provider_exact', 0, 12.0, ?, NULL, '{}', ?)
            """,
            (
                f"req-{datetime.now(timezone.utc).timestamp()}-{input_tokens}-{cost_usd}",
                provider,
                model_id,
                timestamp,
                input_tokens,
                output_tokens,
                thinking_tokens,
                audio_input_tokens,
                audio_output_tokens,
                cost_usd,
                pricing_status,
                status,
                user_id,
            ),
        )
        con.commit()
    finally:
        con.close()


@pytest.fixture
def quota_env(tmp_path, monkeypatch):
    auth_db_file = tmp_path / "quota_auth.db"
    auth_db_url = f"sqlite:///{auth_db_file.as_posix()}"
    app_db_file = tmp_path / "quota_app.db"

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_db_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "ab" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MODE", "monthly")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MAX_SPEND_USD", "")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MAX_TOKENS", "")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_ENFORCEMENT", "hard_block")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_WARNING_PCT", 80)
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_COUNT_LOCAL_TOKENS", False)
    monkeypatch.setattr(settings, "VOICE_QUOTA_MIN_BUFFER_USD", 0.02)
    monkeypatch.setattr(settings, "TEXT_QUOTA_MAX_CONCURRENT_STREAMS", 2)

    # Isolate app.db connections cleanly
    old_db_path = core_db.DB_PATH
    for _loop, (conn, _lock) in list(core_db._loop_connections.items()):
        try:
            conn.stop()
        except Exception:
            pass
    core_db._loop_connections.clear()
    core_db._loop_init_locks.clear()
    monkeypatch.setattr(core_db, "DB_PATH", str(app_db_file))
    core_db.init_db_sync()

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()
    invalidate_quota_cache()
    _active_text_streams.clear()

    engine = reset_auth_engine(auth_db_url)
    run_auth_migrations(db_url=auth_db_url)
    admin_email = "admin@quotas.test"
    admin_pw = "Admin!Quotas#2026"
    bootstrap_initial_admin(engine, email=admin_email, password=admin_pw, is_production=True)

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "admin_email": admin_email,
            "admin_pw": admin_pw,
            "auth_db_file": auth_db_file,
            "app_db_file": app_db_file,
            "session_factory": get_session_factory(),
        }
    finally:
        invalidate_quota_cache()
        _active_text_streams.clear()
        client.close()
        for _loop, (conn, _lock) in list(core_db._loop_connections.items()):
            try:
                conn.stop()
            except Exception:
                pass
        core_db._loop_connections.clear()
        monkeypatch.setattr(core_db, "DB_PATH", old_db_path)
        engine.dispose()


def test_estimated_pricing_for_newly_added_models():
    """Newly added gemini-4-* and gemini-omni-* entries MUST emit pricing_status='estimated'."""
    for model_id in (
        "gemini-4-argon",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-4-neon",
        "gemini-omni-1.2-flash",
        "gemini-omni-flash-preview",
    ):
        res = calculate_cost_detailed(
            model_id=model_id,
            service_type="llm",
            provider="gemini",
            input_tokens=1000,
            output_tokens=500,
            usage_source="provider_exact",
        )
        assert res["cost_usd"] > 0.0
        assert res["is_estimated"] is True
        assert res["pricing_status"] == "estimated"


def test_datetime_normalization_and_boundary_timestamps(quota_env):
    """Naive SQLite period_reset_at and mixed space/'T'/+00:00 timestamps compare cleanly."""
    # 1. Naive SQLite datetime compared against tz-aware calendar start
    naive_reset = datetime(2026, 12, 8, 12, 0, 0)  # no tzinfo
    now_ref = datetime(2026, 12, 8, 15, 0, 0, tzinfo=timezone.utc)
    pk, start_dt, end_dt = get_period_key_and_bounds("daily", now=now_ref, period_reset_at=naive_reset)
    assert pk == "2026-12-08"
    assert start_dt == ensure_utc(naive_reset)
    assert start_dt.tzinfo == timezone.utc
    assert end_dt == datetime(2026, 12, 9, 0, 0, 0, tzinfo=timezone.utc)

    # 2. Boundary timestamp formats in api_usage_records on day boundary
    client = quota_env["client"]
    uid, _ = _create_and_redeem_user(
        client,
        (quota_env["admin_email"], quota_env["admin_pw"]),
        "boundary@quotas.test",
        initial_quota={
            "quota_mode": "daily",
            "max_spend_usd": 10.0,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": False,
            "is_paused": False,
        },
    )
    app_db = str(quota_env["app_db_file"])
    # Before 2026-12-08 midnight -> must NOT count for 2026-12-08 daily window
    _seed_usage_row(app_db, user_id=uid, timestamp="2026-12-07T23:59:59Z", cost_usd=4.0, input_tokens=100)
    # Mixed space, Z, and +00:00 formats on or after 2026-12-08T00:00:00Z -> MUST count
    _seed_usage_row(app_db, user_id=uid, timestamp="2026-12-08 00:00:00", cost_usd=1.25, input_tokens=200)
    _seed_usage_row(app_db, user_id=uid, timestamp="2026-12-08T00:00:01Z", cost_usd=0.75, input_tokens=300)
    _seed_usage_row(app_db, user_id=uid, timestamp="2026-12-08T01:00:00+00:00", cost_usd=0.50, input_tokens=500)

    ev = asyncio.run(evaluate_user_quota(uid, fresh=True, now=now_ref))
    assert ev["used_spend_usd"] == pytest.approx(2.50, rel=1e-6)
    assert ev["used_tokens"] == 1000


def test_quota_modes_topup_reset_mode_change_and_local_tokens(quota_env):
    """Verify lifetime vs monthly top-ups, stale bonus clearing on mode change, non-destructive reset, and local tokens."""
    client = quota_env["client"]
    admin_creds = (quota_env["admin_email"], quota_env["admin_pw"])
    uid, _ = _create_and_redeem_user(client, admin_creds, "modes@quotas.test")
    app_db = str(quota_env["app_db_file"])
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Seed cloud + local_free + quota_blocked rows
    _seed_usage_row(
        app_db,
        user_id=uid,
        timestamp=now_iso,
        cost_usd=0.60,
        input_tokens=400,
        output_tokens=200,
        thinking_tokens=100,
        audio_input_tokens=200,
        audio_output_tokens=100,
        pricing_status="exact",
    )
    _seed_usage_row(
        app_db,
        user_id=uid,
        timestamp=now_iso,
        cost_usd=0.0,
        input_tokens=5000,
        pricing_status="local_free",
        provider="local",
        model_id="qwen3.5:4b",
    )
    _seed_usage_row(
        app_db,
        user_id=uid,
        timestamp=now_iso,
        cost_usd=99.0,
        input_tokens=99999,
        status="quota_blocked",
    )

    _login_client(client, admin_creds[0], admin_creds[1])

    # 1. Assign monthly quota $1.00 USD / 2000 tokens (local excluded)
    r = client.put(
        f"/api/admin/users/{uid}/quota",
        json={
            "quota_mode": "monthly",
            "max_spend_usd": 1.0,
            "max_tokens": 2000,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 50,
            "count_local_tokens": False,
            "is_paused": False,
        },
    )
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["used_spend_usd"] == pytest.approx(0.60, rel=1e-5)
    assert q["used_tokens"] == 1000  # 400+200+100+200+100 (excludes local_free 5000 & quota_blocked)
    assert q["status"] == "warning"  # 60% >= 50%

    # 2. Enable count_local_tokens=True -> 1000 + 5000 = 6000 > 2000 -> blocked!
    r2 = client.put(
        f"/api/admin/users/{uid}/quota",
        json={
            "quota_mode": "monthly",
            "max_spend_usd": 1.0,
            "max_tokens": 2000,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": True,
            "is_paused": False,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["used_tokens"] == 6000
    assert r2.json()["status"] == "blocked"
    assert r2.json()["allowed"] is False

    # 3. Apply Top-Up +$2.00 +5000 tokens scoped to current month
    tu = client.post(
        f"/api/admin/users/{uid}/quota/topup",
        json={"add_spend_usd": 2.0, "add_tokens": 5000},
    )
    assert tu.status_code == 200, tu.text
    tq = tu.json()
    assert tq["effective_max_spend_usd"] == pytest.approx(3.0, rel=1e-5)
    assert tq["effective_max_tokens"] == 7000
    assert tq["allowed"] is True

    # Verify recurring bonus expires automatically in future calendar month
    next_month = datetime.now(timezone.utc).replace(day=28) + timedelta(days=5)
    ev_future = asyncio.run(evaluate_user_quota(uid, fresh=True, now=next_month))
    assert ev_future["bonus_spend_usd"] == 0.0
    assert ev_future["bonus_tokens"] == 0
    assert ev_future["effective_max_spend_usd"] == pytest.approx(1.0, rel=1e-5)

    # 4. Change quota_mode monthly -> lifetime => stale bonus MUST clear automatically!
    r_switch = client.put(
        f"/api/admin/users/{uid}/quota",
        json={
            "quota_mode": "lifetime",
            "max_spend_usd": 5.0,
            "max_tokens": 10000,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": False,
            "is_paused": False,
        },
    )
    assert r_switch.status_code == 200
    sw = r_switch.json()
    assert sw["bonus_cleared"] is True
    assert sw["bonus_spend_usd"] == 0.0
    assert sw["bonus_tokens"] == 0
    assert sw["effective_max_spend_usd"] == pytest.approx(5.0, rel=1e-5)

    # Lifetime top-up persists cleanly
    tu_life = client.post(
        f"/api/admin/users/{uid}/quota/topup",
        json={"add_spend_usd": 3.0, "add_tokens": 0},
    )
    assert tu_life.status_code == 200
    assert tu_life.json()["effective_max_spend_usd"] == pytest.approx(8.0, rel=1e-5)
    ev_life_future = asyncio.run(evaluate_user_quota(uid, fresh=True, now=next_month))
    assert ev_life_future["bonus_spend_usd"] == pytest.approx(3.0, rel=1e-5)

    # 5. Non-destructive Reset: advances period_reset_at so usage -> 0, while api_usage_records remain intact!
    rst = client.post(f"/api/admin/users/{uid}/quota/reset", json={"clear_bonus": False})
    assert rst.status_code == 200
    assert rst.json()["used_spend_usd"] == 0.0
    assert rst.json()["used_tokens"] == 0
    con = sqlite3.connect(app_db)
    cnt = con.execute("SELECT COUNT(*) FROM api_usage_records WHERE user_id = ?", (uid,)).fetchone()[0]
    con.close()
    assert cnt == 3


def test_global_invite_defaults_scoped_to_non_admin_only(quota_env, monkeypatch):
    """DEFAULT_QUOTA_* auto-snapshots into user invites only; admin invites default to Unlimited."""
    client = quota_env["client"]
    admin_creds = (quota_env["admin_email"], quota_env["admin_pw"])
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MODE", "weekly")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MAX_SPEND_USD", "4.50")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_MAX_TOKENS", "120000")
    monkeypatch.setattr(settings, "DEFAULT_QUOTA_ENFORCEMENT", "soft_warn")

    std_uid, _ = _create_and_redeem_user(client, admin_creds, "std_default@quotas.test", role="user")
    adm_uid, _ = _create_and_redeem_user(client, admin_creds, "adm_default@quotas.test", role="admin")

    ev_std = asyncio.run(evaluate_user_quota(std_uid, fresh=True))
    assert ev_std["has_quota_row"] is True
    assert ev_std["quota_mode"] == "weekly"
    assert ev_std["max_spend_usd"] == pytest.approx(4.50, rel=1e-5)
    assert ev_std["max_tokens"] == 120000
    assert ev_std["enforcement_mode"] == "soft_warn"

    ev_adm = asyncio.run(evaluate_user_quota(adm_uid, fresh=True))
    assert ev_adm["has_quota_row"] is False
    assert ev_adm["status"] == "unlimited"


def test_checkpoints_voice_buffer_concurrency_and_no_admin_lockout(quota_env, monkeypatch):
    """Verify Checkpoint 1/2/3, voice min buffer ($0.02), text stream concurrency guard, and admin access."""
    client = quota_env["client"]
    admin_creds = (quota_env["admin_email"], quota_env["admin_pw"])
    app_db = str(quota_env["app_db_file"])
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    uid, user_tok = _create_and_redeem_user(
        client,
        admin_creds,
        "enforced@quotas.test",
        initial_quota={
            "quota_mode": "monthly",
            "max_spend_usd": 1.00,
            "max_tokens": 50000,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": False,
            "is_paused": False,
        },
    )

    # Keep voice enabled with cloud provider & valid test LiveKit keys
    monkeypatch.setattr(settings, "VOICE_MODE", "standard")
    monkeypatch.setattr(settings, "VOICE_ENGINE_MODE", "modular_tts")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "devkey")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "secretsecretsecretsecretsecret12")
    monkeypatch.setattr(settings, "STT_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-fake")

    # Remaining spend = $0.015 (< $0.02 VOICE_QUOTA_MIN_BUFFER_USD) -> token blocked (429), text STILL allowed!
    _seed_usage_row(app_db, user_id=uid, timestamp=now_iso, cost_usd=0.985, input_tokens=100)

    uclient = TestClient(app)
    try:
        _login_client(uclient, "enforced@quotas.test", "User!QuotaTest#2026")
        tok_blocked = uclient.get("/api/token?room=r1&session_id=s1")
        assert tok_blocked.status_code == 429, tok_blocked.text
        assert tok_blocked.json()["detail"]["code"] == "quota_insufficient_voice_buffer"

        # Seed $0.015 more => total $1.00 => Checkpoint 1 (/api/chat) & Offline RAG blocked (429)
        _seed_usage_row(app_db, user_id=uid, timestamp=now_iso, cost_usd=0.015, input_tokens=100)
        invalidate_quota_cache(uid)

        with patch("app.api.chat.graph.ainvoke", new_callable=AsyncMock) as mock_graph:
            chat_res = uclient.post("/api/chat", json={"session_id": "s1", "message": "hi", "stream": False})
            assert chat_res.status_code == 429
            assert chat_res.json()["detail"]["code"] == "quota_exceeded"
            mock_graph.assert_not_awaited()

        off_res = uclient.post("/api/offline-rag/chat", json={"query": "hello"})
        assert off_res.status_code == 429

        # User can ALWAYS still read their own /api/quota/me and /api/auth/me!
        assert uclient.get("/api/quota/me").status_code == 200
        assert uclient.get("/api/auth/me").status_code == 200

        # Checkpoint 3 internal-quota/check RPC reports blocked accurately
        rpc = client.post(
            "/api/internal-quota/check",
            json={"user_id": uid, "channel": "voice_live"},
            headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
        )
        assert rpc.status_code == 200
        assert rpc.json()["evaluation"]["status"] == "blocked"
        assert rpc.json()["evaluation"]["allowed"] is False
    finally:
        uclient.close()

    # Admin self-pause / quota block MUST NOT lock out /api/admin/* or /api/auth/me
    _login_client(client, admin_creds[0], admin_creds[1])
    adm_me = client.get("/api/auth/me").json()
    adm_id = adm_me["id"]
    p_res = client.put(
        f"/api/admin/users/{adm_id}/quota",
        json={
            "quota_mode": "daily",
            "max_spend_usd": 0.0,
            "max_tokens": 0,
            "enforcement_mode": "hard_block",
            "warning_threshold_pct": 80,
            "count_local_tokens": False,
            "is_paused": True,
        },
    )
    assert p_res.status_code == 200
    assert client.get("/api/admin/users").status_code == 200
    assert client.get("/api/quota/me").json()["status"] == "paused"

    # Parallel stream concurrency guard test (max 2 concurrent streams for hard_block quota user)
    _seed_usage_row(app_db, user_id=uid, timestamp=now_iso, cost_usd=0.0, input_tokens=0)  # no-op
    # Top-up uid so spend/tokens are allowed again
    client.post(f"/api/admin/users/{uid}/quota/topup", json={"add_spend_usd": 5.0, "add_tokens": 50000})

    async def _test_parallel_guard():
        from fastapi import HTTPException
        from app.core.quotas import acquire_text_stream_slot, release_text_stream_slot

        ev = await evaluate_user_quota(uid, fresh=True)
        assert ev["allowed"] is True
        s1 = await acquire_text_stream_slot(uid, ev)
        s2 = await acquire_text_stream_slot(uid, ev)
        assert s1 and s2
        with pytest.raises(HTTPException) as exc_info:
            await acquire_text_stream_slot(uid, ev)
        assert exc_info.value.status_code == 429
        assert exc_info.value.detail["code"] == "quota_concurrency_limit"
        await release_text_stream_slot(uid, s2)
        await release_text_stream_slot(uid, s1)
        # Slot freed -> succeeds again
        s3 = await acquire_text_stream_slot(uid, ev)
        await release_text_stream_slot(uid, s3)

    asyncio.run(_test_parallel_guard())


def test_internal_search_propagates_user_id_telemetry(quota_env):
    """POST /api/internal-search sets telemetry context user_id/session_id/channel."""
    client = quota_env["client"]
    captured_ctx: Dict[str, Any] = {}

    async def _fake_search_qdrant(*args, **kwargs):
        captured_ctx.update(core_db.get_telemetry_context())
        captured_ctx["kw_user_id"] = kwargs.get("user_id")
        return [{"id": "c1", "text": "policy", "score": 0.9, "source_file": "doc.pdf"}], 0.9

    with patch("app.main.get_qdrant_client", return_value=object()), patch(
        "app.main.search_qdrant", side_effect=_fake_search_qdrant
    ):
        res = client.post(
            "/api/internal-search",
            json={
                "query": "SLA",
                "top_k": 3,
                "user_role": "user",
                "user_id": "u-worker-123",
                "session_id": "sess-99",
                "channel": "voice_live",
            },
            headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
        )
    assert res.status_code == 200
    assert captured_ctx["user_id"] == "u-worker-123"
    assert captured_ctx["session_id"] == "sess-99"
    assert captured_ctx["channel"] == "voice_live"
    assert captured_ctx["kw_user_id"] == "u-worker-123"
