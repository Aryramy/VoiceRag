"""Comprehensive tests for Phase 1 Multi-Format Document Ingestion, Delta Sync, Rollback & Privacy Gate."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

import app.api.admin as app_admin
import app.api.upload as app_upload
import app.core.database as app_db
import app.core.delta_sync as delta_sync_mod
import app.core.qdrant_client as qc_mod
from app.auth.acl import bump_kb_acl_version
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import get_session_factory, reset_auth_engine
from app.auth.dependencies import AuthenticatedUser, get_capabilities_for_role
from app.auth.invitations import accept_invitation_transactional, create_invitation
from app.auth.models import AuthAuditLog, User
from app.auth.rate_limit import (
    invite_accept_rate_limiter,
    invite_create_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.config import settings
from app.core.document_parser import (
    DocumentValidationError,
    ParsedSegment,
    chunk_parsed_segments,
    parse_document,
    validate_upload_bytes,
)
from app.core.persona_compiler import AgentPersona, compile_system_prompt
from app.main import app


def _make_digital_pdf_bytes(title: str, body: str) -> bytes:
    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines = [title, ""] + [line.strip() for line in body.splitlines() if line.strip()]
    ops = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
    for idx, ln in enumerate(lines):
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


def _make_scanned_pdf_bytes() -> bytes:
    """Create a pure-image PDF (zero extractable text stream) via Pillow."""
    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PDF")
    return buf.getvalue()


def _make_docx_bytes(heading: str, paragraph: str, table_rows: list[list[str]]) -> bytes:
    doc = docx.Document()
    doc.add_heading(heading, level=1)
    doc.add_paragraph(paragraph)
    tbl = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
    for r_i, row in enumerate(table_rows):
        for c_i, val in enumerate(row):
            tbl.cell(r_i, c_i).text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes(sheet_name: str, headers: list[str], rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_pptx_bytes(slides: list[tuple[str, str, str]]) -> bytes:
    prs = Presentation()
    layout = prs.slide_layouts[1]
    for title, body, notes in slides:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _inject_xxe_into_xlsx(xlsx_bytes: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = (
                    b'<?xml version="1.0" encoding="UTF-8"?>\n'
                    b'<!DOCTYPE foo [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>\n'
                    + data.split(b"?>", 1)[-1].lstrip()
                )
            zout.writestr(item, data)
    return out.getvalue()


def _make_zip_bomb_ooxml_bytes() -> bytes:
    """Create a valid-looking OOXML .docx container whose single member expands well beyond 200 MB."""
    out = io.BytesIO()
    big_blob = b"A" * (210 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("[Content_Types].xml", b"<Types></Types>")
        zout.writestr("word/document.xml", big_blob)
    return out.getvalue()


@pytest.fixture
def multiformat_env(tmp_path, monkeypatch):
    auth_file = tmp_path / "mf_auth.db"
    auth_url = f"sqlite:///{auth_file.as_posix()}"
    app_file = tmp_path / "mf_app.db"
    qdrant_dir = tmp_path / "mf_qdrant"
    kb_dir = tmp_path / "mf_kb"
    kb_dir.mkdir(parents=True, exist_ok=True)
    qdrant_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "ab" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "CSRF_PROTECTION_ENABLED", True)
    monkeypatch.setattr(settings, "QDRANT_STORAGE_PATH", str(qdrant_dir))
    monkeypatch.setattr(settings, "ENABLE_DOCUMENT_OCR", False)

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
    admin_pw = "Admin!MF#2026"
    admin_id = bootstrap_initial_admin(engine, email="admin@mf.test", password=admin_pw, is_production=True)
    SessionFactory = get_session_factory()

    user_pw = "User!MF#2026"
    with SessionFactory() as db:
        admin_obj = db.get(User, admin_id)
        actor = AuthenticatedUser(
            id=admin_obj.id,
            email=admin_obj.email,
            full_name=admin_obj.full_name,
            role="admin",
            is_active=True,
            token_version=admin_obj.token_version,
            jti="seed-mf-jti",
            session_created_at=admin_obj.created_at,
            capabilities=get_capabilities_for_role("admin"),
        )
        _inv, raw_u, _ = create_invitation(db, email="user@mf.test", assigned_role="user", invited_by_user=actor)
        accept_invitation_transactional(db, raw_token=raw_u, full_name="Clinic Staff", password=user_pw)

    bump_kb_acl_version()
    yield {
        "admin_email": "admin@mf.test",
        "admin_pw": admin_pw,
        "user_email": "user@mf.test",
        "user_pw": user_pw,
        "app_file": app_file,
        "kb_dir": kb_dir,
        "qdrant_dir": qdrant_dir,
        "SessionFactory": SessionFactory,
    }

    try:
        if qc_mod._client is not None:
            asyncio.run(qc_mod._client.close())
            qc_mod._client = None
    except Exception:
        pass
    app_db._loop_connections.clear()
    engine.dispose()


def _internal_search(client: TestClient, query: str, *, user_role: str = "user", is_local_llm: bool = False):
    from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
    res = client.post(
        "/api/internal-search",
        headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
        json={"query": query, "top_k": 4, "user_role": user_role, "is_local_llm": is_local_llm},
    )
    assert res.status_code == 200, res.text
    return res.json()["docs"]
def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    csrf = client.cookies.get("voicerag_csrf") or r.json().get("csrf_token")
    assert csrf
    return csrf


def test_zero_pymupdf_in_environment_and_repo():
    assert importlib.util.find_spec("pymupdf") is None
    assert importlib.util.find_spec("pymupdf4llm") is None
    assert importlib.util.find_spec("fitz") is None
    req_txt = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(encoding="utf-8")
    assert "pymupdf" not in req_txt.lower()


def test_parsers_pdf_docx_xlsx_csv_pptx_md(tmp_path):
    # 1. Digital PDF
    pdf_p = tmp_path / "clinic_hours.pdf"
    pdf_p.write_bytes(_make_digital_pdf_bytes("Riverside Clinic Schedule", "Open Monday to Friday 08:00-18:00."))
    res_pdf = asyncio.run(parse_document(str(pdf_p)))
    assert res_pdf.format_type == "pdf"
    assert not res_pdf.needs_ocr
    assert any("08:00-18:00" in s.text for s in res_pdf.segments)
    assert res_pdf.segments[0].source_locator == "Page 1"

    # 2. DOCX (heading + Markdown table)
    docx_p = tmp_path / "retainer.docx"
    docx_p.write_bytes(_make_docx_bytes("Legal Fees", "Standard consultation fee is $250.", [["Tier", "Hourly"], ["Partner", "$450"]]))
    res_docx = asyncio.run(parse_document(str(docx_p)))
    assert res_docx.format_type == "docx"
    assert any("Legal Fees" in s.section_path for s in res_docx.segments)
    assert any("| Partner | $450 |" in s.text for s in res_docx.segments)

    # 3. XLSX (repeated sheet & header across row chunks)
    rows = [[f"SVC-{i:03d}", f"Treatment {i}", f"${100 + i}", "Included consultation and follow-up visit notes for patient billing."] for i in range(1, 70)]
    xlsx_p = tmp_path / "services_pricing.xlsx"
    xlsx_p.write_bytes(_make_xlsx_bytes("Clinic Menu", ["Code", "Service", "Price", "Notes"], rows))
    res_xlsx = asyncio.run(parse_document(str(xlsx_p)))
    assert res_xlsx.format_type == "xlsx"
    assert len(res_xlsx.segments) >= 2
    for seg in res_xlsx.segments:
        assert "Sheet: 'Clinic Menu'" in seg.text
        assert "| Code | Service | Price | Notes |" in seg.text
        assert "Sheet 'Clinic Menu', Rows " in seg.source_locator

    # 4. CSV (repeated headers across row chunks)
    csv_p = tmp_path / "menu.csv"
    csv_lines = ["Item,Category,Price,Description"] + [
        f"Dish_{i},Main,${15+i},Chef specialty prepared fresh daily with seasonal ingredients."
        for i in range(1, 60)
    ]
    csv_p.write_text("\n".join(csv_lines), encoding="utf-8")
    res_csv = asyncio.run(parse_document(str(csv_p)))
    assert res_csv.format_type == "csv"
    assert len(res_csv.segments) >= 2
    for seg in res_csv.segments:
        assert "| Item | Category | Price | Description |" in seg.text

    # 5. PPTX (Slide N + speaker notes)
    pptx_p = tmp_path / "onboarding.pptx"
    pptx_p.write_bytes(_make_pptx_bytes([("Property Tour", "Show amenities first.", "Mention rooftop gym access.")]))
    res_pptx = asyncio.run(parse_document(str(pptx_p)))
    assert res_pptx.format_type == "pptx"
    assert res_pptx.segments[0].source_locator == "Slide 1"
    assert "rooftop gym access" in res_pptx.segments[0].text

    # 6. Markdown preserving fenced code block containing `#`
    md_p = tmp_path / "runbook.md"
    md_p.write_text(
        "# Deployment Guide\n\nRun check:\n\n```bash\n# This hash must not split headings\necho deploy_ok\n```\n",
        encoding="utf-8",
    )
    res_md = asyncio.run(parse_document(str(md_p)))
    assert res_md.format_type == "md"
    chunks = chunk_parsed_segments(res_md.segments)
    assert any("# This hash must not split headings" in c["text"] and "echo deploy_ok" in c["text"] for c in chunks)


def test_security_guards_reject_legacy_xxe_zipbomb_and_flag_needs_ocr(multiformat_env):
    with TestClient(app) as client:
        csrf = _login(client, multiformat_env["admin_email"], multiformat_env["admin_pw"])

        # Legacy .doc/.xls/.ppt rejected with 400
        for bad_name in ("legacy.doc", "legacy.xls", "legacy.ppt"):
            r = client.post(
                "/api/admin/documents/upload",
                headers={"X-CSRF-Token": csrf},
                files={"file": (bad_name, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1payload", "application/octet-stream")},
            )
            assert r.status_code == 400, r.text
            assert "not supported" in r.json()["detail"].lower()

        # Spoofed extension rejected with 400
        r_spoof = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("fake.png", b"<html><script>alert(1)</script></html>", "image/png")},
        )
        assert r_spoof.status_code == 400

        # XXE / Billion-laughs XML entity expansion inside .xlsx blocked by defusedxml check
        clean_xlsx = _make_xlsx_bytes("Fees", ["Name", "Fee"], [["Consult", "$100"]])
        evil_xlsx = _inject_xxe_into_xlsx(clean_xlsx)
        with pytest.raises(DocumentValidationError):
            validate_upload_bytes("evil.xlsx", evil_xlsx)
        r_xxe = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("evil.xlsx", evil_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_xxe.status_code == 400

        # ZIP-bomb > 200 MB uncompressed rejected with 400
        bomb_docx = _make_zip_bomb_ooxml_bytes()
        r_bomb = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("bomb.docx", bomb_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert r_bomb.status_code == 400

        # Blank/scanned PDF with OCR disabled returns needs_ocr cleanly (never silently indexed with 0 chunks)
        scanned_pdf = _make_scanned_pdf_bytes()
        r_scan = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"visibility": "public"},
            files={"file": ("scan_only.pdf", scanned_pdf, "application/pdf")},
        )
        assert r_scan.status_code in (200, 202), r_scan.text
        docs = {d["filename"]: d for d in client.get("/api/admin/documents").json()["documents"]}
        assert docs["scan_only.pdf"]["version_status"] == "needs_ocr"
        assert docs["scan_only.pdf"]["chunk_count"] == 0


def test_delta_sync_hash_shortcircuit_rename_rollback_and_failure_isolation(multiformat_env, monkeypatch):
    with TestClient(app) as client:
        csrf = _login(client, multiformat_env["admin_email"], multiformat_env["admin_pw"])

        # Upload v1 multi-section Markdown price list (3 distinct sections/chunks)
        v1_md = (
            "# Dental Implants\n\n"
            "Standard titanium dental implant package costs $2,400 including crown.\n\n"
            "# Teeth Whitening\n\n"
            "In-clinic laser whitening treatment costs $350 per session.\n\n"
            "# Emergency Care\n\n"
            "Same-day urgent exam fee is $120 for registered patients.\n"
        ).encode("utf-8")

        r1 = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"visibility": "public"},
            files={"file": ("Pricing_2026.md", v1_md, "text/markdown")},
        )
        assert r1.status_code in (200, 202), r1.text
        docs = {d["filename"]: d for d in client.get("/api/admin/documents").json()["documents"]}
        fam_id = docs["Pricing_2026.md"]["doc_family_id"]
        assert docs["Pricing_2026.md"]["doc_version"] == 1
        assert docs["Pricing_2026.md"]["chunk_count"] == 3

        # 1. Identical re-upload -> file_sha256 short-circuit with 0 embeddings burned
        embed_calls = []
        orig_embed = delta_sync_mod._embed_batch

        async def _spy_embed(texts, *, strict_local_only):
            embed_calls.append(list(texts))
            return await orig_embed(texts, strict_local_only=strict_local_only)

        monkeypatch.setattr(delta_sync_mod, "_embed_batch", _spy_embed)

        r_same = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"visibility": "public"},
            files={"file": ("Pricing_2026.md", v1_md, "text/markdown")},
        )
        assert r_same.status_code in (200, 202)
        assert r_same.json()["status"] == "unchanged"
        assert embed_calls == []

        # 2. Minor edit (change ONLY Teeth Whitening price from $350 -> $425) + rename to Pricing_2027.md -> only 1 chunk re-embedded!
        v2_md = v1_md.replace(b"$350 per session", b"$425 per session")
        r_v2 = client.post(
            f"/api/admin/documents/{fam_id}/versions",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("Pricing_2027.md", v2_md, "text/markdown")},
        )
        assert r_v2.status_code == 200, r_v2.text
        v2_data = r_v2.json()
        assert v2_data["doc_version"] == 2
        assert v2_data["reused_chunks"] == 2
        assert v2_data["embedded_chunks"] == 1
        assert v2_data["deleted_chunks"] == 1
        assert len(embed_calls) == 1 and len(embed_calls[0]) == 1 and "$425 per session" in embed_calls[0][0]

        # Verify zero stale $350 chunks remain in search results and source_file/doc_version synced on reused chunks
        hits = _internal_search(client, "How much is teeth whitening and titanium dental implant?", user_role="user")
        joined = "\n".join(h["text"] for h in hits)
        assert "$425" in joined
        assert "$350" not in joined
        assert all(h["doc_version"] == 2 for h in hits)
        assert all(h["source_file"] == "Pricing_2027.md" for h in hits)

        # 3. Simulated mid-upload failure leaves v2 intact & searchable with zero staged v3 leaks
        async def _fail_embed(texts, *, strict_local_only):
            raise RuntimeError("Simulated embedder crash")

        monkeypatch.setattr(delta_sync_mod, "_embed_batch", _fail_embed)
        v3_bad = v2_md.replace(b"$425", b"$999")
        r_fail = client.post(
            f"/api/admin/documents/{fam_id}/versions",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("Pricing_Bad.md", v3_bad, "text/markdown")},
        )
        assert r_fail.status_code == 200
        assert r_fail.json()["status"] == "failed"

        hits_after_fail = _internal_search(client, "How much is teeth whitening?", user_role="user")
        joined_fail = "\n".join(h["text"] for h in hits_after_fail)
        assert "$425" in joined_fail
        assert "$999" not in joined_fail

        # 4. Rollback to v1 restores $350 as active v4 cleanly and logs DOCUMENT_VERSION_ROLLED_BACK
        monkeypatch.setattr(delta_sync_mod, "_embed_batch", orig_embed)
        r_rb = client.post(
            f"/api/admin/documents/{fam_id}/versions/1/rollback",
            headers={"X-CSRF-Token": csrf},
        )
        assert r_rb.status_code == 200, r_rb.text
        assert r_rb.json()["doc_version"] == 4
        assert r_rb.json()["filename"] == "Pricing_2026.md"

        hits_rb = _internal_search(client, "How much is teeth whitening?", user_role="user")
        joined_rb = "\n".join(h["text"] for h in hits_rb)
        assert "$350" in joined_rb
        assert "$425" not in joined_rb

        with multiformat_env["SessionFactory"]() as db:
            actions = [r.action for r in db.query(AuthAuditLog).all()]
            assert "DOCUMENT_VERSION_UPLOADED" in actions
            assert "DOCUMENT_VERSION_ROLLED_BACK" in actions


def test_strict_local_only_gate_and_persona_freshness_rule(multiformat_env):
    with TestClient(app) as client:
        csrf = _login(client, multiformat_env["admin_email"], multiformat_env["admin_pw"])

        patient_md = b"# Patient Intake\n\nSensitive HIPAA record token LOCAL-CLINIC-7781 for Patient Doe.\n"
        r = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"visibility": "public", "strict_local_only": "true"},
            files={"file": ("HIPAA_Note.md", patient_md, "text/markdown")},
        )
        assert r.status_code in (200, 202), r.text

        # Cloud LLM (is_local_llm=False) MUST exclude strict_local_only documents
        cloud_hits = _internal_search(client, "LOCAL-CLINIC-7781 Patient Doe", user_role="admin", is_local_llm=False)
        assert cloud_hits == []

        # Local Ollama (is_local_llm=True) retrieves strict_local_only documents cleanly
        local_hits = _internal_search(client, "LOCAL-CLINIC-7781 Patient Doe", user_role="admin", is_local_llm=True)
        assert any("LOCAL-CLINIC-7781" in h["text"] for h in local_hits)

        # Prompt freshness rule present in text, live, and compact Layer 3 prompts
        p = AgentPersona()
        for mode in ("text", "voice", "live"):
            prompt = compile_system_prompt(p, mode)
            assert "newly retrieved document version as authoritative" in prompt
        assert "newly retrieved document version as authoritative" in compile_system_prompt(p, "text", compact=True)


def test_indexing_transitions_and_block_zero_chunk_approval(multiformat_env):
    import app.api.chat as _chat_mod  # ensure app loaded cleanly
    _ = _chat_mod
    fam_idx = "fam-indexing-check-01"
    row_id = asyncio.run(
        app_db.insert_staging_document_version(
            filename="in_flight_scan.pdf",
            visibility="public",
            doc_family_id=fam_idx,
            display_name="in_flight_scan",
            doc_version=1,
            file_sha256="deadbeef" * 8,
            format_type="pdf",
            stored_path=f".versions/{fam_idx}/v1_in_flight_scan.pdf",
            strict_local_only=False,
            is_approved=0,
            version_status="indexing",
            status="indexing",
        )
    )
    assert row_id > 0

    with TestClient(app) as client:
        csrf = _login(client, multiformat_env["admin_email"], multiformat_env["admin_pw"])

        # Indexing doc starts unapproved & 0 chunks, and cannot be prematurely approved
        docs_res = client.get("/api/admin/documents")
        assert docs_res.status_code == 200
        matched = [d for d in docs_res.json()["documents"] if d.get("doc_family_id") == fam_idx]
        assert len(matched) == 1
        assert matched[0]["version_status"] == "indexing"
        assert int(matched[0]["is_approved"]) == 0

        bad_app = client.patch(
            f"/api/admin/documents/{fam_idx}/approval",
            headers={"X-CSRF-Token": csrf},
            json={"is_approved": True},
        )
        assert bad_app.status_code == 400

        # Transition via scanned 0-chunk PDF -> needs_ocr + is_approved=0, also blocked from approval
        scan_bytes = _make_scanned_pdf_bytes()
        fam_ocr = "fam-needs-ocr-block-02"
        res_sync = asyncio.run(
            delta_sync_mod.sync_document_version(
                upload_dir=str(multiformat_env["kb_dir"]),
                original_filename="needs_ocr_transition.pdf",
                content_bytes=scan_bytes,
                visibility="public",
                doc_family_id=fam_ocr,
                is_approved=1,
                allow_unchanged_short_circuit=False,
            )
        )
        assert res_sync["version_status"] == "needs_ocr"
        assert res_sync["chunk_count"] == 0

        docs_after = client.get("/api/admin/documents").json()["documents"]
        ocr_row = next(d for d in docs_after if d.get("doc_family_id") == fam_ocr)
        assert ocr_row["version_status"] == "needs_ocr"
        assert int(ocr_row["is_approved"]) == 0
        assert (ocr_row.get("error_detail") or "").strip()

        r_block_ocr = client.patch(
            f"/api/admin/documents/{fam_ocr}/approval",
            headers={"X-CSRF-Token": csrf},
            json={"is_approved": True},
        )
        assert r_block_ocr.status_code == 400

        # Valid upload commits chunks and transitions cleanly to active + approved
        r_ok = client.post(
            "/api/admin/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"visibility": "public"},
            files={"file": ("good_note.md", b"# Clinic Hours\n\nOpen 9am to 5pm Monday through Friday.\n", "text/markdown")},
        )
        assert r_ok.status_code in (200, 202), r_ok.text
        docs_ok = client.get("/api/admin/documents").json()["documents"]
        good = next(d for d in docs_ok if d["filename"] == "good_note.md")
        assert good["version_status"] == "active"
        assert int(good["is_approved"]) == 1
        assert good["chunk_count"] >= 1


def test_section_aware_chunking_and_header_propagation():
    segments = [
        ParsedSegment(
            text=(
                "Patient Details: Name: MR. ARIFUN REHMAN | MRN: DR-9981 | Age: 64\n"
                "# Chief Complaints\n"
                "Decreased vision in left eye for 3 months.\n"
                "# REFRACTION\n"
                "| Eye | Sph | Cyl | Axis |\n"
                "| --- | --- | --- | --- |\n"
                "|  |  |  |  |\n"
                "| -- | -- | -- | -- |\n"
                "| OD | -1.50 | -0.50 | 35 |\n"
            ),
            source_locator="Page 1 (OCR)",
            section_path="Page 1 (OCR)",
            page_number=1,
            content_type="ocr",
        ),
        ParsedSegment(
            text="# DIAGNOSIS\n1. Coloboma of lens - Q12.2\n2. Refractive error",
            source_locator="Page 2 (OCR)",
            section_path="Page 2 (OCR)",
            page_number=2,
            content_type="ocr",
        ),
        ParsedSegment(
            text="# Medication(Rx)\n1. EYEMIST FORTE Eye Drops twice daily\n2. I SITE AF Capsule",
            source_locator="Page 3 (OCR)",
            section_path="Page 3 (OCR)",
            page_number=3,
            content_type="ocr",
        ),
    ]

    chunks = chunk_parsed_segments(segments, display_name="DR Agarwal eye")
    assert len(chunks) >= 4

    # Empty / dash-only table rows are stripped cleanly
    all_text = "\n".join(c["text"] for c in chunks)
    assert "|  |  |  |  |" not in all_text
    assert "| -- | -- | -- | -- |" not in all_text

    # Section-aware split separates Chief Complaints from REFRACTION
    complaints_chunks = [c for c in chunks if "Decreased vision" in c["text"]]
    assert complaints_chunks
    assert "| OD | -1.50 |" not in complaints_chunks[0]["text"]

    # Multi-page contextual header propagated to Page 2 and Page 3 chunks
    page2_chunks = [c for c in chunks if c.get("page_number") == 2]
    page3_chunks = [c for c in chunks if c.get("page_number") == 3]
    assert page2_chunks and page3_chunks
    for c in page2_chunks + page3_chunks:
        assert "[Document: DR Agarwal eye | Header:" in c["text"]
        assert "MR. ARIFUN REHMAN" in c["text"]


def test_voice_orb_stays_idle_during_text_chat_when_disconnected():
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not installed")

    repo_root = Path(__file__).resolve().parent.parent
    ts_path = repo_root / "frontend" / "src" / "lib" / "voiceOrbState.ts"
    stage_path = repo_root / "frontend" / "src" / "components" / "client" / "VoiceStage.tsx"
    ts_pkg = repo_root / "frontend" / "node_modules" / "typescript"
    assert ts_path.exists() and stage_path.exists() and ts_pkg.exists()

    script = r"""
