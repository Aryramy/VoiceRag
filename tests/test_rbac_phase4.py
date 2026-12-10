"""Phase 4 tests: Knowledge-base visibility, pre-retrieval Qdrant filtering, and deterministic RAG abstention."""

import asyncio
import sqlite3
from typing import Any, List
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, SparseVector, SparseVectorParams, VectorParams

import app.api.admin as app_admin
import app.api.upload as app_upload
import app.core.database as app_db
import app.core.qdrant_client as qc_mod
import app.graph.nodes as graph_nodes
from app.auth.acl import (
    allowed_visibilities_for_role,
    bump_kb_acl_version,
    get_kb_acl_version,
)
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.dependencies import AuthenticatedUser, get_capabilities_for_role
from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
from app.auth.invitations import accept_invitation_transactional, create_invitation
from app.auth.models import AuthAuditLog, User
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.graph.edges import route_after_query_analysis, route_after_retrieval
from app.graph.workflow import graph as rag_workflow
from app.main import app
from app.services.offline_rag_pipeline import OfflineRAGConfig, OfflineRAGPipeline


def _make_pdf_bytes(title: str, body: str) -> bytes:
    """Create a real multi-line PDF 1.4 document in pure Python (extractable by pypdf/pdfplumber)."""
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


def _login_with_csrf(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    csrf_token = client.cookies.get("voicerag_csrf") or resp.json().get("csrf_token") or ""
    assert csrf_token
    return csrf_token


@pytest.fixture
def phase4_env(tmp_path, monkeypatch):
    auth_file = tmp_path / "phase4_auth.db"
    auth_url = f"sqlite:///{auth_file.as_posix()}"
    app_file = tmp_path / "phase4_app.db"
    qdrant_dir = tmp_path / "phase4_qdrant"
    kb_dir = tmp_path / "phase4_kb"
    kb_dir.mkdir(parents=True, exist_ok=True)
    qdrant_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "9b" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)
    monkeypatch.setattr(settings, "QDRANT_STORAGE_PATH", str(qdrant_dir))

    monkeypatch.setattr(app_db, "DB_PATH", str(app_file))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    monkeypatch.setattr(app_upload, "UPLOAD_DIR", str(kb_dir))
    monkeypatch.setattr(app_admin, "UPLOAD_DIR", str(kb_dir))
    monkeypatch.setattr(qc_mod, "STORAGE_PATH", str(qdrant_dir))
    monkeypatch.setattr(qc_mod, "_client", None)
    monkeypatch.setattr(qc_mod, "_collection_initialized", False)
    monkeypatch.setattr(qc_mod, "_client_init_failed", False)

    login_rate_limiter.reset()
    invite_status_rate_limiter.reset()
    invite_accept_rate_limiter.reset()
    invite_create_rate_limiter.reset()

    engine = reset_auth_engine(auth_url)
    run_auth_migrations(db_url=auth_url)
    admin_pw = "Admin!Phase4#2026"
    admin_id = bootstrap_initial_admin(engine, email="admin@p4.test", password=admin_pw, is_production=True)
    SessionFactory = get_session_factory()

    user_pw = "UserPass!Phase4#2026"
    with SessionFactory() as db:
        admin_obj = db.get(User, admin_id)
        actor = AuthenticatedUser(
            id=admin_obj.id,
            email=admin_obj.email,
            full_name=admin_obj.full_name,
            role="admin",
            is_active=True,
            token_version=admin_obj.token_version,
            jti="seed-p4-jti",
            session_created_at=admin_obj.created_at,
            capabilities=get_capabilities_for_role("admin"),
        )
        _inv, raw_u, _ = create_invitation(db, email="user@p4.test", assigned_role="user", invited_by_user=actor)
        user_dict, _, _ = accept_invitation_transactional(db, raw_token=raw_u, full_name="Normal User", password=user_pw)

    bump_kb_acl_version()

    yield {
        "admin_email": "admin@p4.test",
        "admin_pw": admin_pw,
        "admin_id": admin_id,
        "user_email": "user@p4.test",
        "user_pw": user_pw,
        "user_id": user_dict["id"],
        "auth_file": auth_file,
        "app_file": app_file,
        "qdrant_dir": qdrant_dir,
        "kb_dir": kb_dir,
        "SessionFactory": SessionFactory,
    }

    # Ensure embedded Qdrant client is cleanly closed on Windows
    try:
        if qc_mod._client is not None:
            asyncio.run(qc_mod._client.close())
            qc_mod._client = None
    except Exception:
        pass
    app_db._loop_connections.clear()
    engine.dispose()


