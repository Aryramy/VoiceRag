"""Phase 2 tests: JWT sessions, HttpOnly cookies, CSRF, invitations, and session invalidation."""

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.jwt import JWT_AUDIENCE, JWT_ISSUER, create_access_token, decode_access_token, JWTValidationError
from app.auth.models import AuthAuditLog, User, UserInvitation, UserSession
from app.auth.password import verify_password
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.main import app


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    db_file = tmp_path / "phase2_auth.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setattr(settings, "AUTH_DB_URL", db_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "9f" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()

    engine = reset_auth_engine(db_url)
    run_auth_migrations(db_url=db_url)
    admin_pw = "Admin!Strong#2026"
    bootstrap_initial_admin(engine, email="admin@voicerag.test", password=admin_pw, is_production=True)

    client = TestClient(app)
    try:
        yield client, db_file, admin_pw, get_session_factory()
    finally:
        client.close()
        engine.dispose()


def _extract_token_from_invite_url(url: str) -> str:
    assert "#token=" in url
    assert "?token=" not in url
    return url.split("#token=", 1)[1]


def test_jwt_algorithm_pinning_and_claims(auth_client):
    _client, _db_file, _pw, _factory = auth_client
    token, jti, _exp = create_access_token(user_id="u1", role="user", token_version=1)
    claims = decode_access_token(token)
    assert claims["sub"] == "u1"
    assert claims["jti"] == jti
    assert claims["iss"] == JWT_ISSUER
    assert claims["aud"] == JWT_AUDIENCE

    # alg=none attack rejected
    unsigned = jwt.encode(claims, "", algorithm="none")
    with pytest.raises(JWTValidationError):
        decode_access_token(unsigned)

    # wrong algorithm HS384 rejected
    hs384 = jwt.encode(claims, settings.JWT_SECRET, algorithm="HS384")
    with pytest.raises(JWTValidationError):
        decode_access_token(hs384)

    # wrong issuer/audience rejected
    bad_iss = jwt.encode({**claims, "iss": "evil"}, settings.JWT_SECRET, algorithm="HS256")
    with pytest.raises(JWTValidationError):
        decode_access_token(bad_iss)


def test_login_logout_me_csrf_and_generic_failures(auth_client):
    client, db_file, admin_pw, SessionFactory = auth_client

    # Unauthenticated /me returns 401
    assert client.get("/api/auth/me").status_code == 401

    # Non-existent email and wrong password return identical generic 401
    r_missing = client.post("/api/auth/login", json={"email": "nobody@voicerag.test", "password": "wrong"})
    r_bad_pw = client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": "wrong"})
    assert r_missing.status_code == 401
    assert r_bad_pw.status_code == 401
    assert r_missing.json()["detail"] == r_bad_pw.json()["detail"]

    # Cross-origin login rejected
    r_cors = client.post(
        "/api/auth/login",
        json={"email": "admin@voicerag.test", "password": admin_pw},
        headers={"Origin": "https://evil.example"},
    )
    assert r_cors.status_code == 403

    # Valid login sets HttpOnly voicerag_session + voicerag_csrf, no raw JWT in body
    r_ok = client.post("/api/auth/login", json={"email": "ADMIN@voicerag.test", "password": admin_pw})
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert "token" not in body
    assert body["user"]["email"] == "admin@voicerag.test"
    assert body["user"]["role"] == "admin"
    assert "voicerag_session" in client.cookies
    assert "voicerag_csrf" in client.cookies

    raw_cookie_header = r_ok.headers.get("set-cookie", "")
    assert "httponly" in raw_cookie_header.lower()
    assert "samesite=lax" in raw_cookie_header.lower()

    saved_session_cookie = client.cookies["voicerag_session"]
    csrf_token = client.cookies["voicerag_csrf"]

    # /api/auth/me succeeds with DB-backed user
    r_me = client.get("/api/auth/me")
    assert r_me.status_code == 200
    me = r_me.json()
    assert me["email"] == "admin@voicerag.test"
    assert "password_hash" not in me

    # State-changing logout WITHOUT X-CSRF-Token must fail with 403
    assert client.post("/api/auth/logout").status_code == 403

    # Logout WITH X-CSRF-Token revokes jti and clears cookies
    r_logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert r_logout.status_code == 200
    assert r_logout.json()["authenticated"] is False

    # Replaying the revoked session cookie must fail with 401
    client.cookies.set("voicerag_session", saved_session_cookie)
    assert client.get("/api/auth/me").status_code == 401

    # Verify DB inspection: session has revoked_at, audit logs recorded LOGIN_FAILED, LOGIN_SUCCESS, LOGOUT
    conn = sqlite3.connect(str(db_file))
    try:
        revoked_count = conn.execute("SELECT COUNT(*) FROM user_sessions WHERE revoked_at IS NOT NULL").fetchone()[0]
        assert revoked_count == 1
        actions = [r[0] for r in conn.execute("SELECT action FROM auth_audit_logs").fetchall()]
        assert "LOGIN_SUCCESS" in actions
        assert "LOGIN_FAILED" in actions
        assert "LOGOUT" in actions
    finally:
        conn.close()