const fs = require("fs");
const vm = require("vm");
const ts = require(process.argv[1]);
const src = fs.readFileSync(process.argv[2], "utf8");
const out = ts.transpileModule(src, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }
}).outputText;
const mod = { exports: {} };
vm.runInNewContext(out, { module: mod, exports: mod.exports });
const fn = mod.exports.mapVoiceRagOrbState;

const disconnectedStreaming = fn({
  isVoiceConnected: false,
  isConnectingVoice: false,
  roomConnectionState: "disconnected",
  voiceAssistantState: "",
  agentStateAttr: "",
  isSearchingKb: false,
  isMicMuted: false,
  inputMode: "handsfree",
  isHoldingPtt: false,
  voiceError: null,
  isTextGenerating: true,
  hasStreamingToken: false,
});
if (disconnectedStreaming.orbState !== "idle" || disconnectedStreaming.statusLabel !== "Ready") {
  throw new Error("Expected idle/Ready when disconnected during text chat: " + JSON.stringify(disconnectedStreaming));
}

const activeVoiceThinking = fn({
  isVoiceConnected: true,
  isConnectingVoice: false,
  roomConnectionState: "connected",
  voiceAssistantState: "thinking",
  agentStateAttr: "thinking",
  isSearchingKb: true,
  isMicMuted: false,
  inputMode: "handsfree",
  isHoldingPtt: false,
  voiceError: null,
  isTextGenerating: false,
  hasStreamingToken: false,
});
if (activeVoiceThinking.orbState !== "analyzing" || activeVoiceThinking.statusLabel !== "Searching KB") {
  throw new Error("Expected analyzing/Searching KB during connected voice thinking: " + JSON.stringify(activeVoiceThinking));
}
"""
    proc = subprocess.run(
        [node_bin, "-e", script, str(ts_pkg), str(ts_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Voice orb JS test failed: {proc.stdout}\n{proc.stderr}"

    stage_src = stage_path.read_text(encoding="utf-8")
    assert "if (!isVoiceConnected)" in stage_src
    assert 'messages[i]?.content' not in stage_src.split("lastMessageSnippet")[1].split("showStarterPrompts")[0]


def test_chat_stream_generates_zero_tts_usage_rows(multiformat_env, monkeypatch):
    import app.api.chat as chat_mod

    async def _fake_ainvoke(initial_state, config=None):
        cbs = (config or {}).get("configurable", {})
        if cbs.get("token_callback"):
            await cbs["token_callback"]("Grounded answer.")
        await app_db.record_api_usage(
            request_id=f"{initial_state.get('request_id', 'req')}_gen",
            conversation_id=initial_state.get("session_id"),
            session_id=initial_state.get("session_id"),
            user_id=initial_state.get("user_id"),
            channel="text",
            capability="llm",
            operation="answer_generate",
            service_type="llm",
            provider="openai",
            model_id="gpt-4o-mini",
            input_tokens=120,
            output_tokens=20,
        )
        return {
            "final_answer": "Grounded answer.",
            "route": "rag",
            "needs_retrieval": False,
            "is_context_relevant": False,
            "citations": [],
        }

    monkeypatch.setattr(chat_mod.graph, "ainvoke", _fake_ainvoke)

    with TestClient(app) as client:
        csrf = _login(client, multiformat_env["user_email"], multiformat_env["user_pw"])
        res = client.post(
            "/api/chat/stream",
            headers={"X-CSRF-Token": csrf},
            json={"session_id": "sess-no-tts-check", "message": "Hello, explain policy", "stream": True},
        )
        assert res.status_code == 200, res.text
        assert "Grounded answer." in res.text

    con = sqlite3.connect(str(multiformat_env["app_file"]))
    try:
        rows = con.execute("SELECT channel, capability, operation FROM api_usage_records").fetchall()
        assert rows, "Expected LLM telemetry row recorded"
        assert all(cap != "tts" for (_ch, cap, _op) in rows), f"Unexpected tts row in text chat: {rows}"
    finally:
        con.close()