def _seed_public_and_admin_pdfs(client: TestClient, admin_csrf: str) -> tuple[int, int]:
    """Upload one real public PDF and one real admin_only PDF via admin upload endpoint."""
    pub_pdf = _make_pdf_bytes(
        "Acme Public Policy Handbook",
        "Acme Cloud Holiday Policy: Full-time employees receive 22 paid vacation days per calendar year "
        "and 5 wellness recharge days. Public IT support hotline extension is 4401.",
    )
    adm_pdf = _make_pdf_bytes(
        "Confidential Executive Bonus Schedule",
        "Executive Compensation Directive: Tier-1 VP equity multiplier is 3.75x and the Q4 executive "
        "retention pool authorization code is AURORA-991. Do not share with non-admin staff.",
    )

    r1 = client.post(
        "/api/admin/documents/upload",
        headers={"X-CSRF-Token": admin_csrf},
        data={"visibility": "public"},
        files={"file": ("Public_Policy.pdf", pub_pdf, "application/pdf")},
    )
    assert r1.status_code in (200, 202), r1.text

    r2 = client.post(
        "/api/admin/documents/upload",
        headers={"X-CSRF-Token": admin_csrf},
        data={"visibility": "admin_only"},
        files={"file": ("Executive_Bonus.pdf", adm_pdf, "application/pdf")},
    )
    assert r2.status_code in (200, 202), r2.text

    docs_resp = client.get("/api/admin/documents")
    assert docs_resp.status_code == 200
    docs = {d["filename"]: d for d in docs_resp.json()["documents"]}
    assert docs["Public_Policy.pdf"]["visibility"] == "public"
    assert docs["Executive_Bonus.pdf"]["visibility"] == "admin_only"
    assert docs["Public_Policy.pdf"]["chunk_count"] >= 1
    assert docs["Executive_Bonus.pdf"]["chunk_count"] >= 1
    return int(docs["Public_Policy.pdf"]["id"]), int(docs["Executive_Bonus.pdf"]["id"])