def test_login_rate_limiting(auth_client):
    client, _db_file, _pw, _factory = auth_client
    for _ in range(10):
        res = client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": "wrong"})
        assert res.status_code == 401
    res_limited = client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": "wrong"})
    assert res_limited.status_code == 429


def test_invitation_lifecycle_hash_storage_and_single_use(auth_client):
    client, db_file, admin_pw, SessionFactory = auth_client

    # Login as admin
    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    admin_csrf = client.cookies["voicerag_csrf"]

    # Create Normal User invitation (48h)
    res_inv = client.post(
        "/api/admin/invitations",
        json={"email": "User.One@Company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert res_inv.status_code == 201
    inv_data = res_inv.json()
    raw_token = _extract_token_from_invite_url(inv_data["invite_url"])
    expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    # Create Admin invitation (8h) - requires confirm_password if session old; here recent auth passes, also test bad confirm_password
    res_bad_reauth = client.post(
        "/api/admin/invitations",
        json={"email": "second.admin@company.com", "assigned_role": "admin", "confirm_password": "wrong"},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert res_bad_reauth.status_code == 403

    res_adm_inv = client.post(
        "/api/admin/invitations",
        json={"email": "second.admin@company.com", "assigned_role": "admin", "confirm_password": admin_pw},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert res_adm_inv.status_code == 201
    adm_exp = datetime.fromisoformat(res_adm_inv.json()["expires_at"].replace("Z", "+00:00"))
    usr_exp = datetime.fromisoformat(inv_data["expires_at"].replace("Z", "+00:00"))
    assert 7.9 * 3600 <= (adm_exp - datetime.now(timezone.utc)).total_seconds() <= 8.1 * 3600
    assert 47.9 * 3600 <= (usr_exp - datetime.now(timezone.utc)).total_seconds() <= 48.1 * 3600

    # Inspect SQLite directly: raw token MUST NOT appear anywhere; only SHA-256 token_hash stored
    conn = sqlite3.connect(str(db_file))
    try:
        stored = conn.execute("SELECT token_hash, email, used_at FROM user_invitations WHERE id = ?", (inv_data["id"],)).fetchone()
        assert stored[0] == expected_hash
        assert stored[1] == "user.one@company.com"
        assert stored[2] is None
        dump_text = "\n".join(str(r) for r in conn.execute("SELECT * FROM user_invitations").fetchall())
        dump_audit = "\n".join(str(r) for r in conn.execute("SELECT * FROM auth_audit_logs").fetchall())
        assert raw_token not in dump_text
        assert raw_token not in dump_audit
    finally:
        conn.close()

    # Check invite-status
    status_res = client.get("/api/auth/invite-status", headers={"X-Invite-Token": raw_token})
    assert status_res.status_code == 200
    assert status_res.json()["valid"] is True
    assert status_res.json()["assigned_role"] == "user"

    # Redeem in separate unauthenticated TestClient (even if browser tries sending role="admin", server ignores it)
    invitee_client = TestClient(app)
    try:
        r_accept = invitee_client.post(
            "/api/auth/accept-invite",
            json={
                "token": raw_token,
                "full_name": "Normal User One",
                "password": "UserStrong!2026",
                "role": "admin",
            },
        )
        assert r_accept.status_code == 201
        user_body = r_accept.json()["user"]
        assert user_body["role"] == "user"
        assert user_body["email"] == "user.one@company.com"
        assert "voicerag_session" in invitee_client.cookies

        # Second redemption must be rejected (410 Gone)
        r_dup = invitee_client.post(
            "/api/auth/accept-invite",
            json={"token": raw_token, "full_name": "Attacker", "password": "UserStrong!2026"},
        )
        assert r_dup.status_code == 410

        # Normal user cannot create invitations -> 403 + ACCESS_DENIED_403 audit entry
        user_csrf = invitee_client.cookies["voicerag_csrf"]
        r_403 = invitee_client.post(
            "/api/admin/invitations",
            json={"email": "hack@company.com", "assigned_role": "admin"},
            headers={"X-CSRF-Token": user_csrf},
        )
        assert r_403.status_code == 403
    finally:
        invitee_client.close()

    # Verify Argon2id hash & used_at in DB + ACCESS_DENIED_403 logged
    with SessionFactory() as db:
        u = db.query(User).filter(User.email == "user.one@company.com").first()
        assert u is not None
        assert u.role == "user"
        assert u.password_hash.startswith("$argon2id$")
        assert verify_password("UserStrong!2026", u.password_hash) is True
        inv_row = db.get(UserInvitation, inv_data["id"])
        assert inv_row.used_at is not None
        denied = db.query(AuthAuditLog).filter(AuthAuditLog.action == "ACCESS_DENIED_403").all()
        assert len(denied) >= 1


def test_revoked_and_expired_invitations_rejected(auth_client):
    client, _db_file, admin_pw, SessionFactory = auth_client
    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    csrf = client.cookies["voicerag_csrf"]

    # 1. Revoked invitation
    r1 = client.post(
        "/api/admin/invitations",
        json={"email": "revoked@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    inv_id_1 = r1.json()["id"]
    raw_1 = _extract_token_from_invite_url(r1.json()["invite_url"])

    r_del = client.delete(f"/api/admin/invitations/{inv_id_1}", headers={"X-CSRF-Token": csrf})
    assert r_del.status_code == 200

    st1 = client.get("/api/auth/invite-status", params={"token": raw_1})
    assert st1.json()["valid"] is False
    assert st1.json()["status"] == "revoked"
    assert client.post("/api/auth/accept-invite", json={"token": raw_1, "full_name": "X", "password": "UserStrong!2026"}).status_code == 410

    # 2. Expired invitation
    r2 = client.post(
        "/api/admin/invitations",
        json={"email": "expired@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    inv_id_2 = r2.json()["id"]
    raw_2 = _extract_token_from_invite_url(r2.json()["invite_url"])
    with SessionFactory() as db:
        inv_row = db.get(UserInvitation, inv_id_2)
        inv_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

    st2 = client.get("/api/auth/invite-status", params={"token": raw_2})
    assert st2.json()["valid"] is False
    assert st2.json()["status"] == "expired"
    assert client.post("/api/auth/accept-invite", json={"token": raw_2, "full_name": "Y", "password": "UserStrong!2026"}).status_code == 410


def test_concurrent_invite_redemption_allows_exactly_one_success(auth_client):
    client, _db_file, admin_pw, SessionFactory = auth_client
    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    csrf = client.cookies["voicerag_csrf"]

    res = client.post(
        "/api/admin/invitations",
        json={"email": "race@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    raw_token = _extract_token_from_invite_url(res.json()["invite_url"])

    def _redeem(_idx: int) -> int:
        c = TestClient(app)
        try:
            r = c.post(
                "/api/auth/accept-invite",
                json={"token": raw_token, "full_name": "Race User", "password": "RaceUser!2026"},
            )
            return r.status_code
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(_redeem, range(6)))

    assert statuses.count(201) == 1
    assert all(s in (201, 410) for s in statuses)
    with SessionFactory() as db:
        assert db.query(User).filter(User.email == "race@company.com").count() == 1


def test_token_version_and_deactivation_invalidate_active_sessions(auth_client):
    client, _db_file, admin_pw, SessionFactory = auth_client
    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    csrf = client.cookies["voicerag_csrf"]
    res = client.post(
        "/api/admin/invitations",
        json={"email": "member@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    raw_token = _extract_token_from_invite_url(res.json()["invite_url"])

    u_client = TestClient(app)
    try:
        r_acc = u_client.post(
            "/api/auth/accept-invite",
            json={"token": raw_token, "full_name": "Member", "password": "MemberPass!2026"},
        )
        assert r_acc.status_code == 201
        user_id = r_acc.json()["user"]["id"]
        assert u_client.get("/api/auth/me").status_code == 200

        # Increment token_version -> existing session immediately invalid
        with SessionFactory() as db:
            u = db.get(User, user_id)
            u.token_version += 1
            db.commit()
        assert u_client.get("/api/auth/me").status_code == 401

        # Re-login succeeds
        assert u_client.post("/api/auth/login", json={"email": "member@company.com", "password": "MemberPass!2026"}).status_code == 200
        assert u_client.get("/api/auth/me").status_code == 200

        # Deactivate user -> existing session immediately invalid & re-login fails with generic 401
        with SessionFactory() as db:
            u = db.get(User, user_id)
            u.is_active = False
            db.commit()
        assert u_client.get("/api/auth/me").status_code == 401
        r_relogin = u_client.post("/api/auth/login", json={"email": "member@company.com", "password": "MemberPass!2026"})
        assert r_relogin.status_code == 401
        assert r_relogin.json()["detail"] == "Invalid email or password."
    finally:
        u_client.close()


def test_delete_user_authorization_fk_audit_and_session_invalidation(auth_client, tmp_path, monkeypatch):
    client, db_file, admin_pw, SessionFactory = auth_client
    import app.core.database as core_db

    # Isolate app.db in tmp_path to verify session/chat cleanup + usage preservation
    test_app_db = tmp_path / "delete_test_app.db"
    monkeypatch.setattr(core_db, "DB_PATH", str(test_app_db))
    core_db.init_db_sync()

    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    admin_csrf = client.cookies["voicerag_csrf"]
    admin_id = client.get("/api/auth/me").json()["id"]

    # Create a second admin and a normal user via invitations
    r_inv_admin = client.post(
        "/api/admin/invitations",
        json={"email": "admin2@company.com", "assigned_role": "admin", "confirm_password": admin_pw},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert r_inv_admin.status_code == 201
    raw_admin2 = _extract_token_from_invite_url(r_inv_admin.json()["invite_url"])

    r_inv_user = client.post(
        "/api/admin/invitations",
        json={"email": "cleanup@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert r_inv_user.status_code == 201
    raw_user = _extract_token_from_invite_url(r_inv_user.json()["invite_url"])

    a2_client = TestClient(app)
    u_client = TestClient(app)
    try:
        r_a2 = a2_client.post(
            "/api/auth/accept-invite",
            json={"token": raw_admin2, "full_name": "Second Admin", "password": "Admin2Strong!2026"},
        )
        assert r_a2.status_code == 201
        admin2_id = r_a2.json()["user"]["id"]

        r_u = u_client.post(
            "/api/auth/accept-invite",
            json={"token": raw_user, "full_name": "Cleanup User", "password": "UserStrong!2026"},
        )
        assert r_u.status_code == 201
        target_user_id = r_u.json()["user"]["id"]

        # Seed user-owned chat session + history + historical usage record in app.db
        with sqlite3.connect(str(test_app_db)) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute(
                "INSERT INTO sessions (session_id, title, user_id) VALUES (?, ?, ?)",
                ("sess-del-1", "User Thread", target_user_id),
            )
            conn.execute(
                "INSERT INTO chat_history (session_id, sender, content, citations_json) VALUES (?, ?, ?, ?)",
                ("sess-del-1", "user", "hello", "[]"),
            )
            conn.execute(
                "INSERT INTO api_usage_records (request_id, conversation_id, service_type, provider, model_id, cost_usd, user_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("req-del-1", "sess-del-1", "llm", "gemini", "gemini-3.8-flash", 0.001, target_user_id),
            )
            conn.commit()

        # Non-admin user cannot call DELETE /api/admin/users/{id} -> 403
        u_csrf = u_client.cookies["voicerag_csrf"]
        assert u_client.delete(f"/api/admin/users/{target_user_id}", headers={"X-CSRF-Token": u_csrf}).status_code == 403

        # Admin cannot delete self or another admin -> 403
        assert client.delete(f"/api/admin/users/{admin_id}", headers={"X-CSRF-Token": admin_csrf}).status_code == 403
        assert client.delete(f"/api/admin/users/{admin2_id}", headers={"X-CSRF-Token": admin_csrf}).status_code == 403

        # Active user cannot be deleted directly -> 400
        r_active_del = client.delete(f"/api/admin/users/{target_user_id}", headers={"X-CSRF-Token": admin_csrf})
        assert r_active_del.status_code == 400

        # Count prior audit logs before deletion
        with SessionFactory() as db:
            prior_audit_count = db.query(AuthAuditLog).count()

        # Deactivate user, verify they must be deactivated first
        r_deact = client.patch(
            f"/api/admin/users/{target_user_id}",
            json={"is_active": False},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_deact.status_code == 200

        # Now delete deactivated non-admin user -> 200
        r_del = client.delete(f"/api/admin/users/{target_user_id}", headers={"X-CSRF-Token": admin_csrf})
        assert r_del.status_code == 200
        assert r_del.json()["deleted_user_id"] == target_user_id

        # Removed from /api/admin/users
        listed_ids = [u["id"] for u in client.get("/api/admin/users").json()]
        assert target_user_id not in listed_ids

        # Old JWT/session is immediately invalid and cannot re-login
        assert u_client.get("/api/auth/me").status_code == 401
        assert u_client.post("/api/auth/login", json={"email": "cleanup@company.com", "password": "UserStrong!2026"}).status_code == 401

        # Prior audit logs preserved AND USER_DELETED logged
        with SessionFactory() as db:
            assert db.query(UserSession).filter(UserSession.user_id == target_user_id).count() == 0
            all_logs = db.query(AuthAuditLog).all()
            assert len(all_logs) >= prior_audit_count + 2
            del_logs = [l for l in all_logs if l.action == "USER_DELETED" and l.target == "cleanup@company.com"]
            assert len(del_logs) == 1
            assert target_user_id in del_logs[0].details

        # User-owned chat sessions/messages removed, usage metrics preserved
        with sqlite3.connect(str(test_app_db)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (target_user_id,)).fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM chat_history WHERE session_id = 'sess-del-1'").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM api_usage_records WHERE user_id = ?", (target_user_id,)).fetchone()[0] == 1
    finally:
        a2_client.close()
        u_client.close()


def test_invitation_purge_and_cleanup_keeps_pending(auth_client):
    client, _db_file, admin_pw, SessionFactory = auth_client
    client.post("/api/auth/login", json={"email": "admin@voicerag.test", "password": admin_pw})
    csrf = client.cookies["voicerag_csrf"]

    # Create 1 pending invite + 1 revoked invite
    r_pend = client.post(
        "/api/admin/invitations",
        json={"email": "stay.pending@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    pend_id = r_pend.json()["id"]

    r_rev = client.post(
        "/api/admin/invitations",
        json={"email": "remove.revoked@company.com", "assigned_role": "user"},
        headers={"X-CSRF-Token": csrf},
    )
    rev_id = r_rev.json()["id"]
    assert client.delete(f"/api/admin/invitations/{rev_id}", headers={"X-CSRF-Token": csrf}).status_code == 200

    # Purging pending invite must fail with 400
    assert client.delete(f"/api/admin/invitations/{pend_id}?purge=true", headers={"X-CSRF-Token": csrf}).status_code == 400

    # Cleanup non-pending deletes revoked invite and keeps pending invite intact
    r_clean = client.delete("/api/admin/invitations/cleanup", headers={"X-CSRF-Token": csrf})
    assert r_clean.status_code == 200
    assert r_clean.json()["deleted_count"] == 1

    remaining = client.get("/api/admin/invitations").json()
    remaining_ids = [i["id"] for i in remaining]
    assert pend_id in remaining_ids
    assert rev_id not in remaining_ids
