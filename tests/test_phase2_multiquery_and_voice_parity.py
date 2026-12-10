"""tests/test_phase2_multiquery_and_voice_parity.py

Phase 2 Multi-Domain Verification Suite:
1. Zero Domain-Specific Hardcoding Audit (expand_query_for_retrieval, tool schemas, Live prompts)
2. Large Split-Document (200+ Page Contract) Multi-Query + Doc-Scoped 2-Hop Cross-Reference Retrieval
3. Per-Chunk Noise Isolation & Relative-Drop Cutoff (Zero Sub-Floor Backfill)
4. Domain-Agnostic ASR/OCR Name & Token Tolerance (Clinic 'Arif' vs 'ARIFUN' + Real Estate 'Kowalski' vs 'KOWALSKYY')
5. Multi-Query-Aware Batched Cross-Encoder Reranking
6. Voice Parity, Timeout-Bounded Decomposition, Query-Rewrite Telemetry & Mandatory KB Tool Guardrails
7. RBAC, Delta-Sync Versioning & strict_local_only Isolation on Hop-2 & TOC Lookups
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app.api.admin as app_admin
import app.api.upload as app_upload
import app.core.database as app_db
import app.core.qdrant_client as qc_mod
import app.graph.nodes as graph_nodes
from app.auth.acl import bump_kb_acl_version
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import reset_auth_engine
from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
from app.config import settings
from app.core.delta_sync import sync_document_version
from app.core.persona_compiler import AgentPersona, compile_system_prompt
from app.core.qdrant_client import (
    _compute_token_match_score,
    expand_query_for_retrieval,
    multi_query_search_qdrant,
    search_qdrant,
)
from app.graph.nodes import (
    _extract_uncovered_cross_refs,
    is_literal_code_lookup,
    retrieve_node,
)
from app.main import app
from app.worker.livekit_worker import SEARCH_KB_TOOL_DESCRIPTION


@pytest.fixture
def phase2_env(tmp_path, monkeypatch):
    auth_file = tmp_path / "p2_auth.db"
    auth_url = f"sqlite:///{auth_file.as_posix()}"
    app_file = tmp_path / "p2_app.db"
    qdrant_dir = tmp_path / "p2_qdrant"
    kb_dir = tmp_path / "p2_kb"
    kb_dir.mkdir(parents=True, exist_ok=True)
    qdrant_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "AUTH_DB_URL", auth_url)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "JWT_SECRET", "cd" * 32)
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "QDRANT_STORAGE_PATH", str(qdrant_dir))
    monkeypatch.setattr(settings, "ENABLE_DOCUMENT_OCR", False)
    monkeypatch.setattr(settings, "ENABLE_RERANKER", True)

    monkeypatch.setattr(app_db, "DB_PATH", str(app_file))
    app_db._loop_connections.clear()
    app_db.init_db_sync()

    monkeypatch.setattr(app_upload, "UPLOAD_DIR", str(kb_dir))
    monkeypatch.setattr(app_admin, "UPLOAD_DIR", str(kb_dir))
    monkeypatch.setattr(qc_mod, "STORAGE_PATH", str(qdrant_dir))
    monkeypatch.setattr(qc_mod, "_client", None)
    monkeypatch.setattr(qc_mod, "_collection_initialized", False)
    monkeypatch.setattr(qc_mod, "_client_init_failed", False)

    graph_nodes._DECOMPOSITION_CACHE.clear()
    engine = reset_auth_engine(auth_url)
    run_auth_migrations(db_url=auth_url)
    bootstrap_initial_admin(engine, email="admin@p2.test", password="Admin!P2#2026", is_production=True)
    bump_kb_acl_version()

    yield {
        "tmp_path": tmp_path,
        "app_file": app_file,
        "kb_dir": kb_dir,
        "qdrant_dir": qdrant_dir,
    }

    try:
        asyncio.run(qc_mod.close_qdrant_client())
    except Exception:
        pass
    try:
        asyncio.run(app_db.close_db_connection())
    except Exception:
        pass
    graph_nodes._DECOMPOSITION_CACHE.clear()


# ============================================================================
# 1. Zero Domain-Specific Hardcoding Verification
# ============================================================================

def test_zero_domain_hardcoding_in_expansion_and_prompts():
    """expand_query_for_retrieval and Voice prompts must contain zero medical/PRC synonym hardcoding."""
    q1 = "What is Arif suffering from?"
    assert expand_query_for_retrieval(q1) == q1

    q2 = "emergency escalation rejection delay"
    assert expand_query_for_retrieval(q2) == q2

    assert "suffering" not in SEARCH_KB_TOOL_DESCRIPTION.lower() or "medical" in SEARCH_KB_TOOL_DESCRIPTION.lower()
    assert "4500 words" not in SEARCH_KB_TOOL_DESCRIPTION
    assert "974 form" not in SEARCH_KB_TOOL_DESCRIPTION
    assert "PRC Coordinator" not in SEARCH_KB_TOOL_DESCRIPTION

    persona = AgentPersona(name="Atlas", role="Assistant")
    for eng in ("openai_realtime", "gemini_live"):
        live_prompt = compile_system_prompt(persona, "live", live_engine=eng)
        assert "PRC Coordinator" not in live_prompt
        assert "Content Services Word Count" not in live_prompt
        assert "Translation Arabic-English" not in live_prompt
        assert "MANDATORY KNOWLEDGE BASE LOOKUP" in live_prompt
        assert "MANDATORY TOOL-FIRST & FAIL-CLOSED RULE" in live_prompt


def test_literal_code_lookup_vs_conversational_decomposition():
    """Short conversational queries must NOT be skipped as literal code lookups."""
    assert is_literal_code_lookup("Section 2.3") is True
    assert is_literal_code_lookup("Appendix Z") is True
    assert is_literal_code_lookup("974 form") is True
    assert is_literal_code_lookup("What is Arif suffering from?") is False
    assert is_literal_code_lookup("What is the history of Arif?") is False
    assert is_literal_code_lookup("What are the Tier-3 exceptions?") is False


# ============================================================================
# 2. Tightened Fuzzy / Prefix ASR & OCR Token Tolerance
# ============================================================================

def test_token_match_score_domain_agnostic_and_tightened():
    """Verify stopword stripping, >=0.65 prefix ratio (len>=4), and >=0.82 fuzzy ratio (len>=5)."""
    # Stopwords ("what", "is", "suffering", "from") must be ignored so only "arif" counts
    score_arifun = _compute_token_match_score(
        qc_mod._extract_content_tokens("What is Arif suffering from?"),
        "Patient: MR. ARIFUN REHMAN | Chief Complaints: Blurring in left eye",
    )
    assert score_arifun == pytest.approx(0.90, abs=0.01)

    # Short-prefix false positive guard: "arif" (4) vs "artificial" (10) -> ratio 0.40 < 0.65 -> 0.0
    score_artificial = _compute_token_match_score(
        qc_mod._extract_content_tokens("What is Arif suffering from?"),
        "Artificial intelligence policy and SLA metrics",
    )
    assert score_artificial == 0.0

    # Parallel non-medical domain (Real Estate / Legal): "Kowalski" vs OCR "KOWALSKYY"
    score_kowalski = _compute_token_match_score(
        qc_mod._extract_content_tokens("Kowalski lease renewal"),
        "Tenant: M. KOWALSKYY | Unit 14B Lease Renewal Option: 24 months at 3% escalation",
    )
    assert score_kowalski > 0.70


# ============================================================================
# 3. Cross-Reference Cue & Doc-Scoped 2-Hop Split-Document Contract Test
# ============================================================================

def test_cross_ref_requires_mandatory_cue_and_skips_covered():
    """Only explicit reference cue verbs trigger Hop-2, and already-covered sections are skipped."""
    # Incidental mention without cue verb -> no cross-ref triggered
    no_cue_docs = [
        {"doc_family_id": "fam-1", "source_file": "doc1.md", "text": "Appendix Z covers optional items.", "score": 0.9}
    ]
    assert _extract_uncovered_cross_refs(no_cue_docs) == []

    # Covered section in Hop-1 -> skipped
    covered_docs = [
        {
            "doc_family_id": "fam-1",
            "source_file": "doc1.md",
            "section_path": "Section 2",
            "text": "See Appendix Z for exceptions.",
            "score": 0.9,
        },
        {
            "doc_family_id": "fam-1",
            "source_file": "doc1.md",
            "section_path": "Appendix Z: Exceptions",
            "text": "[Appendix Z: Exceptions]\nTier-3 exceptions apply.",
            "score": 0.7,
        },
    ]
    assert _extract_uncovered_cross_refs(covered_docs) == []

    # Explicit cue pointing to uncovered Appendix Z -> extracted with originating doc_family_id
    uncovered_docs = [
        {
            "doc_family_id": "fam-1",
            "source_file": "doc1.md",
            "section_path": "Section 2",
            "text": "Standard fee is 10%. Pursuant to Appendix Z, Tier-3 partners get a rebate.",
            "score": 0.9,
        }
    ]
    refs = _extract_uncovered_cross_refs(uncovered_docs)
    assert refs == [("fam-1", "doc1.md", "Appendix", "Z")]


def test_split_200_page_contract_hop1_hop2_and_doc_isolation(phase2_env):
    """200+ section contract: Page 2 base fee references Appendix Z on Page 212;
    Hop-2 retrieves Appendix Z strictly from originating doc_family_id (ignoring decoy Appendix Z in other doc)."""
    async def _run():
        kb_dir = str(phase2_env["kb_dir"])

        # Build 212-section contract
        sections = [
            "# Section 1: Agreement Overview\n\nThis Master Partner Agreement governs commercial partner tiers.\n",
            "# Section 2: Standard Fee Schedule\n\nThe standard partner platform fee is 12% of gross revenue. Subject to partner tier eligibility, see Appendix Z for Tier-3 exceptions and fee rebates.\n",
        ]
        for i in range(3, 212):
            sections.append(f"# Section {i}: Operational Clause {i}\n\nRoutine compliance clause number {i} covering general reporting cadence.\n")
        sections.append(
            "# Appendix Z: Tier-3 Partner Exceptions\n\nUnder Appendix Z, qualified Tier-3 partners receive a 15% fee rebate on platform fees and a 10-day cure period before termination.\n"
        )
        contract_bytes = "\n\n".join(sections).encode("utf-8")

        res_contract = await sync_document_version(
            upload_dir=kb_dir,
            original_filename="master_partner_contract.md",
            content_bytes=contract_bytes,
            visibility="public",
            is_approved=1,
        )
        assert res_contract["status"] == "indexed"
        contract_fam = res_contract["doc_family_id"]

        # Verify compact TOC persisted in uploaded_documents
        doc_row = await app_db.get_document(contract_fam)
        assert doc_row is not None
        toc = json.loads(doc_row["toc_json"])
        assert len(toc) >= 100
        assert any("Appendix Z" in (e.get("section_path") or "") for e in toc)

        # Decoy document ALSO containing an "Appendix Z" section
        decoy_md = (
            "# Cafeteria Rules\n\nStaff dining policy.\n\n"
            "# Appendix Z: Cafeteria Menu\n\nAppendix Z Friday cafeteria menu serves wood-fired pizza and lemonade.\n"
        ).encode("utf-8")
        res_decoy = await sync_document_version(
            upload_dir=kb_dir,
            original_filename="cafeteria_guide.md",
            content_bytes=decoy_md,
            visibility="public",
            is_approved=1,
        )
        assert res_decoy["status"] == "indexed"

        state = {
            "raw_query": "What is the standard partner platform fee and Tier-3 exception?",
            "question": "What is the standard partner platform fee and Tier-3 exception?",
            "translated_query": "standard partner platform fee and Tier-3 exception",
            "search_queries": [
                "standard partner platform fee",
                "Tier-3 partner exceptions fee rebate",
            ],
            "needs_retrieval": True,
            "route": "rag",
            "user_role": "user",
        }
        res = await retrieve_node(state, config={"configurable": {"response_mode": "text"}})
        assert res["is_context_relevant"] is True
        ctx_docs = res["retrieved_context"]
        combined_text = "\n".join(d["text"] for d in ctx_docs)
        assert "12% of gross revenue" in combined_text
        assert "15% fee rebate" in combined_text
        assert "10-day cure period" in combined_text
        # Decoy Appendix Z from cafeteria_guide.md must NEVER leak into Hop-2!
        assert "wood-fired pizza" not in combined_text
        assert all(d["source_file"] == "master_partner_contract.md" for d in ctx_docs)

    asyncio.run(_run())


# ============================================================================
# 4. Per-Chunk Noise Isolation & Multi-Query-Aware Cross-Encoder Scoring
# ============================================================================

def test_per_chunk_noise_isolation_and_asr_name_drift(phase2_env):
    """Clinic doc ('MR. ARIFUN REHMAN') + unrelated SLA doc:
    Querying 'What is Arif suffering from?' with multi-query decomposition retrieves clinic sections
    and excludes unrelated SLA chunks below the per-chunk floor (zero sub-floor backfill)."""
    async def _run():
        kb_dir = str(phase2_env["kb_dir"])

        clinic_md = (
            "# Dr. Clinic Eye Center\n\nPatient : MR. ARIFUN REHMAN\nMR No. : BPL/4847/26\n\n"
            "# Chief Complaints\n\nPatient MR. ARIFUN REHMAN reports blurring and diminution of vision in the Left Eye for 1 month.\n\n"
            "# Systemic History\n\nPatient MR. ARIFUN REHMAN has Hypertension since 3 years and Cardiac disorder (3-vessel stenting done in 2023).\n\n"
            "# DIAGNOSIS\n\n1. Coloboma of lens (right eye)\n2. Refractive error\n3. Choroidal neovascular membrane (left eye)\n\n"
            "# ADVICE > Medication(Rx)\n\nPrescribed Systane Ultra eye drops and regular blood pressure monitoring.\n"
        ).encode("utf-8")
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="clinic_record.md",
            content_bytes=clinic_md,
            visibility="public",
            is_approved=1,
        )

        unrelated_sla = (
            "# 5. Escalation Procedures\n\n"
            "#### 5.1 Internal Management Levels\n\n"
            "Level 1 Team Lead reviews approaching project deadlines at 75% elapsed time.\n\n"
            "#### 5.2 External Escalation — Requester-Initiated Complaints\n\n"
            "Complaints regarding delayed design deliverables are escalated to the Section Head.\n"
        ).encode("utf-8")
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="unrelated_sla.md",
            content_bytes=unrelated_sla,
            visibility="public",
            is_approved=1,
        )

        # Simulate LLM multi-query decomposition output for "What is Arif suffering from?"
        docs, max_score = await multi_query_search_qdrant(
            queries=[
                "What is Arif suffering from?",
                "Arif condition symptoms chief complaints diagnosis",
                "Arif systemic history medication findings",
            ],
            primary_query="What is Arif suffering from?",
            top_k=6,
            min_score_threshold=settings.RERANKER_GATE_THRESHOLD,
            chunk_floor=settings.RERANKER_CHUNK_FLOOR,
            allow_proxy=False,
            user_role="user",
        )
        assert max_score >= settings.RERANKER_GATE_THRESHOLD
        assert len(docs) >= 2
        # Strictly descending score order and above effective floor
        scores = [d["score"] for d in docs]
        assert scores == sorted(scores, reverse=True)
        eff_floor = max(settings.RERANKER_CHUNK_FLOOR, round(max_score * 0.25, 4))
        assert all(d["score"] >= eff_floor for d in docs)
        # Zero pollution from unrelated_sla.md
        assert all(d["source_file"] == "clinic_record.md" for d in docs)
        joined = "\n".join(d["text"] for d in docs)
        assert "Blurring" in joined or "blurring" in joined
        assert "Hypertension" in joined
        assert "Coloboma" in joined or "Choroidal neovascular membrane" in joined

    asyncio.run(_run())


def test_multi_query_aware_reranker_rescues_bridged_chunk(phase2_env, monkeypatch):
    """Batched reranker scores against both primary_query and best_subquery, taking max(primary, sub*0.95)."""
    async def _run():
        kb_dir = str(phase2_env["kb_dir"])
        doc_md = (
            "# Case Summary\n\nClient: Meridian Logistics\n\n"
            "# Section 1: Overview\n\nMeridian Logistics standard onboarding schedule.\n\n"
            "# Section 9: Termination Clause\n\nEarly termination incurs a 30-day notice period and zero penalty after year two.\n"
        ).encode("utf-8")
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="meridian_contract.md",
            content_bytes=doc_md,
            visibility="public",
            is_approved=1,
        )

        seen_pairs = []

        class FakeReranker:
            def rerank_pairs(self, pairs):
                nonlocal seen_pairs
                seen_pairs = list(pairs)
                out = []
                for q_txt, d_txt in pairs:
                    if "early exit" in q_txt.lower() and "Termination Clause" in d_txt:
                        out.append(-5.0)  # weak on colloquial primary query
                    elif "termination" in q_txt.lower() and "Termination Clause" in d_txt:
                        out.append(2.0)   # strong on bridged subquery!
                    else:
                        out.append(-2.0)
                return out

        monkeypatch.setattr(qc_mod, "get_reranker", lambda: FakeReranker())
        docs, max_score = await multi_query_search_qdrant(
            queries=["Meridian Logistics early exit", "Meridian Logistics termination clause notice"],
            primary_query="Meridian Logistics early exit",
            top_k=4,
            min_score_threshold=0.28,
            chunk_floor=0.15,
            allow_proxy=False,
            user_role="user",
        )
        assert len(seen_pairs) >= 2
        assert max_score >= 0.85
        assert any("Termination Clause" in d["text"] for d in docs)

    asyncio.run(_run())


# ============================================================================
# 5. Voice /api/internal-search Parity & Query-Rewrite Telemetry
# ============================================================================

def test_internal_search_voice_parity_and_telemetry(phase2_env, monkeypatch):
    """POST /api/internal-search decomposes >=2 content-word queries inside timeout,
    retrieves multi-section hits, and records operation='query_rewrite' telemetry with user_id."""
    async def _seed():
        kb_dir = str(phase2_env["kb_dir"])
        real_estate_md = (
            "# Commercial Lease: Tenant M. KOWALSKYY\n\n"
            "# Unit & Rent\n\nTenant M. KOWALSKYY leases Suite 402 at $4,200/month.\n\n"
            "# Renewal & Maintenance\n\nTenant M. KOWALSKYY has a 3-year renewal option with HVAC maintenance included.\n"
        ).encode("utf-8")
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="kowalski_lease.md",
            content_bytes=real_estate_md,
            visibility="public",
            is_approved=1,
        )
        await qc_mod.init_qdrant()

    asyncio.run(_seed())

    # Simulate bounded decomposition call (as from OpenAI/Gemini fast model)
    async def fake_ainvoke(messages, **kwargs):
        return SimpleNamespace(
            content=json.dumps({
                "route": "rag",
                "primary": "Kowalski lease rent and renewal terms",
                "queries": [
                    "Kowalski lease Suite rent, 3-year renewal option, HVAC maintenance",
                ],
            }),
            usage_metadata={"input_tokens": 40, "output_tokens": 22},
        )

    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-fake")
    with patch("app.graph.nodes.ChatOpenAI") as mock_chat:
        mock_chat.return_value.ainvoke = AsyncMock(side_effect=fake_ainvoke)
        with TestClient(app) as client:
            res = client.post(
                "/api/internal-search",
                json={
                    "query": "What are Kowalski lease terms?",
                    "top_k": 6,
                    "user_role": "user",
                    "user_id": "voice-user-42",
                    "session_id": "voice-sess-42",
                    "channel": "voice_live",
                },
                headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
            )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["max_score"] >= 0.28
    joined = "\n".join(d["text"] for d in data["docs"])
    assert "$4,200/month" in joined
    assert "renewal option" in joined.lower()

    # Check query_rewrite telemetry recorded with user_id attribution
    conn = sqlite3.connect(str(phase2_env["app_file"]))
    rows = conn.execute(
        "SELECT operation, user_id, channel FROM api_usage_records WHERE operation = 'query_rewrite'"
    ).fetchall()
    conn.close()
    assert any(r[0] == "query_rewrite" and r[1] == "voice-user-42" and r[2] == "voice_live" for r in rows)


# ============================================================================
# 6. RBAC, strict_local_only & Out-of-Domain Fail-Closed Guard on Hop-2 & TOC
# ============================================================================

def test_rbac_strict_local_and_fail_closed_hop2(phase2_env):
    """Hop-2 and get_documents_toc_map must never cross public/admin_only or strict_local_only boundaries."""
    async def _run():
        kb_dir = str(phase2_env["kb_dir"])

        # Public doc referencing Appendix S
        pub_doc = (
            "# Public Guidelines\n\nGeneral onboarding rules. See Appendix S for restricted admin escalation procedures.\n"
        ).encode("utf-8")
        r_pub = await sync_document_version(
            upload_dir=kb_dir,
            original_filename="public_guide.md",
            content_bytes=pub_doc,
            visibility="public",
            is_approved=1,
        )

        # Admin-only doc containing Appendix S
        adm_doc = (
            "# Appendix S: Admin Escalation Vault\n\nSecret admin override code is VAULT-ADMIN-999.\n"
        ).encode("utf-8")
        r_adm = await sync_document_version(
            upload_dir=kb_dir,
            original_filename="admin_appendix.md",
            content_bytes=adm_doc,
            visibility="admin_only",
            is_approved=1,
        )

        # Strict-local doc containing Appendix L
        loc_doc = (
            "# Appendix L: Strict Local Patient Vault\n\nLocal-only clinical note LOCAL-VAULT-777.\n"
        ).encode("utf-8")
        r_loc = await sync_document_version(
            upload_dir=kb_dir,
            original_filename="local_only_vault.md",
            content_bytes=loc_doc,
            visibility="public",
            strict_local_only=True,
            is_approved=1,
        )

        # 1. TOC lookup for non-admin cloud session must only return public + non-strict-local TOC
        toc_user_cloud = await app_db.get_documents_toc_map(
            [r_pub["doc_family_id"], r_adm["doc_family_id"], r_loc["doc_family_id"]],
            allowed_visibilities=("public",),
            is_local_llm=False,
        )
        assert r_pub["doc_family_id"] in toc_user_cloud
        assert r_adm["doc_family_id"] not in toc_user_cloud
        assert r_loc["doc_family_id"] not in toc_user_cloud

        # 2. Hop-2 for user role must NOT leak VAULT-ADMIN-999 or LOCAL-VAULT-777
        state_user = {
            "raw_query": "General onboarding rules and Appendix S",
            "question": "General onboarding rules and Appendix S",
            "translated_query": "General onboarding rules and Appendix S",
            "search_queries": ["General onboarding rules", "Appendix S escalation"],
            "needs_retrieval": True,
            "route": "rag",
            "user_role": "user",
        }
        res_u = await retrieve_node(state_user, config={"configurable": {"response_mode": "text"}})
        joined_u = "\n".join(d["text"] for d in res_u.get("retrieved_context", []))
        assert "VAULT-ADMIN-999" not in joined_u
        assert "LOCAL-VAULT-777" not in joined_u

        # 3. Out-of-domain query still fails closed with 0 hits
        docs_ood, _ = await search_qdrant(
            "How do I bake a chocolate soufflé in Paris?",
            top_k=4,
            min_score_threshold=settings.RERANKER_GATE_THRESHOLD,
            chunk_floor=settings.RERANKER_CHUNK_FLOOR,
            allow_proxy=False,
            user_role="admin",
        )
        assert docs_ood == []

    asyncio.run(_run())


# ============================================================================
# 7. Voice Latency Budget: <= 14 Rerank Pairs, Single Decomp, Graceful Timeout
# ============================================================================

def test_voice_latency_budget_single_decomposition_and_rerank_timeout_fallback(phase2_env, monkeypatch):
    """Verify voice mode caps cross-encoder pairs <= 14, never double-decomposes,
    and degrades gracefully to RRF+token ranking if reranker stalls > 3.5s."""
    import os
    import time as _time
    import app.graph.nodes as nodes_mod
    from app.worker import livekit_worker

    async def _seed():
        kb_dir = str(phase2_env["kb_dir"])
        # Build a 16-section document + an admin-only secret doc to test RBAC during fallback
        sections = [
            f"## Section {i}: Operations Policy {i}\n\nStandard operating guideline {i} for customer billing and SLA targets.\n"
            for i in range(1, 17)
        ]
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="ops_manual.md",
            content_bytes=("\n".join(sections)).encode("utf-8"),
            visibility="public",
            is_approved=1,
        )
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="admin_billing_secret.md",
            content_bytes=b"## Restricted\n\nCustomer billing override key SECRET-ADMIN-ONLY-88.\n",
            visibility="admin_only",
            is_approved=1,
        )
        await qc_mod.init_qdrant()

    asyncio.run(_seed())

    async def _verify_caps_and_fallback():
        # 1. Verify latency_profile="voice" caps cross-encoder pair count <= 14
        observed_pair_batches = []

        class CountingReranker:
            def rerank_pairs(self, pairs):
                observed_pair_batches.append(list(pairs))
                return [1.2 for _ in pairs]

        monkeypatch.setattr(qc_mod, "get_reranker", lambda: CountingReranker())
        docs, max_score = await multi_query_search_qdrant(
            queries=[
                "customer billing SLA targets",
                "operations policy standard operating guideline billing",
                "unused third query",
                "unused fourth query",
            ],
            primary_query="customer billing SLA targets",
            top_k=6,
            min_score_threshold=0.28,
            chunk_floor=0.15,
            allow_proxy=False,
            user_role="user",
            latency_profile="voice",
        )
        assert len(observed_pair_batches) == 1, "Voice mode must execute ONE single batched rerank_pairs call"
        assert len(observed_pair_batches[0]) <= 14, f"Expected <=14 rerank pairs, got {len(observed_pair_batches[0])}"
        assert 1 <= len(docs) <= 5
        assert max_score >= 0.28
        assert "SECRET-ADMIN-ONLY-88" not in "\n".join(d["text"] for d in docs)

        # 2. Verify graceful fallback when reranker exceeds the 3.5s voice timeout
        class StalledReranker:
            def rerank_pairs(self, pairs):
                _time.sleep(3.7)
                return [0.5 for _ in pairs]

        monkeypatch.setattr(qc_mod, "get_reranker", lambda: StalledReranker())
        t0 = _time.perf_counter()
        fb_docs, fb_score = await multi_query_search_qdrant(
            queries=["customer billing SLA targets", "operations policy billing guideline"],
            primary_query="customer billing SLA targets",
            top_k=5,
            min_score_threshold=0.20,
            chunk_floor=0.10,
            allow_proxy=False,
            user_role="user",
            latency_profile="voice",
        )
        elapsed_fb = _time.perf_counter() - t0
        assert elapsed_fb < 5.0, f"Stalled voice rerank took {elapsed_fb:.2f}s (should abort at ~3.5s)"
        assert len(fb_docs) >= 1 and fb_score >= 0.20
        assert "SECRET-ADMIN-ONLY-88" not in "\n".join(d["text"] for d in fb_docs)

    asyncio.run(_verify_caps_and_fallback())

    # 3. Verify NEVER double-decomposes across livekit_worker proxy + /api/internal-search
    import httpx
    nodes_mod._DECOMPOSITION_CACHE.clear()
    decomp_calls = 0

    async def fake_decomp(q, **kwargs):
        nonlocal decomp_calls
        decomp_calls += 1
        return "rag", q, [q, f"{q} guidelines"]

    monkeypatch.setattr(nodes_mod, "decompose_query_for_retrieval", fake_decomp)
    monkeypatch.setattr(qc_mod, "get_reranker", lambda: None)

    async def fake_search_proxy(
        *, query, top_k, min_score_threshold, chunk_floor, queries=None, latency_profile="text", **kwargs
    ):
        assert latency_profile == "voice"
        assert queries is None, "Worker proxy path must NOT pre-decompose before /api/internal-search"
        # Simulate crossing process boundary into FastAPI server (where IS_WORKER is unset)
        orig_worker = os.environ.pop("IS_WORKER", None)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as aclient:
                r = await aclient.post(
                    "/api/internal-search",
                    json={
                        "query": query,
                        "queries": queries,
                        "top_k": top_k,
                        "min_score_threshold": min_score_threshold or 0.20,
                        "chunk_floor": chunk_floor,
                        "user_role": "user",
                        "latency_profile": latency_profile,
                    },
                    headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
                )
        finally:
            if orig_worker is not None:
                os.environ["IS_WORKER"] = orig_worker
        assert r.status_code == 200, r.text
        payload = r.json()
        return payload["docs"], payload["max_score"]

    monkeypatch.setenv("IS_WORKER", "1")
    monkeypatch.delenv("IS_FASTAPI_SERVER", raising=False)
    fake_search_proxy.__module__ = "app.core.qdrant_client"
    monkeypatch.setattr(livekit_worker, "search_qdrant", fake_search_proxy)
    asyncio.run(livekit_worker.retrieve_kb_tool_payload("What are customer billing targets?"))
    assert decomp_calls == 1, f"Expected exactly 1 decomposition across worker + /api/internal-search, got {decomp_calls}"

    # Pre-supplied queries to /api/internal-search must trigger 0 decompositions
    monkeypatch.delenv("IS_WORKER", raising=False)
    decomp_calls = 0
    async def _call_presupplied():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as aclient:
            return await aclient.post(
                "/api/internal-search",
                json={
                    "query": "customer billing targets",
                    "queries": ["customer billing targets", "operations policy billing"],
                    "top_k": 5,
                    "user_role": "user",
                    "latency_profile": "voice",
                },
                headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
            )

    r2 = asyncio.run(_call_presupplied())
    assert r2.status_code == 200, r2.text
    assert decomp_calls == 0, f"Pre-supplied queries must skip decomposition, got {decomp_calls}"


def test_voice_single_entity_query_recovers_ocr_and_fails_closed(phase2_env, monkeypatch):
    """Single-token entity queries (e.g. 'Arif' -> 'ARIFUN') must decompose & survive reranking in voice mode,
    while out-of-domain single-token queries ('Tokyo') still return 0 hits fail-closed."""
    from app.core.qdrant_client import should_decompose_voice_query

    assert should_decompose_voice_query("Arif") is True

    class LowSingleTokenReranker:
        # Cross-encoder gives low raw logits to bare 1-word query ("Arif") without context
        def rerank_pairs(self, pairs):
            return [-4.6 for _ in pairs]

    monkeypatch.setattr(qc_mod, "get_reranker", lambda: LowSingleTokenReranker())

    async def _run():
        kb_dir = str(phase2_env["kb_dir"])
        await sync_document_version(
            upload_dir=kb_dir,
            original_filename="clinic_record.md",
            content_bytes=(
                "## Chief Complaints\n\n"
                "Patient: MR. ARIFUN REHMAN | Chief Complaints: Blurring in Left Eye\n\n"
                "## Systemic History\n\n"
                "Systemic History: Hypertension since 3 years\n"
            ).encode("utf-8"),
            visibility="public",
            is_approved=1,
        )
        await qc_mod.init_qdrant()

        # Single-token entity query matching OCR variant "ARIFUN" must NOT fail closed
        docs_hit, score_hit = await multi_query_search_qdrant(
            queries=["Arif"],
            primary_query="Arif",
            top_k=5,
            min_score_threshold=0.28,
            chunk_floor=0.15,
            allow_proxy=False,
            user_role="user",
            latency_profile="voice",
        )
        assert len(docs_hit) >= 1 and score_hit >= 0.28

        # Out-of-domain single-token query must still return 0 hits (fail-closed)
        docs_miss, _ = await multi_query_search_qdrant(
            queries=["Tokyo"],
            primary_query="Tokyo",
            top_k=5,
            min_score_threshold=0.28,
            chunk_floor=0.15,
            allow_proxy=False,
            user_role="user",
            latency_profile="voice",
        )
        assert docs_miss == []

        # Multi-word query ("what is Arif suffering from?") must NOT trigger single-token 0.85 tie
        docs_multi, score_multi = await multi_query_search_qdrant(
            queries=["what is Arif suffering from?"],
            primary_query="what is Arif suffering from?",
            top_k=5,
            min_score_threshold=0.28,
            chunk_floor=0.15,
            allow_proxy=False,
            user_role="user",
            latency_profile="voice",
        )
        assert docs_multi == [] and score_multi < 0.28

    asyncio.run(_run())

    # Bare 1-word tool call recovers recent matching user transcript cleanly
    from app.worker.livekit_worker import maybe_upgrade_truncated_voice_query

    up_q, upgraded = maybe_upgrade_truncated_voice_query(
        "Arif",
        "what is Arif suffering from?",
        last_user_transcript_ts=100.0,
        now_ts=105.0,
    )
    assert upgraded is True and up_q == "what is Arif suffering from?"

    # Stale (>15s) or non-matching transcript falls back to bare query
    stale_q, stale_up = maybe_upgrade_truncated_voice_query(
        "Arif",
        "what is Arif suffering from?",
        last_user_transcript_ts=100.0,
        now_ts=120.0,
    )
    assert stale_up is False and stale_q == "Arif"