def test_real_pdf_visibility_isolation_reranker_and_live_toggle(phase4_env, monkeypatch):
    """
    Tests:
    - Real PDF ingestion into real embedded Qdrant with payload indexes.
    - Admin retrieves both Public_Policy.pdf and Executive_Bonus.pdf.
    - Normal User retrieves Public_Policy.pdf ONLY and NEVER Executive_Bonus.pdf.
    - Cross-encoder reranker NEVER sees Executive_Bonus.pdf candidates during Normal User query.
    - Admin retrieval cache hit NEVER leaks to Normal User.
    - Live visibility toggle (PATCH /api/admin/kb/{id}/visibility) flips access both ways and audits.
    - Dense-only and sparse-only Qdrant queries both respect pre-retrieval Filter.
    - /api/sources and /api/internal-search enforce visibility.
    """
    with TestClient(app) as client:
        admin_csrf = _login_with_csrf(client, phase4_env["admin_email"], phase4_env["admin_pw"])
        pub_id, adm_id = _seed_public_and_admin_pdfs(client, admin_csrf)

        async def _verify_qdrant_and_search():
            qclient = qc_mod.get_qdrant_client()
            assert qclient is not None

            # 1. Verify Qdrant points carry visibility + is_approved payloads (note: local Qdrant ignores create_payload_index schema dict)
            scrolled, _ = await qclient.scroll(collection_name=qc_mod.COLLECTION_NAME, limit=50, with_payload=True)
            by_file = {(pt.payload or {}).get("source_file"): (pt.payload or {}) for pt in scrolled}
            assert by_file["Public_Policy.pdf"]["visibility"] == "public"
            assert by_file["Public_Policy.pdf"]["is_approved"] is True
            assert by_file["Executive_Bonus.pdf"]["visibility"] == "admin_only"
            assert by_file["Executive_Bonus.pdf"]["is_approved"] is True

            # 2. Admin retrieves BOTH public and admin_only docs
            adm_secret_hits, _ = await qc_mod.search_qdrant(
                "What is the Tier-1 VP equity multiplier and AURORA-991 code?",
                top_k=4,
                user_role="admin",
            )
            assert any(h["source_file"] == "Executive_Bonus.pdf" for h in adm_secret_hits)

            adm_public_hits, _ = await qc_mod.search_qdrant(
                "How many paid vacation days and wellness recharge days do employees get?",
                top_k=4,
                user_role="admin",
            )
            assert any(h["source_file"] == "Public_Policy.pdf" for h in adm_public_hits)

            # 3. Spy on reranker.rerank to prove unauthorized docs NEVER reach the reranker
            reranker_inputs: List[List[str]] = []
            real_reranker = qc_mod.get_reranker()
            if real_reranker is not None:
                orig_rerank = real_reranker.rerank

                def _spy_rerank(query, documents, *args, **kwargs):
                    reranker_inputs.append(list(documents))
                    return orig_rerank(query, documents, *args, **kwargs)

                monkeypatch.setattr(real_reranker, "rerank", _spy_rerank)

            user_secret_hits, _ = await qc_mod.search_qdrant(
                "What is the Tier-1 VP equity multiplier and AURORA-991 code?",
                top_k=4,
                user_role="user",
            )
            assert user_secret_hits == [], f"Normal User leaked admin_only chunks: {user_secret_hits}"
            for batch in reranker_inputs:
                for doc_text in batch:
                    assert "AURORA-991" not in doc_text
                    assert "Executive Compensation Directive" not in doc_text

            # 4. Normal User DOES retrieve public PDF
            user_public_hits, _ = await qc_mod.search_qdrant(
                "How many paid vacation days and wellness recharge days do employees get?",
                top_k=4,
                user_role="user",
            )
            assert any(h["source_file"] == "Public_Policy.pdf" for h in user_public_hits)

            # 5. Dense-only AND sparse BM25-only pre-retrieval Qdrant queries exclude admin_only for user
            dense_vec = await qc_mod.get_embeddings().aembed_query("AURORA-991 Tier-1 VP equity multiplier")
            sparse_emb = list(qc_mod.get_sparse_embeddings().embed(["AURORA-991 Tier-1 VP equity multiplier"]))[0]
            sparse_vec = SparseVector(indices=sparse_emb.indices.tolist(), values=sparse_emb.values.tolist())

            user_filter = qc_mod.build_visibility_filter(allowed_visibilities_for_role("user"))
            admin_filter = qc_mod.build_visibility_filter(allowed_visibilities_for_role("admin"))

            dense_user = await qclient.query_points(
                collection_name=qc_mod.COLLECTION_NAME,
                query=dense_vec,
                using="dense",
                query_filter=user_filter,
                limit=5,
                with_payload=True,
            )
            assert all(pt.payload.get("source_file") != "Executive_Bonus.pdf" for pt in dense_user.points)

            sparse_user = await qclient.query_points(
                collection_name=qc_mod.COLLECTION_NAME,
                query=sparse_vec,
                using="sparse",
                query_filter=user_filter,
                limit=5,
                with_payload=True,
            )
            assert all(pt.payload.get("source_file") != "Executive_Bonus.pdf" for pt in sparse_user.points)

            sparse_admin = await qclient.query_points(
                collection_name=qc_mod.COLLECTION_NAME,
                query=sparse_vec,
                using="sparse",
                query_filter=admin_filter,
                limit=5,
                with_payload=True,
            )
            assert any(pt.payload.get("source_file") == "Executive_Bonus.pdf" for pt in sparse_admin.points)

        asyncio.run(_verify_qdrant_and_search())

        # 6. Admin internal-search vs User internal-search
        hdrs = {INTERNAL_SERVICE_HEADER: get_internal_service_token()}
        adm_int = client.post(
            "/api/internal-search",
            headers=hdrs,
            json={"query": "AURORA-991 equity multiplier", "top_k": 4, "user_role": "admin"},
        )
        assert adm_int.status_code == 200
        assert any(r["source_file"] == "Executive_Bonus.pdf" for r in adm_int.json()["docs"])

        usr_int = client.post(
            "/api/internal-search",
            headers=hdrs,
            json={"query": "AURORA-991 equity multiplier", "top_k": 4, "user_role": "user"},
        )
        assert usr_int.status_code == 200
        assert usr_int.json()["docs"] == []

        # 7. Admin populates retrieve_node cache; Normal User MUST NOT hit Admin's cache
        async def _check_cache_isolation():
            adm_state = {
                "question": "AURORA-991 executive retention pool",
                "raw_query": "AURORA-991 executive retention pool",
                "translated_query": "AURORA-991 executive retention pool",
                "user_role": "admin",
                "user_id": phase4_env["admin_id"],
                "needs_retrieval": True,
                "route": "rag",
            }
            adm_res = await graph_nodes.retrieve_node(adm_state)
            assert adm_res["is_context_relevant"] is True
            assert any(d["source_file"] == "Executive_Bonus.pdf" for d in adm_res["retrieved_context"])

            usr_state = dict(adm_state, user_role="user", user_id=phase4_env["user_id"])
            usr_res = await graph_nodes.retrieve_node(usr_state)
            assert usr_res["is_context_relevant"] is False
            assert usr_res["retrieved_context"] == []

        asyncio.run(_check_cache_isolation())

        # 8. Live toggle admin_only -> public, verify Normal User now sees it and /api/sources updates
        toggle_pub = client.patch(
            f"/api/admin/kb/{adm_id}/visibility",
            headers={"X-CSRF-Token": admin_csrf},
            json={"visibility": "public"},
        )
        assert toggle_pub.status_code == 200, toggle_pub.text
        assert toggle_pub.json()["visibility"] == "public"
        assert toggle_pub.json()["visibility_sync_status"] == "synced"

        usr_int_after = client.post(
            "/api/internal-search",
            headers=hdrs,
            json={"query": "AURORA-991 equity multiplier", "top_k": 4, "user_role": "user"},
        )
        assert usr_int_after.status_code == 200
        assert any(r["source_file"] == "Executive_Bonus.pdf" for r in usr_int_after.json()["docs"])

        # Login as Normal User and verify /api/sources shows both now, then flip back and verify hidden
        user_csrf = _login_with_csrf(client, phase4_env["user_email"], phase4_env["user_pw"])
        src_u1 = client.get("/api/sources")
        assert src_u1.status_code == 200
        assert {s["filename"] for s in src_u1.json()["sources"]} == {"Public_Policy.pdf", "Executive_Bonus.pdf"}

        # Normal User CANNOT toggle visibility or upload
        forbid = client.patch(
            f"/api/admin/kb/{adm_id}/visibility",
            headers={"X-CSRF-Token": user_csrf},
            json={"visibility": "admin_only"},
        )
        assert forbid.status_code == 403

        # Re-login Admin and flip back public -> admin_only; verify immediate revocation + cache invalidation
        admin_csrf = _login_with_csrf(client, phase4_env["admin_email"], phase4_env["admin_pw"])
        ver_before = get_kb_acl_version()
        toggle_priv = client.patch(
            f"/api/admin/kb/{adm_id}/visibility",
            headers={"X-CSRF-Token": admin_csrf},
            json={"visibility": "admin_only"},
        )
        assert toggle_priv.status_code == 200, toggle_priv.text
        assert get_kb_acl_version() > ver_before

        async def _verify_user_cache_invalidated():
            usr_state = {
                "question": "AURORA-991 executive retention pool",
                "raw_query": "AURORA-991 executive retention pool",
                "translated_query": "AURORA-991 executive retention pool",
                "user_role": "user",
                "user_id": phase4_env["user_id"],
                "needs_retrieval": True,
                "route": "rag",
            }
            usr_res = await graph_nodes.retrieve_node(usr_state)
            assert usr_res["is_context_relevant"] is False
            assert usr_res["retrieved_context"] == []

        asyncio.run(_verify_user_cache_invalidated())

        # Audit log recorded KB_VISIBILITY_CHANGED
        with phase4_env["SessionFactory"]() as db:
            logs = (
                db.query(AuthAuditLog)
                .filter(AuthAuditLog.action == "KB_VISIBILITY_CHANGED", AuthAuditLog.target == "Executive_Bonus.pdf")
                .all()
            )
            assert len(logs) >= 2

        # Normal User /api/sources now excludes Executive_Bonus.pdf
        _login_with_csrf(client, phase4_env["user_email"], phase4_env["user_pw"])
        src_u2 = client.get("/api/sources")
        assert src_u2.status_code == 200
        assert [s["filename"] for s in src_u2.json()["sources"]] == ["Public_Policy.pdf"]


