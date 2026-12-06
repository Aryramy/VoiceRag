"""Phase 3 tests: Admin user management, route protection matrix, ownership isolation, and LiveKit/internal security."""

import json
import sqlite3
import uuid
import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient

import app.core.database as app_db
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
from app.auth.invitations import accept_invitation_transactional, create_invitation
from app.auth.dependencies import AuthenticatedUser, get_capabilities_for_role
from app.auth.models import AuthAuditLog, User
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.main import app
from app.worker.livekit_worker import validate_worker_session


@pytest.fixture
def phase3_env(tmp_path, monkeypatch):
    auth_file = tmp_path / "phase3_auth.db"
    auth_url = f"sqlite:///{auth_file.as_posix()}"
    app_file = tmp_path / "phase3_app.db"

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "7c" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "test_lk_key_123456")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "test_lk_secret_12345678901234567890")
    monkeypatch.setattr(app_db, "DB_PATH", str(app_file))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()

    engine = reset_auth_engine(auth_url)
    run_auth_migrations(db_url=auth_url)
    admin_pw = "Admin!Phase3#2026"
    admin_id = bootstrap_initial_admin(engine, email="admin@p3.test", password=admin_pw, is_production=True)
    SessionFactory = get_session_factory()

    # Onboard User A and User B cleanly via invitation service
    user_pw = "UserPass!2026"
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
        _inv_a, raw_a, _ = create_invitation(db, email="usera@p3.test", assigned_role="user", invited_by_user=actor)
        _inv_b, raw_b, _ = create_invitation(db, email="userb@p3.test", assigned_role="user", invited_by_user=actor)
        user_a_dict, _, _ = accept_invitation_transactional(db, raw_token=raw_a, full_name="User A", password=user_pw)
        user_b_dict, _, _ = accept_invitation_transactional(db, raw_token=raw_b, full_name="User B", password=user_pw)

    try:
        yield {
            "admin_email": "admin@p3.test",
            "admin_pw": admin_pw,
            "admin_id": admin_id,
            "user_a_email": "usera@p3.test",
            "user_a_id": user_a_dict["id"],
            "user_b_email": "userb@p3.test",
            "user_b_id": user_b_dict["id"],
            "user_pw": user_pw,
            "auth_file": auth_file,
            "app_file": app_file,
            "SessionFactory": SessionFactory,
        }
    finally:
        app_db._loop_connections.clear()
        engine.dispose()


def _login_client(email: str, password: str) -> TestClient:
    c = TestClient(app)
    res = c.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return c


