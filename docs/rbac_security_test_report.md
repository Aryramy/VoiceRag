# VoiceRAG Production RBAC V3 — Security & Regression Test Report

**Report Date:** 2026-12-05  
**Repository:** `VoiceRag`  
**Scope:** Phases 1–6 Authentication, Authorization, Invitation Lifecycle, Conversation Ownership, RAG Pre-Retrieval Visibility Filtering, LiveKit Worker Security, Next.js BFF Proxy, Browser E2E Verification, and VoiceRAG Regression Alignment.

---

## 1. Executive Summary

| Verification Suite | Scope | Result | Timing |
| :--- | :--- | :--- | :--- |
| Consolidated RBAC + E2E + VoiceRAG (`pytest`) | `test_rbac_phase1.py`, `test_rbac_phase2.py`, `test_rbac_phase3.py`, `test_rbac_phase4.py`, `test_rbac_e2e_playwright.py`, `test_semantic_router_and_social_guards.py`, `test_qdrant_outage_handling.py`, `test_conversational_intelligence_flow.py`, `test_noise_and_social_gates.py`, `test_phase1_livekit_worker.py`, `test_livekit_worker_gating.py`, `test_livekit_worker_voice_binding.py` | **111 passed, 0 failed, 0 skipped** (`5 warnings`) | `76.20s` |
| Next.js TypeScript & Production Build | `npx.cmd tsc --noEmit` & `npm.cmd run build` (`frontend/`) | **Exited 0** (`18` routes + all BFF handlers compiled cleanly) | `< 30s` |
| Live Chromium BFF + UI Smoke (`http://127.0.0.1:3000` & `http://localhost:3000`) | Admin login on both origins, `HttpOnly` cookie check, `#token=` hash scrub, 0 console errors & 0 `>=400` responses on Normal User `/` workspace, `/admin` 403 block | **PASSED** (`PHASE5_PLAYWRIGHT_VERIFICATION_PASSED`) | `< 10s` |

---

## 2. Consolidated Pytest Run Details

**Command Executed:**
```powershell
.\.venv\Scripts\python.exe -m pytest `
  tests\test_rbac_phase1.py `
  tests\test_rbac_phase2.py `
  tests\test_rbac_phase3.py `
  tests\test_rbac_phase4.py `
  tests\test_rbac_e2e_playwright.py `
  tests\test_semantic_router_and_social_guards.py `
  tests\test_qdrant_outage_handling.py `
  tests\test_conversational_intelligence_flow.py `
  tests\test_noise_and_social_gates.py `
  tests\test_phase1_livekit_worker.py `
  tests\test_livekit_worker_gating.py `
  tests\test_livekit_worker_voice_binding.py -v
```
**Outcome:** `111 passed, 5 warnings in 76.20s`

### Breakdown by Security & Functional Domain

1. **Phase 1 — Auth Schema, Argon2id & Bootstrap (`tests/test_rbac_phase1.py` — 8/8 passed)**
   - SQLite `PRAGMA foreign_keys=ON`, WAL mode, `COLLATE NOCASE` unique email index, and append-only triggers blocking `UPDATE`/`DELETE` on `auth_audit_logs`.
   - Real Argon2id hashing (`argon2-cffi`, `time_cost=2`, `memory_cost=19456`, `parallelism=1`; benchmarked earlier at `25.32ms` hash / `25.09ms` verify).
   - Strict production secret validation (`JWT_SECRET`, `COOKIE_SECURE`, `ALLOWED_ORIGINS` without wildcards, strong bootstrap password enforcement in production).
   - Concurrent idempotent initial Admin bootstrap without overwriting existing accounts.

2. **Phase 2 — Sessions, JWT, CSRF & Invitations (`tests/test_rbac_phase2.py` — 7/7 passed)**
   - PyJWT HS256 algorithm pinning (`iss`, `aud`, `jti`, `sub`, `role`, `token_version`, `iat`, `nbf`, `exp`).
   - `HttpOnly`, `SameSite=Lax` `voicerag_session` cookie paired with session-bound `X-CSRF-Token` / `voicerag_csrf` validation and `Origin`/`Referer` enforcement.
   - Generic failure responses (`401`) preventing email/active-status enumeration; per-IP and per-account rate limiting on login/invitations.
   - Invitation tokens hashed with SHA-256 in `voicerag_auth.db`, `#token=` fragment links, single-use atomic `BEGIN IMMEDIATE` redemption (`410` on duplicate/concurrent replay), revoked/expired rejection, and `token_version` / deactivation session invalidation.

3. **Phase 3 — User Management, Route Protection & Ownership (`tests/test_rbac_phase3.py` — 5/5 passed)**
   - Admin user listing, role/status updates (`PATCH /api/admin/users/{id}`), self-demotion/deactivation block, and last-active-admin safeguard.
   - Paginated, filtered audit log retrieval (`GET /api/admin/audit-logs`).
   - Complete route matrix blocking anonymous/non-admin access to `/api/admin/*`, `/api/settings*`, `/api/upload*`, `/api/documents*`, `/api/rag/*`, `/api/analytics*`, `/api/providers*`, `/api/local-llm/*`, `/api/offline-rag/ingest`, and masking secrets while stripping `FORBIDDEN_SETTINGS_KEYS` in admin settings responses.
   - Conversation ownership isolation on `sessions` (`user_id` column) and `GET/PATCH/DELETE` session endpoints (`403` cross-user access).
   - Internal endpoints (`/api/internal-search`, `/api/internal-route`) enforced via `X-Internal-Service-Token`; authenticated LiveKit `/api/token` & `/api/get-join-token` room binding and `validate_worker_session` periodic/out-of-turn revocation checks.