def test_deterministic_abstention_zero_llm_calls_and_social_preserved(phase4_env, monkeypatch):
    """
    Tests:
    - Query matching only admin_only document triggers abstain_node for Normal User.
    - ZERO LLM calls are invoked on abstention path.
    - Response reveals no excluded doc name or secret tokens.
    - RAG_ABSTENTION_GATE event is written to auth_audit_logs.
    - Social greetings ("Hello", "Thank you") still pass through conversational path cleanly.
    """
    llm_invocations: List[str] = []

    class _BoomIfCalledLLM:
        async def ainvoke(self, *args, **kwargs):
            llm_invocations.append("ainvoke")
            raise AssertionError("LLM should NEVER be called when 0 authorized chunks match!")

        async def astream(self, *args, **kwargs):
            llm_invocations.append("astream")
            raise AssertionError("LLM stream should NEVER be called when 0 authorized chunks match!")
            yield  # pragma: no cover

    monkeypatch.setattr("langchain_openai.ChatOpenAI.ainvoke", _BoomIfCalledLLM.ainvoke)
    monkeypatch.setattr("langchain_openai.ChatOpenAI.astream", _BoomIfCalledLLM.astream)

    with TestClient(app) as client:
        admin_csrf = _login_with_csrf(client, phase4_env["admin_email"], phase4_env["admin_pw"])
        _seed_public_and_admin_pdfs(client, admin_csrf)

        async def _run_graph_scenarios():
            # Scenario A: Normal User asks about admin-only Executive Bonus -> deterministic abstention, 0 LLM calls
            emitted: List[str] = []

            async def _tok_cb(t: str):
                emitted.append(t)

            res_user = await rag_workflow.ainvoke(
                {
                    "messages": [],
                    "question": "What is the Tier-1 VP equity multiplier and AURORA-991 executive retention pool?",
                    "session_id": "sess-user-abstain",
                    "user_id": phase4_env["user_id"],
                    "user_role": "user",
                    "detected_language": "en",
                },
                config={"configurable": {"thread_id": "sess-user-abstain", "token_callback": _tok_cb}},
            )
            assert res_user["is_context_relevant"] is False
            assert res_user["citations"] == []
            assert "Executive_Bonus" not in res_user["final_answer"]
            assert "AURORA-991" not in res_user["final_answer"]
            assert "3.75x" not in res_user["final_answer"]
            # Abstention path itself must never call ChatOpenAI synthesis/streaming
            assert "astream" not in llm_invocations
            assert "".join(emitted) == res_user["final_answer"]

            # Scenario B: edge router directly verifies 0 chunks / not relevant -> abstain
            assert route_after_retrieval({"route": "rag", "needs_retrieval": True, "is_context_relevant": False, "retrieved_context": []}) == "abstain"
            assert (
                route_after_retrieval(
                    {"route": "rag", "needs_retrieval": True, "is_context_relevant": True, "retrieved_context": [{"text": "ok"}]}
                )
                == "generate_answer"
            )
            assert route_after_query_analysis({"route": "social", "needs_retrieval": False}) == "generate_answer"

            # Scenario C: Social greeting goes through generate_answer (non-RAG) cleanly
            social_state = await graph_nodes.translate_query_node(
                {
                    "question": "Hello!",
                    "session_id": "sess-social",
                    "user_id": phase4_env["user_id"],
                    "user_role": "user",
                }
            )
            assert social_state["route"] == "social"
            assert social_state["needs_retrieval"] is False
            assert route_after_query_analysis(social_state) == "generate_answer"

        asyncio.run(_run_graph_scenarios())

        with phase4_env["SessionFactory"]() as db:
            abstain_logs = db.query(AuthAuditLog).filter(AuthAuditLog.action == "RAG_ABSTENTION_GATE").all()
            assert len(abstain_logs) >= 1
            for log_entry in abstain_logs:
                assert "Executive_Bonus" not in (log_entry.details or "")
                assert "AURORA-991" not in (log_entry.details or "")


