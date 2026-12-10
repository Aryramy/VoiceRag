"""Comprehensive test suite for Enterprise Branding & White-Labeling (/admin/branding & /api/branding)."""

import hashlib
import sqlite3
from pathlib import Path
from typing import Any, Dict, Tuple

import pytest
from fastapi.testclient import TestClient

from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.models import AuthAuditLog
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.main import app

# Valid minimal 1x1 PNG bytes
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)

# Valid minimal WEBP bytes (RIFF header + 4B size + WEBP + VP8 chunk)
VALID_WEBP_BYTES = b"RIFF\x18\x00\x00\x00WEBPVP8 \x0c\x00\x00\x00\x10\x00\x00\x9d\x01\x2a\x01\x00\x01\x00\x00"


def _login(client: TestClient, email: str, password: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert res.status_code == 200, res.text
    csrf = res.cookies.get("voicerag_csrf", "")
    client.headers.update({"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:3000"})


@pytest.fixture
def branding_env(tmp_path, monkeypatch):
    auth_db = tmp_path / "branding_auth.db"
    auth_url = f"sqlite:///{auth_db.as_posix()}"
    branding_dir = tmp_path / "branding_assets"

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "VOICERAG_BRANDING_DIR", str(branding_dir))
    monkeypatch.setenv("VOICERAG_BRANDING_DIR", str(branding_dir))
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "cd" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()

    engine = reset_auth_engine(auth_url)
    run_auth_migrations(db_url=auth_url)
    admin_email = "admin@branding.test"
    admin_pw = "Admin!Brand#2026"
    bootstrap_initial_admin(engine, email=admin_email, password=admin_pw, is_production=True)

    admin_client = TestClient(app)
    _login(admin_client, admin_email, admin_pw)

    # Create a standard non-admin user
    inv = admin_client.post(
        "/api/admin/invitations",
        json={"email": "user@branding.test", "assigned_role": "user"},
    )
    assert inv.status_code == 201, inv.text
    tok = inv.json()["invite_url"].split("#token=", 1)[1]

    user_client = TestClient(app)
    red = user_client.post(
        "/api/auth/accept-invite",
        json={"token": tok, "full_name": "Standard User", "password": "User!Brand#2026"},
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert red.status_code == 201, red.text
    user_client.headers.update(
        {
            "X-CSRF-Token": red.cookies.get("voicerag_csrf", ""),
            "Origin": "http://127.0.0.1:3000",
        }
    )

    try:
        yield {
            "admin_client": admin_client,
            "user_client": user_client,
            "branding_dir": branding_dir,
            "session_factory": get_session_factory(),
        }
    finally:
        user_client.close()
        admin_client.close()
        engine.dispose()


def test_public_branding_unauthenticated_defaults_and_etag(branding_env):
    """Unauthenticated GET /api/branding returns safe defaults with ETag + Cache-Control: no-cache."""
    anon = TestClient(app)
    try:
        r = anon.get("/api/branding")
        assert r.status_code == 200
        assert r.headers.get("cache-control") == "no-cache"
        etag = r.headers.get("etag")
        assert etag

        body = r.json()
        assert body["app_title"] == "VoiceRag"
        assert body["admin_portal_title"] == "Control Plane"
        assert body["default_theme"] == "dark"
        assert body["primary_color"] == "#2563EB"
        assert body["accent_color"] == "#4F46E5"
        assert len(body["starter_prompts"]) == 3
        assert body["logo_light_url"] is None
        assert "updated_by_user_id" not in body

        # Conditional 304 ETag check
        r304 = anon.get("/api/branding", headers={"If-None-Match": etag})
        assert r304.status_code == 304
        assert r304.content == b""
    finally:
        anon.close()


def test_non_admin_forbidden_on_branding_mutations(branding_env):
    """Standard user receives 403 Forbidden on PUT /api/admin/branding & asset upload/delete/reset."""
    uclient = branding_env["user_client"]

    r1 = uclient.put(
        "/api/admin/branding",
        json={"app_title": "HackedBrand", "admin_portal_title": "Control Plane"},
    )
    assert r1.status_code == 403

    r2 = uclient.post(
        "/api/admin/branding/assets/logo_light",
        files={"file": ("logo.png", VALID_PNG_BYTES, "image/png")},
    )
    assert r2.status_code == 403

    r3 = uclient.delete("/api/admin/branding/assets/logo_light")
    assert r3.status_code == 403

    r4 = uclient.post("/api/admin/branding/reset")
    assert r4.status_code == 403


def test_asset_upload_serve_reupload_same_image_and_replacement_cleanup(branding_env):
    """Valid PNG/WEBP upload serves with nosniff, handles identical re-upload safely, and cleans replaced files."""
    aclient = branding_env["admin_client"]
    branding_dir: Path = branding_env["branding_dir"]
    anon = TestClient(app)

    try:
        # 1. Upload PNG to logo_light
        up1 = aclient.post(
            "/api/admin/branding/assets/logo_light",
            files={"file": ("corporate-logo.png", VALID_PNG_BYTES, "image/png")},
        )
        assert up1.status_code == 200, up1.text
        d1 = up1.json()
        v1 = d1["version"]
        url1 = d1["logo_light_url"]
        assert url1 and url1.startswith("/api/branding/assets/logo_light_")
        assert f"v={v1}" in url1

        expected_hash = hashlib.sha256(VALID_PNG_BYTES).hexdigest()[:12]
        expected_file = branding_dir / f"logo_light_{expected_hash}.png"
        assert expected_file.is_file()

        # Serve asset publicly with nosniff & immutable cache
        srv1 = anon.get(url1)
        assert srv1.status_code == 200
        assert srv1.content == VALID_PNG_BYTES
        assert srv1.headers.get("x-content-type-options") == "nosniff"
        assert "immutable" in (srv1.headers.get("cache-control") or "")

        # 2. Re-upload the EXACT SAME PNG image -> MUST NOT unlink active file!
        up_same = aclient.post(
            "/api/admin/branding/assets/logo_light",
            files={"file": ("same.png", VALID_PNG_BYTES, "image/png")},
        )
        assert up_same.status_code == 200, up_same.text
        d_same = up_same.json()
        assert d_same["version"] == v1 + 1
        assert expected_file.is_file(), "Re-uploading identical image must preserve active file on disk"
        srv_same = anon.get(d_same["logo_light_url"])
        assert srv_same.status_code == 200
        assert srv_same.content == VALID_PNG_BYTES

        # 3. Replace with WEBP -> new file exists, old PNG is cleaned up
        up2 = aclient.post(
            "/api/admin/branding/assets/logo_light",
            files={"file": ("next.webp", VALID_WEBP_BYTES, "image/webp")},
        )
        assert up2.status_code == 200, up2.text
        d2 = up2.json()
        assert ".webp" in d2["logo_light_url"]
        assert not expected_file.exists(), "Replaced PNG should be removed cleanly after DB commit"

        srv2 = anon.get(d2["logo_light_url"])
        assert srv2.status_code == 200
        assert srv2.content == VALID_WEBP_BYTES
    finally:
        anon.close()


def test_malicious_and_invalid_inputs_rejected(branding_env):
    """Rejects SVG, HTML-spoofed PNG, oversized uploads, path traversal, invalid hex colors, & javascript: URLs."""
    aclient = branding_env["admin_client"]

    # 1. SVG blocked (both extension and XML content)
    svg_res = aclient.post(
        "/api/admin/branding/assets/logo_light",
        files={"file": ("xss.svg", b'<svg onload="alert(1)"></svg>', "image/svg+xml")},
    )
    assert svg_res.status_code == 400

    # 2. Spoofed .png containing HTML/script -> magic-byte failure
    spoof_res = aclient.post(
        "/api/admin/branding/assets/logo_mark",
        files={"file": ("evil.png", b"<html><script>alert(1)</script></html>", "image/png")},
    )
    assert spoof_res.status_code == 400

    # 3. Oversized (> 2 MB for logo_light, > 512 KB for favicon)
    oversized_logo = VALID_PNG_BYTES + (b"\x00" * (2 * 1024 * 1024 + 10))
    big_res = aclient.post(
        "/api/admin/branding/assets/logo_light",
        files={"file": ("huge.png", oversized_logo, "image/png")},
    )
    assert big_res.status_code == 400

    oversized_fav = VALID_PNG_BYTES + (b"\x00" * (512 * 1024 + 10))
    fav_res = aclient.post(
        "/api/admin/branding/assets/favicon",
        files={"file": ("huge_fav.png", oversized_fav, "image/png")},
    )
    assert fav_res.status_code == 400

    # 4. Path traversal filename blocked on GET
    trav = aclient.get("/api/branding/assets/..%2F..%2F.env")
    assert trav.status_code in (400, 404)
    bad_name = aclient.get("/api/branding/assets/evil.svg")
    assert bad_name.status_code == 400

    # 5. Invalid hex color rejected
    bad_hex = aclient.put(
        "/api/admin/branding",
        json={
            "app_title": "AcmeAI",
            "admin_portal_title": "Admin",
            "primary_color": "red",
            "accent_color": "#4F46E5",
        },
    )
    assert bad_hex.status_code in (400, 422)

    # 6. javascript: URL rejected
    bad_url = aclient.put(
        "/api/admin/branding",
        json={
            "app_title": "AcmeAI",
            "admin_portal_title": "Admin",
            "primary_color": "#2563EB",
            "accent_color": "#4F46E5",
            "support_url": "javascript:alert(1)",
        },
    )
    assert bad_url.status_code == 400

    # 7. Invalid support_email rejected
    bad_email = aclient.put(
        "/api/admin/branding",
        json={
            "app_title": "AcmeAI",
            "admin_portal_title": "Admin",
            "primary_color": "#2563EB",
            "accent_color": "#4F46E5",
            "support_email": "not-an-email",
        },
    )
    assert bad_email.status_code == 400


def test_branding_update_empty_prompts_and_reset_audit_trail(branding_env):
    """Updates metadata + explicit empty starter_prompts [], then resets cleanly with BRANDING_RESET audit log."""
    aclient = branding_env["admin_client"]
    branding_dir: Path = branding_env["branding_dir"]
    SessionFactory = branding_env["session_factory"]

    # Upload logo_mark & update custom metadata with explicit empty starter_prompts []
    up = aclient.post(
        "/api/admin/branding/assets/logo_mark",
        files={"file": ("mark.png", VALID_PNG_BYTES, "image/png")},
    )
    assert up.status_code == 200

    put = aclient.put(
        "/api/admin/branding",
        json={
            "app_title": "Acme Assistant",
            "app_subtitle": "Internal Knowledge Hub",
            "app_description": "Private enterprise RAG.",
            "organization_name": "Acme Corp",
            "admin_portal_title": "Acme Governance",
            "primary_color": "#0F766E",
            "accent_color": "#14B8A6",
            "default_theme": "light",
            "welcome_headline": "Ask Acme anything",
            "welcome_subtext": "Backed by Acme policy docs.",
            "starter_prompts": [],
            "ai_disclaimer": "Verify critical legal decisions.",
            "login_notice": "Authorized Acme personnel only.",
            "support_email": "help@acme.example",
            "support_url": "https://help.acme.example",
            "privacy_url": "https://acme.example/privacy",
            "terms_url": "https://acme.example/terms",
            "copyright_text": "© 2026 Acme Corp",
        },
    )
    assert put.status_code == 200, put.text
    p = put.json()
    assert p["app_title"] == "Acme Assistant"
    assert p["starter_prompts"] == []
    assert p["default_theme"] == "light"
    assert p["support_email"] == "help@acme.example"

    assert any(branding_dir.iterdir()), "Uploaded mark file should exist before reset"

    # Reset back to VoiceRag defaults
    rst = aclient.post("/api/admin/branding/reset")
    assert rst.status_code == 200, rst.text
    rb = rst.json()
    assert rb["app_title"] == "VoiceRag"
    assert rb["logo_mark_url"] is None
    assert rb["starter_prompts"] != []
    assert len(rb["starter_prompts"]) == 3
    assert rb["default_theme"] == "dark"
    assert not any(branding_dir.iterdir()), "Reset must remove all uploaded asset files from disk"

    # Verify audit trail entries in auth_audit_logs
    with SessionFactory() as db:
        actions = [
            row.action
            for row in db.query(AuthAuditLog)
            .filter(AuthAuditLog.action.like("BRANDING_%"))
            .order_by(AuthAuditLog.created_at.asc())
            .all()
        ]
    assert "BRANDING_ASSET_UPLOADED" in actions
    assert "BRANDING_UPDATED" in actions
    assert "BRANDING_RESET" in actions
