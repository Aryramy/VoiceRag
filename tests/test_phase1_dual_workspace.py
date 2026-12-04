import os
import asyncio
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.core.database import (
    init_db_sync,
    record_document,
    set_document_approval,
    get_document,
    save_chat_message,
    get_chat_history,
    list_sessions,
    rename_session,
    delete_session,
)
from app.api.auth import create_session_token, verify_session_token


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    init_db_sync()


@pytest.fixture
def client():
    return TestClient(app)


def test_auth_token_helpers():
    token = create_session_token("admin")
    assert token is not None
    assert "." in token
    assert verify_session_token(token) is True
    assert verify_session_token("invalid.token.here") is False
    assert verify_session_token("") is False
    assert verify_session_token(None) is False


def test_admin_rbac_unauthorized(client):
    # Accessing admin settings without auth should fail with 401
    res = client.get("/api/admin/settings")
    assert res.status_code == 401
    assert "detail" in res.json()

    # Accessing admin documents without auth should fail with 401
    res = client.get("/api/admin/documents")
    assert res.status_code == 401

    # Accessing admin diagnostics without auth should fail with 401
    res = client.get("/api/admin/diagnostics")
    assert res.status_code == 401


def test_auth_login_logout_flow(client):
    # 1. Bad password -> 401
    res = client.post("/api/auth/login", json={"password": "wrongpassword123"})
    assert res.status_code == 401

    # 2. Correct password -> 200 and admin_session cookie
    admin_pw = settings.ADMIN_PASSWORD
    res = client.post("/api/auth/login", json={"password": admin_pw})
    assert res.status_code == 200
    data = res.json()
    assert data.get("authenticated") is True
    assert "admin_session" in client.cookies

    # 3. Check /api/auth/me with active cookie
    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json().get("authenticated") is True

    # 4. Access admin settings with active session cookie -> 200
    settings_res = client.get("/api/admin/settings")
    assert settings_res.status_code == 200
    assert "settings" in settings_res.json()
    assert "effective" in settings_res.json()

    # 5. Logout -> 200 and cookie cleared
    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json().get("authenticated") is False

    # 6. Check /api/auth/me after logout -> authenticated: False
    me_after = client.get("/api/auth/me")
    assert me_after.status_code == 200
    assert me_after.json().get("authenticated") is False


def test_admin_settings_masking_and_write_only_vault(client):
    admin_pw = settings.ADMIN_PASSWORD
    client.post("/api/auth/login", json={"password": admin_pw})

    # GET settings must mask secrets
    res = client.get("/api/admin/settings")
    assert res.status_code == 200
    body = res.json()
    masked = body["settings"]

    # If OPENROUTER_API_KEY is configured, it must contain '...' and never leak raw key
    if settings.OPENROUTER_API_KEY:
        assert "..." in masked.get("OPENROUTER_API_KEY", "")
        assert masked["OPENROUTER_API_KEY"] != settings.OPENROUTER_API_KEY

    # Updating with a masked value containing '...' must be safely ignored
    update_res = client.post(
        "/api/admin/settings",
        json={"settings": {"OPENROUTER_API_KEY": "sk-or-...5a9b", "ROUTING_MODE": "smart_router"}}
    )
    assert update_res.status_code == 200
    update_data = update_res.json()
    assert "OPENROUTER_API_KEY" in update_data.get("ignored_keys", [])


def test_document_approval_and_client_sources(client):
    # Create one approved document and one unapproved document
    asyncio.run(record_document("approved_policy.pdf", 10, status="indexed", is_approved=1))
    asyncio.run(record_document("internal_draft.pdf", 5, status="indexed", is_approved=0))

    # 1. Client /api/sources must ONLY return approved documents
    client_res = client.get("/api/sources")
    assert client_res.status_code == 200
    sources = client_res.json().get("sources", [])
    source_names = [s["filename"] for s in sources]
    assert "approved_policy.pdf" in source_names
    assert "internal_draft.pdf" not in source_names

    # 2. Admin /api/admin/documents must return all documents
    admin_pw = settings.ADMIN_PASSWORD
    client.post("/api/auth/login", json={"password": admin_pw})
    admin_res = client.get("/api/admin/documents")
    assert admin_res.status_code == 200
    admin_docs = admin_res.json().get("documents", [])
    admin_doc_names = [d["filename"] for d in admin_docs]
    assert "approved_policy.pdf" in admin_doc_names
    assert "internal_draft.pdf" in admin_doc_names

    # 3. Toggle approval on internal_draft.pdf to approved
    draft_doc = asyncio.run(get_document("internal_draft.pdf"))
    assert draft_doc is not None
    toggle_res = client.patch(
        f"/api/admin/documents/{draft_doc['id']}/approval",
        json={"is_approved": True}
    )
    assert toggle_res.status_code == 200
    assert toggle_res.json().get("is_approved") is True

    # Now client /api/sources must include internal_draft.pdf
    client_res2 = client.get("/api/sources")
    updated_sources = [s["filename"] for s in client_res2.json().get("sources", [])]
    assert "internal_draft.pdf" in updated_sources


def test_session_rename_and_delete_endpoints(client):
    test_sid = "test-session-rename-123"
    asyncio.run(save_chat_message(test_sid, "user", "Hello VoiceRag"))
    asyncio.run(save_chat_message(test_sid, "agent", "Hello! How can I assist you today?"))

    # 1. Verify session exists
    sessions_res = client.get("/api/sessions")
    assert sessions_res.status_code == 200
    sids = [s["session_id"] for s in sessions_res.json().get("sessions", [])]
    assert test_sid in sids

    # 2. Rename session
    rename_res = client.patch(
        f"/api/sessions/{test_sid}",
        json={"title": "Custom SLA Inquiries"}
    )
    assert rename_res.status_code == 200
    assert rename_res.json().get("title") == "Custom SLA Inquiries"

    # 3. Delete session
    del_res = client.delete(f"/api/sessions/{test_sid}")
    assert del_res.status_code == 200
    assert del_res.json().get("status") == "ok"

    # 4. Verify chat history for deleted session is cleared
    hist = asyncio.run(get_chat_history(test_sid))
    assert len(hist) == 0


def test_livekit_token_endpoint_with_session_id(client):
    # Both /api/get-join-token and /api/token should work and embed session_id
    res1 = client.get("/api/get-join-token?session_id=session-alpha-42")
    assert res1.status_code == 200
    data1 = res1.json()
    assert "token" in data1
    assert data1.get("session_id") == "session-alpha-42"

    res2 = client.get("/api/token?session_id=session-alpha-42")
    assert res2.status_code == 200
    data2 = res2.json()
    assert "token" in data2
    assert data2.get("session_id") == "session-alpha-42"


def test_admin_diagnostics_endpoint(client):
    admin_pw = settings.ADMIN_PASSWORD
    client.post("/api/auth/login", json={"password": admin_pw})

    res = client.get("/api/admin/diagnostics")
    assert res.status_code == 200
    data = res.json()
    assert data.get("status") == "healthy"
    components = data.get("components", {})
    assert "fastapi" in components
    assert "qdrant" in components
    assert "reranker" in components
    assert "semantic_router" in components
    assert "livekit" in components