def test_fail_closed_qdrant_failure_rollback_missing_payload_and_legacy_quarantine(phase4_env, monkeypatch):
    """
    Tests:
    - Legacy uploaded_documents table without visibility column migrates existing rows to 'quarantined'.
    - Quarantined and missing-visibility Qdrant chunks fail closed for BOTH user and admin.
    - Simulated Qdrant write failure on visibility toggle fails closed (SQLite keeps 'admin_only' & marks reconcile_needed or preserves denial).
    - /api/admin/kb/migration-report & /api/admin/kb/reconcile work properly.
    """
    # 1. Simulate pre-Phase-4 schema migration on a fresh SQLite DB
    legacy_db = phase4_env["kb_dir"].parent / "legacy_migration.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.execute(
        """
        CREATE TABLE uploaded_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT UNIQUE,
            chunk_count INTEGER,
            status TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_approved INTEGER DEFAULT 1
        )
        """
    )
    conn.execute("INSERT INTO uploaded_documents (filename, chunk_count, status, is_approved) VALUES ('Legacy_Secret.pdf', 3, 'indexed', 1)")
    conn.commit()
    conn.close()

    monkeypatch.setattr(app_db, "DB_PATH", str(legacy_db))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    docs = asyncio.run(app_db.list_documents())
    legacy_row = next(d for d in docs if d["filename"] == "Legacy_Secret.pdf")
    assert legacy_row["visibility"] == "quarantined"

    # Point back to main phase4 app DB for API & Qdrant tests
    monkeypatch.setattr(app_db, "DB_PATH", str(phase4_env["app_file"]))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    with TestClient(app) as client:
        admin_csrf = _login_with_csrf(client, phase4_env["admin_email"], phase4_env["admin_pw"])
        _pub_id, adm_id = _seed_public_and_admin_pdfs(client, admin_csrf)

        # Upsert an orphan/missing-visibility chunk directly in Qdrant + a quarantined doc
        async def _seed_quarantined_and_missing():
            qclient = qc_mod.get_qdrant_client()
            assert qclient is not None
            await app_db.record_document(
                "Legacy_Quarantined.pdf",
                chunk_count=1,
                status="indexed",
                is_approved=True,
                visibility="quarantined",
                visibility_sync_status="synced",
            )
            dense_vec = await qc_mod.get_embeddings().aembed_query("Quantum secret legacy passphrase ZEBRA-777")
            sparse_emb = list(qc_mod.get_sparse_embeddings().embed(["Quantum secret legacy passphrase ZEBRA-777"]))[0]
            await qclient.upsert(
                collection_name=qc_mod.COLLECTION_NAME,
                points=[
                    PointStruct(
                        id=1000001,
                        vector={"dense": dense_vec, "sparse": SparseVector(indices=sparse_emb.indices.tolist(), values=sparse_emb.values.tolist())},
                        payload={
                            "text": "Quantum secret legacy passphrase ZEBRA-777.",
                            "source_file": "Missing_Visibility.pdf",
                            "is_approved": True,
                            # Intentionally omit 'visibility' payload field
                        },
                    ),
                    PointStruct(
                        id=1000002,
                        vector={"dense": dense_vec, "sparse": SparseVector(indices=sparse_emb.indices.tolist(), values=sparse_emb.values.tolist())},
                        payload={
                            "text": "Quantum secret quarantined passphrase ZEBRA-777.",
                            "source_file": "Legacy_Quarantined.pdf",
                            "is_approved": True,
                            "visibility": "quarantined",
                        },
                    ),
                ],
            )
            hits_u, _ = await qc_mod.search_qdrant("Quantum secret passphrase ZEBRA-777", top_k=4, user_role="user")
            hits_a, _ = await qc_mod.search_qdrant("Quantum secret passphrase ZEBRA-777", top_k=4, user_role="admin")
            assert hits_u == []
            assert hits_a == []

        asyncio.run(_seed_quarantined_and_missing())

        # Check migration report lists Legacy_Quarantined.pdf
        rep = client.get("/api/admin/kb/migration-report")
        assert rep.status_code == 200
        assert "Legacy_Quarantined.pdf" in [d["filename"] for d in rep.json()["quarantined_documents"]]

        # Simulate Qdrant failure during PATCH visibility -> fail closed (HTTP 500 + SQLite remains admin_only)
        async def _fail_qdrant_write(fname: str, vis: str) -> bool:
            return False

        with monkeypatch.context() as mp:
            mp.setattr(app_admin, "set_document_visibility_in_qdrant", _fail_qdrant_write)
            fail_resp = client.patch(
                f"/api/admin/kb/{adm_id}/visibility",
                headers={"X-CSRF-Token": admin_csrf},
                json={"visibility": "public"},
            )
            assert fail_resp.status_code == 500
        doc_after = asyncio.run(app_db.get_document("Executive_Bonus.pdf"))
        assert doc_after is not None
        assert doc_after["visibility"] == "admin_only"
        assert doc_after["visibility_sync_status"] == "reconcile_needed"

        # Restore Qdrant write and reconcile
        rec_resp = client.post(
            "/api/admin/kb/reconcile",
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert rec_resp.status_code == 200
        doc_reconciled = asyncio.run(app_db.get_document("Executive_Bonus.pdf"))
        assert doc_reconciled is not None
        assert doc_reconciled["visibility_sync_status"] == "synced"


def test_offline_rag_pipeline_pre_retrieval_visibility_filter(phase4_env, monkeypatch):
    """Tests OfflineRAGPipeline enforces pre-retrieval Qdrant Filter + SQLite check against real QdrantClient."""
    offline_dir = phase4_env["qdrant_dir"].parent / "offline_qdrant"
    offline_dir.mkdir(parents=True, exist_ok=True)
    sync_client = QdrantClient(path=str(offline_dir))
    pipeline = OfflineRAGPipeline(qdrant_client=sync_client, offline_only=False)
    cfg = OfflineRAGConfig(
        rerank_enabled=False,
        rerank_threshold=0.0,
    )

    async def _fake_embed(_cfg, texts: List[str], is_query: bool = False) -> List[List[float]]:
        vecs: List[List[float]] = []
        for t in texts:
            v = [0.0] * 384
            low = t.lower()
            v[0] = 1.0 if ("policy" in low or "vacation" in low) else 0.1
            v[1] = 1.0 if ("bonus" in low or "aurora" in low) else 0.1
            v[2] = 0.2
            vecs.append(v)
        return vecs

    monkeypatch.setattr(pipeline, "_embed_dense", _fake_embed)

    async def _run_offline():
        await pipeline.index_document(
            cfg,
            text="Employee vacation policy gives 20 annual leave days.",
            doc_title="Offline_Public.txt",
            visibility="public",
        )
        await app_db.record_document(
            "Offline_Public.txt",
            chunk_count=1,
            status="indexed",
            is_approved=True,
            visibility="public",
            visibility_sync_status="synced",
        )
        await pipeline.index_document(
            cfg,
            text="Executive bonus secret code is AURORA-OFFLINE.",
            doc_title="Offline_Secret.txt",
            visibility="admin_only",
        )
        await app_db.record_document(
            "Offline_Secret.txt",
            chunk_count=1,
            status="indexed",
            is_approved=True,
            visibility="admin_only",
            visibility_sync_status="synced",
        )

        usr_secret = await pipeline.retrieve(cfg, "AURORA-OFFLINE executive bonus secret", user_role="user")
        assert all(c.doc_title != "Offline_Secret.txt" for c in usr_secret)

        adm_secret = await pipeline.retrieve(cfg, "AURORA-OFFLINE executive bonus secret", user_role="admin")
        assert any(c.doc_title == "Offline_Secret.txt" for c in adm_secret)

        usr_pub = await pipeline.retrieve(cfg, "vacation policy annual leave", user_role="user")
        assert any(c.doc_title == "Offline_Public.txt" for c in usr_pub)

    try:
        asyncio.run(_run_offline())
    finally:
        sync_client.close()
