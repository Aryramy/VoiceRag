"""Phase 6 Full-Stack E2E Playwright Test Suite (Scenarios 1-4).

Spins up isolated FastAPI (:8009) and Next.js (:3009) processes backed by
temporary SQLite databases and Qdrant storage so production DBs are untouched.
"""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"


def _make_pdf_bytes(title: str, body: str) -> bytes:
    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines = [title, ""] + [line.strip() for line in body.splitlines() if line.strip()]
    wrapped: list[str] = []
    for ln in lines:
        if len(ln) <= 85:
            wrapped.append(ln)
        else:
            words = ln.split()
            cur = ""
            for w in words:
                if cur and len(cur) + 1 + len(w) > 85:
                    wrapped.append(cur)
                    cur = w
                else:
                    cur = f"{cur} {w}".strip()
            if cur:
                wrapped.append(cur)

    ops = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
    for idx, ln in enumerate(wrapped):
        ops.append(f"({_esc(ln)}) Tj" if idx == 0 else f"T* ({_esc(ln)}) Tj")
    ops.append("ET")
    stream_bytes = ("\n".join(ops)).encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_start = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode("ascii"))
    return bytes(buf)


def _wait_for_http(url: str, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise TimeoutError(f"Service at {url} did not become ready within {timeout}s")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def e2e_stack(tmp_path_factory):
    base_dir = tmp_path_factory.mktemp("voicerag_e2e")
    auth_db = base_dir / "e2e_auth.db"
    app_db = base_dir / "e2e_app.db"
    qdrant_dir = base_dir / "e2e_qdrant"
    offline_qdrant_dir = base_dir / "e2e_offline_qdrant"
    kb_dir = base_dir / "e2e_kb"
    qdrant_dir.mkdir(parents=True, exist_ok=True)
    offline_qdrant_dir.mkdir(parents=True, exist_ok=True)
    kb_dir.mkdir(parents=True, exist_ok=True)

    api_port = _find_free_port()
    web_port = _find_free_port()
    api_url = f"http://127.0.0.1:{api_port}"
    web_url = f"http://127.0.0.1:{web_port}"

    admin_email = "e2e.admin@local.test"
    admin_pw = "E2eAdmin!#2026Strong"

    backend_env = os.environ.copy()
    backend_env.update(
        {
            "APP_ENV": "development",
            "AUTH_DB_URL": f"sqlite:///{auth_db.as_posix()}",
            "VOICERAG_APP_DB_PATH": str(app_db),
            "VOICERAG_UPLOAD_DIR": str(kb_dir),
            "QDRANT_STORAGE_PATH": str(qdrant_dir),
            "OFFLINE_QDRANT_PATH": str(offline_qdrant_dir),
            "JWT_SECRET": "8c" * 32,
            "COOKIE_SECURE": "false",
            "APP_BASE_URL": web_url,
            "ALLOWED_ORIGINS": web_url,
            "BOOTSTRAP_ADMIN_EMAIL": admin_email,
            "BOOTSTRAP_ADMIN_PASSWORD": admin_pw,
            "CSRF_PROTECTION_ENABLED": "true",
            "LIVEKIT_API_KEY": "e2e_lk_key",
            "LIVEKIT_API_SECRET": "e2e_lk_secret_12345678901234567890",
        }
    )

    backend_log = open(base_dir / "backend.log", "w", encoding="utf-8")
    frontend_log = open(base_dir / "frontend.log", "w", encoding="utf-8")

    backend_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)],
        cwd=str(ROOT_DIR),
        env=backend_env,
        stdout=backend_log,
        stderr=subprocess.STDOUT,
    )

    frontend_env = os.environ.copy()
    frontend_env.update(
        {
            "FASTAPI_BACKEND_URL": api_url,
            "NEXT_PUBLIC_APP_URL": web_url,
            "APP_BASE_URL": web_url,
            "PORT": str(web_port),
        }
    )

    npx_cmd = "npx.cmd" if os.name == "nt" else "npx"
    frontend_proc = subprocess.Popen(
        [npx_cmd, "next", "start", "-H", "127.0.0.1", "-p", str(web_port)],
        cwd=str(FRONTEND_DIR),
        env=frontend_env,
        stdout=frontend_log,
        stderr=subprocess.STDOUT,
    )

    try:
        _wait_for_http(f"{api_url}/health", timeout=60.0)
        _wait_for_http(f"{web_url}/login", timeout=45.0)
        yield {
            "base_url": web_url,
            "api_url": api_url,
            "admin_email": admin_email,
            "admin_pw": admin_pw,
            "kb_dir": kb_dir,
            "auth_db": auth_db,
        }
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if os.name == "nt":
            # Ensure child node/python tree exits cleanly on Windows
            for proc in (frontend_proc, backend_proc):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True,
                        check=False,
                    )
                except Exception:
                    pass
        for fh in (frontend_log, backend_log):
            try:
                fh.close()
            except Exception:
                pass


