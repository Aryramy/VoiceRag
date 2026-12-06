# VoiceRAG Production RBAC V3 — Implementation Report

**Date:** 2026-12-05  
**Scope:** End-to-end production RBAC integration (`admin` and `user` roles) preserving VoiceRAG's existing LangGraph, Qdrant hybrid retrieval, CrossEncoder reranker, LiveKit voice worker, SSE streaming, multilingual (EN/HI/AR), and multi-provider AI infrastructure.

---

## 1. Architecture & Module Map

### Backend Authentication & Authorization (`app/auth/`)
- [database.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/database.py) & [models.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/models.py): Separate auth SQLite database (`data/voicerag_auth.db`, managed via Alembic [19d77e64ca8e_initial_auth_schema.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/alembic/versions/19d77e64ca8e_initial_auth_schema.py)) with `users`, `user_invitations`, `auth_audit_logs` (SQLAlchemy + SQLite trigger append-only guards), `user_sessions`, and `auth_acl_state`.
- [password.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/password.py): Argon2id hashing (`argon2-cffi`) and minimum complexity/entropy policy.
- [jwt.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/jwt.py), [sessions.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/sessions.py), [csrf.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/csrf.py): HS256-pinned JWTs with `jti` + `token_version`, `HttpOnly` `voicerag_session` cookie, session-bound `voicerag_csrf` / `X-CSRF-Token` validation, and `Origin`/`Referer` checking against `ALLOWED_ORIGINS`.
- [dependencies.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/dependencies.py): `get_current_user` (DB-backed `is_active` and `token_version` verification on every request) and `require_admin` (`ACCESS_DENIED_403` audit logging).
- [invitations.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/invitations.py), [rate_limit.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/rate_limit.py), [bootstrap.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/bootstrap.py), [audit.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/audit.py).
- [router.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/router.py) & [admin_router.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/admin_router.py): `/api/auth/*`, `/api/admin/users*`, `/api/admin/invitations*`, and `/api/admin/audit-logs`.
- [acl.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/acl.py), [internal_service.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/internal_service.py), [livekit_control.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/auth/livekit_control.py).

### Core VoiceRAG Integration Points
- **Route Protection & Internal Service Boundary**: Locked sibling admin/system routers (`settings.py`, `discovery.py`, `upload.py`, `rag.py`, `analytics.py`, `local_llm_routes.py`, `offline_rag_routes.py`) behind `require_admin`; protected `/api/internal-search` and `/api/internal-route` with `X-Internal-Service-Token`; protected `/api/token` and `/api/get-join-token` in [main.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/main.py).
- **Conversation Ownership**: Added `user_id` ownership columns/indexes and server-side ownership checks in [database.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py), [chat.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/chat.py), and [livekit_worker.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py) (including live session revocation watches and room eviction).
- **Pre-Retrieval Visibility & Zero-LLM Abstention**: Enforced `is_approved=True` + `visibility IN allowed_visibilities` pre-retrieval filters (`Prefetch` + `query_points`), SQLite authoritative cross-checking before reranking, fail-closed `quarantined` migration, live visibility toggles (`PATCH /api/admin/kb/{doc_id}/visibility` + `/api/admin/kb/migration-report` + `/api/admin/kb/reconcile`), and `abstain_node` in [qdrant_client.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py), [offline_rag_pipeline.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/services/offline_rag_pipeline.py), [edges.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/edges.py), [workflow.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/workflow.py), and [nodes.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py).

### Role-Aware Next.js Frontend (`frontend/src/`)
- **Shared BFF Proxy & Auth Context**: [bffProxy.ts](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/lib/bffProxy.ts), [apiClient.ts](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/lib/apiClient.ts), [AuthContext.tsx](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/context/AuthContext.tsx), [token/route.ts](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/api/token/route.ts) (delegated to FastAPI), and [middleware.ts](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/middleware.ts).
- **Auth & Role-Gated Views**: [/login](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/login/page.tsx), [/accept-invite](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/accept-invite/page.tsx) (`#token=` fragment scrubbed via `history.replaceState`), [page.tsx](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/page.tsx), [ClientSidebar.tsx](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/components/client/ClientSidebar.tsx), [AdminGuard.tsx](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/components/admin/AdminGuard.tsx), [admin/users](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/admin/users/page.tsx), [admin/documents](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/admin/documents/page.tsx), and [admin/audit-logs](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/admin/audit-logs/page.tsx).

---

## 2. Deployment & Operational Notes

1. **Secrets & Environment**:
   - In production (`APP_ENV=production`), `COOKIE_SECURE=true` (HTTPS), a 64+ hex `JWT_SECRET`, a strong `BOOTSTRAP_ADMIN_PASSWORD`, and exact HTTPS `APP_BASE_URL` / `ALLOWED_ORIGINS` (no wildcards) are validated at startup in [config.py](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py).
   - Never commit `.env`, `frontend/.env.local`, `data/`, or `*.db*` files (all ignored in [.gitignore](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/.gitignore)).
2. **Legacy Knowledge-Base Classification**:
   - Existing pre-RBAC documents default to `visibility='quarantined'` (`needs_classification`). Sign in as an Admin and classify each file in `/admin/documents` as `Public` or `Admin Only` (and run `Reconcile Qdrant Payloads` if any sync indicator appears) before expecting RAG answers from them.
3. **Database Migrations**:
   - Auth DB schema migrations are managed by Alembic (`alembic upgrade head`) and invoked automatically during FastAPI lifespan startup via `run_auth_migrations()`.