4. **Phase 4 — KB Visibility, Pre-Retrieval Qdrant Filtering & Deterministic Abstention (`tests/test_rbac_phase4.py` — 4/4 passed)**
   - Real PyMuPDF PDF ingestion (`Public_Policy.pdf`, `Executive_Bonus.pdf`) into real embedded Qdrant and SQLite: Admin retrieves both; Normal User retrieves `Public_Policy.pdf` only across hybrid RRF, dense-only, sparse BM25-only, `/api/internal-search`, `/api/sources`, and `OfflineRAGPipeline`.
   - Spy on CrossEncoder `reranker.rerank` confirmed `Executive_Bonus.pdf` candidates never reached the reranker during Normal User queries.
   - LangGraph `abstain_node` verified **0 `ChatOpenAI.ainvoke`/`astream` calls** on restricted-only queries, returned polite abstention with no excluded document titles/secrets, recorded `RAG_ABSTENTION_GATE`, and preserved social greeting routing via `route_after_query_analysis`.
   - Verified auth-scoped retrieval cache isolation + `kb_acl_version` invalidation, fail-closed `quarantined` legacy schema migration, missing-`visibility` chunk exclusion, simulated Qdrant write failure rollback (`visibility` preserved as `admin_only`, `reconcile_needed` flagged), and `POST /api/admin/kb/reconcile`.

5. **Phase 6 Full-Stack Playwright E2E (`tests/test_rbac_e2e_playwright.py` — 1/1 comprehensive 4-scenario test passed in `25.45s`)**
   - Ran isolated FastAPI (`uvicorn`) + Next.js (`next start`) subprocesses backed by temp SQLite DBs and Qdrant storage in real headless Chromium:
     - **Scenario 1**: Unauthenticated `/` -> `/login` redirect (no prototype/quick-fill UI); `/api/token` returns `401` unauthenticated; Admin logs in, confirms `voicerag_session` is `HttpOnly` and hidden from `document.cookie`, uploads real `Public_Policy.pdf` (`public`) & `Executive_Bonus.pdf` (`admin_only`) via `/admin/documents`, and issues invites for `usera@e2e.test` and `userb@e2e.test` via `/admin/users`.
     - **Scenario 2**: User A redeems `#token=` invite via `/accept-invite` (confirming `window.location.hash` and `window.location.search` are immediately scrubbed), sees **0 console errors** and **0 `>=400` responses** on `/`, sees `Admin Console` omitted from sidebar DOM, gets `200` on `/api/token`, `403` on `/api/admin/users` and `Administrator Access Required` on `/admin`, sees only `Public_Policy.pdf` in `/api/sources`, and triggers deterministic abstention without leaks when querying `Executive_Bonus.pdf` content.
     - **Scenario 3**: User B onboards in an isolated browser context, cannot see User A's session in `/api/chat`, and receives `403` attempting `GET`, `PATCH`, or `DELETE` against User A's session ID.
     - **Scenario 4**: Admin live-toggles `Executive_Bonus.pdf` `admin_only` <-> `public` via `/admin/documents` UI (confirmed immediate User B `/api/sources` inclusion then exclusion), verifies `KB_VISIBILITY_CHANGED`, `RAG_ABSTENTION_GATE`, and `ACCESS_DENIED_403` in `/admin/audit-logs`, verifies Admin self-demotion/deactivation buttons are disabled, and deactivates User A (confirming immediate `401` and redirect back to `/login`).

6. **VoiceRAG & Outage Regressions (87/87 passed across existing + RBAC-aligned suites)**
   - `tests/test_semantic_router_and_social_guards.py` (aligned `TestFastAPIInternalRouteEndpoint` to pass `X-Internal-Service-Token` and assert `401` without it).
   - `tests/test_qdrant_outage_handling.py` (aligned `/api/internal-search` outage & live recall checks with `X-Internal-Service-Token` and isolated public SLA test fixture).
   - `tests/test_conversational_intelligence_flow.py`, `tests/test_noise_and_social_gates.py`, `tests/test_phase1_livekit_worker.py`, `tests/test_livekit_worker_gating.py`, `tests/test_livekit_worker_voice_binding.py`.

---

## 3. Observed Warnings & Non-Production Items

- Local embedded Qdrant emits `UserWarning: Payload indexes have no effect in the local Qdrant...` during collection init; remote Qdrant servers consume the same `create_payload_index` calls natively.
- Legacy pre-Phase-4 documents in `./app.db` (`PRC SLA Internal.pdf`, `approved_policy.pdf`, `internal_draft.pdf`) migrated to `visibility='quarantined'` / `visibility_sync_status='needs_classification'`, failing closed until an Admin classifies them in `/admin/documents`.
- Temporary browser verification accounts (`phase5.browser.*@local.test`) created in local `./data/voicerag_auth.db` during Phase 5 live verification remain recorded cleanly in `./data/voicerag_auth.db` alongside their immutable audit trail; E2E Phase 6 tests run purely in `tmp_path` isolation.