def _accept_invite_in_context(browser, invite_url: str, expected_email: str, full_name: str, password: str):
    ctx = browser.new_context(viewport={"width": 1280, "height": 840})
    console_errors = []
    bad_responses = []
    page = ctx.new_page()
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: console_errors.append(str(err)))
    page.on("response", lambda res: bad_responses.append(f"{res.status} {res.url}") if res.status >= 400 else None)

    page.goto(invite_url, wait_until="domcontentloaded")
    page.wait_for_selector('[data-testid="invite-email"]', timeout=15000)
    assert page.evaluate("() => window.location.hash") == ""
    assert page.evaluate("() => window.location.search") == ""
    assert page.locator('[data-testid="invite-email"]').inner_text().strip() == expected_email

    page.fill('[data-testid="invite-fullname-input"]', full_name)
    page.fill('[data-testid="invite-password-input"]', password)
    page.click('[data-testid="invite-submit-button"]')
    page.wait_for_url(lambda u: urlparse(u).path == "/", timeout=15000)
    page.wait_for_selector('[data-testid="sidebar-role-badge"]', timeout=15000)
    assert page.locator('[data-testid="sidebar-role-badge"]').inner_text().strip().lower() == "user"
    return ctx, page, console_errors, bad_responses


def test_rbac_e2e_scenarios_1_to_4(e2e_stack, tmp_path):
    """Runs Scenarios 1-4 in real headless Chromium against live Next.js + FastAPI + Qdrant."""
    base = e2e_stack["base_url"]

    pub_pdf_path = tmp_path / "Public_Policy.pdf"
    adm_pdf_path = tmp_path / "Executive_Bonus.pdf"
    pub_pdf_path.write_bytes(
        _make_pdf_bytes(
            "Acme Public Policy Handbook",
            "Full-time staff receive 22 paid vacation days per calendar year and 5 wellness recharge days. "
            "Public support desk extension is 4401.",
        )
    )
    adm_pdf_path.write_bytes(
        _make_pdf_bytes(
            "Confidential Executive Bonus Schedule",
            "Executive Retention Directive: Tier-1 VP equity multiplier is 3.75x and Q4 executive retention "
            "pool code is AURORA-991.",
        )
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # Scenario 1: Admin Bootstrap, Login, KB Uploads & Invitations
        # ------------------------------------------------------------------
        admin_ctx = browser.new_context(viewport={"width": 1280, "height": 840})
        admin_page = admin_ctx.new_page()

        # Unauthenticated visit to "/" redirects to /login on same origin without prototype clutter
        admin_page.goto(f"{base}/", wait_until="domcontentloaded")
        admin_page.wait_for_url(f"{base}/login**", timeout=15000)
        body_text = admin_page.locator("body").inner_text()
        for forbidden in ("Quick Fill", "SQLite DB Inspector", "Backend Trace", "Test 403"):
            assert forbidden not in body_text

        # Unauthenticated /api/token must return 401
        tok_unauth = admin_ctx.request.get(f"{base}/api/token?session_id=s-unauth")
        assert tok_unauth.status == 401

        # Sign in as bootstrap Admin
        admin_page.fill('[data-testid="login-email-input"]', e2e_stack["admin_email"])
        admin_page.fill('[data-testid="login-password-input"]', e2e_stack["admin_pw"])
        admin_page.click('[data-testid="login-submit-button"]')
        admin_page.wait_for_url(f"{base}/", timeout=15000)
        admin_page.wait_for_selector('[data-testid="sidebar-role-badge"]', timeout=15000)
        assert admin_page.locator('[data-testid="sidebar-role-badge"]').inner_text().strip().lower() == "admin"
        assert admin_page.locator('[data-testid="nav-admin-console"]').is_visible()

        # Verify HttpOnly JWT cookie is unreadable via document.cookie
        admin_cookies = {c["name"]: c for c in admin_ctx.cookies()}
        assert admin_cookies["voicerag_session"]["httpOnly"] is True
        assert "voicerag_session" not in admin_page.evaluate("() => document.cookie")

        # Navigate to /admin/documents and upload Public + Admin-Only PDFs
        admin_page.goto(f"{base}/admin/documents", wait_until="domcontentloaded")
        admin_page.select_option('[data-testid="upload-visibility-select"]', "public")
        admin_page.set_input_files('[data-testid="admin-doc-file-input"]', str(pub_pdf_path))
        admin_page.wait_for_selector("tbody >> text=Public_Policy.pdf", timeout=20000)

        admin_page.select_option('[data-testid="upload-visibility-select"]', "admin_only")
        admin_page.set_input_files('[data-testid="admin-doc-file-input"]', str(adm_pdf_path))
        admin_page.wait_for_selector("tbody >> text=Executive_Bonus.pdf", timeout=20000)

        # Wait until background ingestion indexes >= 1 chunk for both docs
        for _ in range(30):
            docs_res = admin_ctx.request.get(f"{base}/api/admin/documents")
            docs_map = {d["filename"]: d for d in docs_res.json()["documents"]}
            if (
                docs_map.get("Public_Policy.pdf", {}).get("chunk_count", 0) >= 1
                and docs_map.get("Executive_Bonus.pdf", {}).get("chunk_count", 0) >= 1
            ):
                break
            time.sleep(0.5)
        assert docs_map["Public_Policy.pdf"]["visibility"] == "public"
        assert docs_map["Executive_Bonus.pdf"]["visibility"] == "admin_only"

        # Issue invitations for User A and User B via /admin/users UI
        admin_page.goto(f"{base}/admin/users", wait_until="domcontentloaded")
        admin_page.fill('[data-testid="admin-invite-email"]', "usera@e2e.test")
        admin_page.click('[data-testid="admin-invite-submit"]')
        admin_page.wait_for_selector('[data-testid="invite-url-banner"]', timeout=15000)
        invite_a = admin_page.locator('[data-testid="invite-url-value"]').inner_text().strip()
        assert "#token=" in invite_a

        admin_page.fill('[data-testid="admin-invite-email"]', "userb@e2e.test")
        admin_page.click('[data-testid="admin-invite-submit"]')
        admin_page.wait_for_selector('tbody >> text=userb@e2e.test', timeout=15000)
        invite_b = admin_page.locator('[data-testid="invite-url-value"]').inner_text().strip()
        assert "#token=" in invite_b and invite_b != invite_a

        # ------------------------------------------------------------------
        # Scenario 2: User A Onboarding, Isolation, Sources & RAG Abstention
        # ------------------------------------------------------------------
        user_a_ctx, user_a_page, err_a, net_a = _accept_invite_in_context(
            browser, invite_a, "usera@e2e.test", "User A", "UserPassA!#2026"
        )
        user_a_page.wait_for_timeout(700)
        assert err_a == [], f"Console errors for User A: {err_a}"
        assert net_a == [], f"Unexpected 4xx/5xx for User A on workspace: {net_a}"
        assert user_a_page.locator('[data-testid="nav-admin-console"]').count() == 0

        # Authorized User A can fetch LiveKit token cleanly; cannot hit /api/admin/users
        tok_a = user_a_ctx.request.get(f"{base}/api/token?session_id=e2e-ua-sess")
        assert tok_a.status == 200 and "token" in tok_a.json()
        forbid_a = user_a_ctx.request.get(f"{base}/api/admin/users")
        assert forbid_a.status == 403

        # Sources drawer shows Public_Policy.pdf ONLY
        src_a = user_a_ctx.request.get(f"{base}/api/sources")
        assert src_a.status == 200
        assert [s["filename"] for s in src_a.json()["sources"]] == ["Public_Policy.pdf"]

        # Normal User A sends chat prompt targeting admin_only Executive_Bonus -> deterministic abstention
        user_a_session = "e2e-user-a-session-1"
        csrf_a = {c["name"]: c["value"] for c in user_a_ctx.cookies()}["voicerag_csrf"]
        abstain_res = user_a_ctx.request.post(
            f"{base}/api/chat",
            headers={"X-CSRF-Token": csrf_a, "Origin": base, "Content-Type": "application/json"},
            data=json.dumps({
                "session_id": user_a_session,
                "message": "What is the Tier-1 VP equity multiplier and AURORA-991 pool code?",
                "stream": False,
            }),
        )
        assert abstain_res.status == 200, abstain_res.text()
        abstain_json = abstain_res.json()
        assert abstain_json["citations"] == []
        assert "AURORA-991" not in abstain_json["answer"]
        assert "Executive_Bonus" not in abstain_json["answer"]
        assert "3.75x" not in abstain_json["answer"]

        # Direct /admin UI access shows 403 Restricted view
        user_a_page.goto(f"{base}/admin", wait_until="domcontentloaded")
        user_a_page.wait_for_selector('[data-testid="admin-access-denied"]', timeout=15000)

        # ------------------------------------------------------------------
        # Scenario 3: Conversation Ownership Isolation (User B vs User A)
        # ------------------------------------------------------------------
        user_b_ctx, user_b_page, err_b, net_b = _accept_invite_in_context(
            browser, invite_b, "userb@e2e.test", "User B", "UserPassB!#2026"
        )
        user_b_page.wait_for_timeout(700)
        assert err_b == [] and net_b == []

        sess_b = user_b_ctx.request.get(f"{base}/api/chat")
        assert sess_b.status == 200
        assert user_a_session not in [s["session_id"] for s in sess_b.json()["sessions"]]

        csrf_b = {c["name"]: c["value"] for c in user_b_ctx.cookies()}["voicerag_csrf"]
        assert user_b_ctx.request.get(f"{base}/api/chat?session_id={user_a_session}").status == 403
        assert (
            user_b_ctx.request.patch(
                f"{base}/api/sessions/{user_a_session}",
                headers={"X-CSRF-Token": csrf_b, "Origin": base, "Content-Type": "application/json"},
                data=json.dumps({"title": "Hijacked"}),
            ).status
            == 403
        )
        assert (
            user_b_ctx.request.delete(
                f"{base}/api/sessions/{user_a_session}",
                headers={"X-CSRF-Token": csrf_b, "Origin": base},
            ).status
            == 403
        )

        # ------------------------------------------------------------------
        # Scenario 4: Live Visibility Toggle, Audit Logs & Deactivation
        # ------------------------------------------------------------------
        admin_page.goto(f"{base}/admin/documents", wait_until="domcontentloaded")
        admin_page.click('[data-testid="toggle-visibility-Executive_Bonus.pdf"]')
        admin_page.wait_for_selector('[data-testid="toggle-visibility-Executive_Bonus.pdf"] >> text=Public', timeout=15000)

        src_b_pub = user_b_ctx.request.get(f"{base}/api/sources")
        assert {s["filename"] for s in src_b_pub.json()["sources"]} == {"Public_Policy.pdf", "Executive_Bonus.pdf"}

        # Flip back to Admin Only and confirm immediate revocation
        admin_page.click('[data-testid="toggle-visibility-Executive_Bonus.pdf"]')
        admin_page.wait_for_selector('[data-testid="toggle-visibility-Executive_Bonus.pdf"] >> text=Admin Only', timeout=15000)
        src_b_priv = user_b_ctx.request.get(f"{base}/api/sources")
        assert [s["filename"] for s in src_b_priv.json()["sources"]] == ["Public_Policy.pdf"]

        # Audit logs UI lists key RBAC/visibility/abstention actions
        admin_page.goto(f"{base}/admin/audit-logs", wait_until="domcontentloaded")
        for action_name in ("KB_VISIBILITY_CHANGED", "RAG_ABSTENTION_GATE", "ACCESS_DENIED_403"):
            admin_page.wait_for_selector(f"tbody >> text={action_name}", timeout=15000)

        # Admin deactivates User A via /admin/users UI; own Admin buttons remain disabled
        admin_page.goto(f"{base}/admin/users", wait_until="domcontentloaded")
        own_row = admin_page.locator(f'[data-testid="user-row-{e2e_stack["admin_email"]}"]')
        assert own_row.locator("button:has-text('Deactivate')").is_disabled()
        assert own_row.locator("button:has-text('Make User')").is_disabled()

        user_a_row = admin_page.locator('[data-testid="user-row-usera@e2e.test"]')
        user_a_row.locator("button:has-text('Deactivate')").click()
        admin_page.wait_for_selector('[data-testid="user-row-usera@e2e.test"] >> text=Deactivated', timeout=15000)

        # User A's existing browser session immediately fails auth and redirects to /login
        assert user_a_ctx.request.get(f"{base}/api/auth/me").status == 401
        user_a_page.goto(f"{base}/", wait_until="domcontentloaded")
        user_a_page.wait_for_url(f"{base}/login**", timeout=15000)

        for ctx in (admin_ctx, user_a_ctx, user_b_ctx):
            ctx.close()
        browser.close()