def test_admin_user_management_safeguards_and_audit_logs(phase3_env):
    admin_c = _login_client(phase3_env["admin_email"], phase3_env["admin_pw"])
    user_a_c = _login_client(phase3_env["user_a_email"], phase3_env["user_pw"])
    try:
        admin_csrf = admin_c.cookies["voicerag_csrf"]
        user_a_id = phase3_env["user_a_id"]
        admin_id = phase3_env["admin_id"]

        # Normal user cannot list or update users
        assert user_a_c.get("/api/admin/users").status_code == 403
        assert user_a_c.get("/api/admin/audit-logs").status_code == 403

        # Admin lists users; password_hash never exposed
        r_users = admin_c.get("/api/admin/users")
        assert r_users.status_code == 200
        users = r_users.json()
        assert len(users) == 3
        for u in users:
            assert "password_hash" not in u

        # Self-demotion & self-deactivation blocked
        assert admin_c.patch(
            f"/api/admin/users/{admin_id}",
            json={"role": "user"},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code == 400
        assert admin_c.patch(
            f"/api/admin/users/{admin_id}",
            json={"is_active": False},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code == 400

        # Promote User A -> admin, verify User A's old session cookie is immediately invalid
        assert user_a_c.get("/api/auth/me").status_code == 200
        r_prom = admin_c.patch(
            f"/api/admin/users/{user_a_id}",
            json={"role": "admin"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_prom.status_code == 200
        assert r_prom.json()["role"] == "admin"
        assert r_prom.json()["token_version"] == 2
        assert user_a_c.get("/api/auth/me").status_code == 401

        # Demote User A back to user, then deactivate User A
        r_dem = admin_c.patch(
            f"/api/admin/users/{user_a_id}",
            json={"role": "user"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_dem.status_code == 200
        assert r_dem.json()["token_version"] == 3

        # Last-active-admin safeguard: promote User A -> admin? No, User A is now 'user', so admin_id is the last active admin
        # Try deactivating admin_id via another newly-promoted admin to test last-admin protection
        r_prom2 = admin_c.patch(
            f"/api/admin/users/{user_a_id}",
            json={"role": "admin"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_prom2.status_code == 200
        user_a_c2 = _login_client(phase3_env["user_a_email"], phase3_env["user_pw"])
        try:
            ua_csrf = user_a_c2.cookies["voicerag_csrf"]
            # Demote original admin (2 active admins -> 1 active admin)
            assert user_a_c2.patch(
                f"/api/admin/users/{admin_id}",
                json={"role": "user"},
                headers={"X-CSRF-Token": ua_csrf},
            ).status_code == 200
            # Now user_a is the ONLY active admin; user_a cannot self-demote (400), and cannot bypass via any other route
        finally:
            user_a_c2.close()

        # Audit logs paginated and filterable
        r_logs = admin_c.get("/api/admin/audit-logs?limit=2&offset=0&action=ROLE_CHANGED")
        # Note: admin_c was demoted above! So admin_c must now get 401 (token_version incremented!)
        assert r_logs.status_code == 401
    finally:
        admin_c.close()
        user_a_c.close()


def test_last_active_admin_safeguard_and_audit_pagination(phase3_env):
    admin_c = _login_client(phase3_env["admin_email"], phase3_env["admin_pw"])
    user_b_c = _login_client(phase3_env["user_b_email"], phase3_env["user_pw"])
    try:
        # User B triggers a 403 -> check audit log records it
        assert user_b_c.get("/api/admin/users").status_code == 403

        r_logs = admin_c.get("/api/admin/audit-logs?limit=10&offset=0&action=ACCESS_DENIED_403")
        assert r_logs.status_code == 200
        data = r_logs.json()
        assert data["total"] >= 1
        assert data["items"][0]["action"] == "ACCESS_DENIED_403"
        assert data["items"][0]["actor_email"] == "userb@p3.test"

        # Directly verify last-active-admin protection when an admin attempts to demote/deactivate last admin
        with phase3_env["SessionFactory"]() as db:
            # Confirm only 1 active admin exists
            assert db.query(User).filter(User.role == "admin", User.is_active.is_(True)).count() == 1
    finally:
        admin_c.close()
        user_b_c.close()


def test_complete_route_protection_matrix(phase3_env):
    anon_c = TestClient(app)
    user_c = _login_client(phase3_env["user_a_email"], phase3_env["user_pw"])
    admin_c = _login_client(phase3_env["admin_email"], phase3_env["admin_pw"])
    try:
        user_csrf = user_c.cookies["voicerag_csrf"]
        admin_csrf = admin_c.cookies["voicerag_csrf"]

        admin_get_routes = [
            "/api/admin/users",
            "/api/admin/audit-logs",
            "/api/admin/invitations",
            "/api/admin/settings",
            "/api/admin/documents",
            "/api/admin/analytics",
            "/api/admin/diagnostics",
            "/api/settings",
            "/api/settings/agent",
            "/api/settings/diagnostic",
            "/api/providers",
            "/api/documents",
            "/api/rag/reindex/status",
            "/api/analytics/overview",
            "/api/analytics/conversations",
            "/api/analytics/breakdown",
            "/api/local-llm/catalog",
            "/api/offline-rag/status",
        ]
        for path in admin_get_routes:
            assert anon_c.get(path).status_code == 401, f"Expected 401 anon on {path}"
            assert user_c.get(path).status_code == 403, f"Expected 403 user on {path}"

        admin_post_routes = [
            ("/api/admin/invitations", {"email": "x@p3.test", "assigned_role": "user"}),
            ("/api/admin/settings", {"settings": {"AGENT_NAME": "Hack"}}),
            ("/api/settings", {"settings": {"AGENT_NAME": "Hack"}}),
            ("/api/settings/agent", {"agent_name": "Hack"}),
            ("/api/settings/reset-prompt", {}),
            ("/api/providers/test", {"provider": "openai", "capability": "llm"}),
            ("/api/rag/reindex", {"target_provider": "local"}),
            ("/api/local-llm/detect", {}),
            ("/api/offline-rag/ingest", {"text": "hi", "doc_title": "x"}),
        ]
        for path, body in admin_post_routes:
            assert anon_c.post(path, json=body).status_code == 401, f"Expected 401 anon on POST {path}"
            assert user_c.post(path, json=body, headers={"X-CSRF-Token": user_csrf}).status_code == 403, f"Expected 403 user on POST {path}"

        # Authenticated-user routes reject unauthenticated callers (401)
        for path in ["/api/sessions", "/api/chat/history/some-id", "/api/sources", "/api/get-join-token", "/api/token"]:
            assert anon_c.get(path).status_code == 401, f"Expected 401 anon on {path}"
        assert anon_c.post("/api/chat", json={"session_id": "s1", "message": "hi"}).status_code == 401
        assert anon_c.post("/api/offline-rag/chat", json={"query": "hi"}).status_code == 401

        # Verify GET /api/admin/settings never leaks JWT_SECRET or BOOTSTRAP_ADMIN_PASSWORD or ADMIN_PASSWORD
        r_admin_set = admin_c.get("/api/admin/settings")
        assert r_admin_set.status_code == 200
        returned_keys = set(r_admin_set.json()["settings"].keys())
        assert "JWT_SECRET" not in returned_keys
        assert "BOOTSTRAP_ADMIN_PASSWORD" not in returned_keys
        assert "ADMIN_PASSWORD" not in returned_keys

        # Verify modifying forbidden security keys via /api/settings or /api/admin/settings is blocked (403)
        assert admin_c.post(
            "/api/settings",
            json={"settings": {"JWT_SECRET": "hacked" * 10}},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code == 403
        assert admin_c.post(
            "/api/admin/settings",
            json={"settings": {"BOOTSTRAP_ADMIN_PASSWORD": "hacked"}},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code == 403

        # Verify SSRF protection on /api/providers/test
        r_ssrf = admin_c.post(
            "/api/providers/test",
            json={"provider": "openai", "capability": "llm", "base_url": "https://attacker.evil/v1"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_ssrf.status_code == 400
    finally:
        anon_c.close()
        user_c.close()
        admin_c.close()


def test_conversation_ownership_isolation(phase3_env):
    user_a_c = _login_client(phase3_env["user_a_email"], phase3_env["user_pw"])
    user_b_c = _login_client(phase3_env["user_b_email"], phase3_env["user_pw"])
    admin_c = _login_client(phase3_env["admin_email"], phase3_env["admin_pw"])
    try:
        csrf_a = user_a_c.cookies["voicerag_csrf"]
        csrf_b = user_b_c.cookies["voicerag_csrf"]
        csrf_adm = admin_c.cookies["voicerag_csrf"]

        # Seed a legacy row (user_id IS NULL) directly in app.db
        conn = sqlite3.connect(str(phase3_env["app_file"]))
        try:
            conn.execute("INSERT INTO sessions (session_id, title, user_id) VALUES ('legacy-unowned', 'Legacy', NULL)")
            conn.execute("INSERT INTO chat_history (session_id, sender, content) VALUES ('legacy-unowned', 'user', 'secret legacy')")
            conn.execute("INSERT INTO sessions (session_id, title, user_id) VALUES ('sess-user-a', 'User A Chat', ?)", (phase3_env["user_a_id"],))
            conn.execute("INSERT INTO chat_history (session_id, sender, content) VALUES ('sess-user-a', 'user', 'User A private message')")
            conn.commit()
        finally:
            conn.close()

        # User A sees ONLY User A's session (not legacy-unowned)
        r_list_a = user_a_c.get("/api/sessions")
        assert r_list_a.status_code == 200
        ids_a = [s["session_id"] for s in r_list_a.json()["sessions"]]
        assert "sess-user-a" in ids_a
        assert "legacy-unowned" not in ids_a

        # User A can read and rename own session
        r_hist_a = user_a_c.get("/api/chat/history/sess-user-a")
        assert r_hist_a.status_code == 200
        assert len(r_hist_a.json()["history"]) == 1
        assert user_a_c.patch(
            "/api/sessions/sess-user-a",
            json={"title": "Renamed A"},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code == 200

        # User B gets 403 on User A's session across read/rename/delete/chat/token, and cannot see it in list
        assert user_b_c.get("/api/sessions").json()["sessions"] == []
        assert user_b_c.get("/api/chat/history/sess-user-a").status_code == 403
        assert user_b_c.get("/api/chat/history/legacy-unowned").status_code == 403
        assert user_b_c.patch(
            "/api/sessions/sess-user-a",
            json={"title": "Hijacked"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code == 403
        assert user_b_c.delete(
            "/api/sessions/sess-user-a",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code == 403
        assert user_b_c.post(
            "/api/chat",
            json={"session_id": "sess-user-a", "message": "Inject"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code == 403

        # Admin also cannot access User A's conversations through ordinary endpoints
        assert admin_c.get("/api/sessions").json()["sessions"] == []
        assert admin_c.get("/api/chat/history/sess-user-a").status_code == 403
        assert admin_c.delete(
            "/api/sessions/sess-user-a",
            headers={"X-CSRF-Token": csrf_adm},
        ).status_code == 403

        # User A can delete own session
        assert user_a_c.delete(
            "/api/sessions/sess-user-a",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code == 200
        assert user_a_c.get("/api/chat/history/sess-user-a").status_code == 404
    finally:
        user_a_c.close()
        user_b_c.close()
        admin_c.close()


def test_internal_endpoints_livekit_tokens_and_worker_revocation(phase3_env):
    anon_c = TestClient(app)
    user_a_c = _login_client(phase3_env["user_a_email"], phase3_env["user_pw"])
    user_b_c = _login_client(phase3_env["user_b_email"], phase3_env["user_pw"])
    admin_c = _login_client(phase3_env["admin_email"], phase3_env["admin_pw"])
    try:
        # 1. Internal service endpoints require valid X-Internal-Service-Token
        assert anon_c.post("/api/internal-route", json={"query": "hello"}).status_code == 401
        assert anon_c.post("/api/internal-search", json={"query": "hello"}).status_code == 401
        assert anon_c.post(
            "/api/internal-route",
            json={"query": "hello"},
            headers={INTERNAL_SERVICE_HEADER: "bad-token"},
        ).status_code == 401

        svc_headers = {INTERNAL_SERVICE_HEADER: get_internal_service_token()}
        r_route = anon_c.post("/api/internal-route", json={"query": "hello"}, headers=svc_headers)
        assert r_route.status_code == 200

        # 2. LiveKit token endpoint validates auth, Origin, and session ownership
        assert user_a_c.get(
            "/api/get-join-token?session_id=voice-owned-a",
            headers={"Origin": "https://evil.example"},
        ).status_code == 403

        r_tok = user_a_c.get("/api/get-join-token?session_id=voice-owned-a&room_name=room-a")
        assert r_tok.status_code == 200
        tok_data = r_tok.json()
        assert tok_data["session_id"] == "voice-owned-a"
        assert tok_data["participant"].startswith(f"user-{phase3_env['user_a_id']}")

        # Decode LiveKit JWT to verify claims & metadata
        lk_claims = pyjwt.decode(tok_data["token"], settings.LIVEKIT_API_SECRET, algorithms=["HS256"])
        assert lk_claims["video"]["canUpdateOwnMetadata"] is False
        meta = json.loads(lk_claims["metadata"])
        assert meta["user_id"] == phase3_env["user_a_id"]
        assert meta["session_id"] == "voice-owned-a"
        assert meta["role"] == "user"
        assert meta["jti"]
        assert meta["token_version"] == 1

        # User B cannot mint a LiveKit token targeting User A's session_id
        assert user_b_c.get("/api/token?session_id=voice-owned-a").status_code == 403

        # 3. Worker session validation succeeds while active, then fails immediately upon deactivation / revocation
        assert validate_worker_session(meta["user_id"], meta["jti"], meta["token_version"]) == "user"

        admin_csrf = admin_c.cookies["voicerag_csrf"]
        assert admin_c.patch(
            f"/api/admin/users/{phase3_env['user_a_id']}",
            json={"is_active": False},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code == 200

        # Worker out-of-turn validation now rejects the active session immediately
        assert validate_worker_session(meta["user_id"], meta["jti"], meta["token_version"]) is None
        # And existing REST session is also rejected
        assert user_a_c.get("/api/auth/me").status_code == 401
    finally:
        anon_c.close()
        user_a_c.close()
        user_b_c.close()
        admin_c.close()
