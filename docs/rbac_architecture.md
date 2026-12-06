# VoiceRAG — Production-Grade RBAC V3 Architecture & Phase 0 Reconnaissance

> **Status**: Phase 0 Reconnaissance Complete — Pending Approval Gate  
> **Scope**: Architecture & security assessment grounded in direct inspection of the VoiceRAG repository (`app/`, `backend/`, `frontend/`, SQLite `app.db`, Qdrant `qdrant_storage` / `qdrant_local_db`, and `.venv` environment). No application code was modified during Phase 0.

---

## 1. Executive Summary & Critical Findings

VoiceRAG currently has a partial, admin-only authentication prototype (`app/api/auth.py` + `app/api/admin.py` + `frontend/src/middleware.ts`) layered alongside **unauthenticated sibling routers** that expose every privileged operation without authentication:

1. **Unauthenticated Admin-Grade Sibling Routes**: While `/api/admin/*` enforces `Depends(require_admin)`, sibling endpoints `/api/settings*`, `/api/providers*`, `/api/upload`, `/api/documents*`, `/api/rag/reindex*`, `/api/analytics/*`, `/api/local-llm/*`, and `/api/offline-rag/*` have **zero authentication**.
2. **Insecure Legacy Admin Auth**: `app/config.py:229-230` defines hardcoded fallbacks (`ADMIN_PASSWORD="admin123"`, `ADMIN_SESSION_SECRET="voicerag_secret_admin_session_key_2026"`), `app/api/auth.py:68,121` accepts `Authorization: Bearer <ADMIN_PASSWORD>`, tokens lack `sub`/`jti`/`token_version`, logout only deletes the client cookie (no server-side revocation), and `GET /api/admin/settings` (`app/api/admin.py:46-71`) does not include `ADMIN_PASSWORD` in `SECRET_KEYS`.
3. **SSRF, Key Exfiltration & `.env` Overwrite Risks**:
   - `POST /api/settings` (`app/api/settings.py:456-549`) allows arbitrary `.env` key writes (including `ADMIN_PASSWORD` and API keys), lacks newline sanitization, and has boolean/Optional type-casting bugs (`settings.py:530-531`, `admin.py:141-152`).
   - `POST /api/providers/test` (`app/api/discovery.py:642-1047`) sends stored server API keys to caller-supplied `base_url` values for `cheaperinference` and `openai`.
   - `POST /api/upload` (`app/api/upload.py:124`) and `POST /api/admin/documents/upload` (`app/api/admin.py:186`) join `file.filename` without `os.path.basename(...)`.
4. **No User Identity or Conversation Isolation**: `./app.db` (`sessions`, `chat_history`, `uploaded_documents`, `api_usage_records`) has no `user_id` column. `/api/sessions`, `/api/chat`, `/api/chat/history/{session_id}`, and `/api/analytics/conversations/{session_id}` (which leaks raw STT transcripts inside `metadata_json`) are globally accessible without ownership checks.
5. **Dual LiveKit Token Minting & Multi-Process Worker Boundary**:
   - Both FastAPI (`GET /api/get-join-token`, `GET /api/token` in `app/main.py:207-242`) and Next.js (`GET /api/token` in `frontend/src/app/api/token/route.ts:6-44`) mint LiveKit room JWTs with **no authentication** and hardcoded `"devkey"`/`"secret"` fallbacks, plus a parameter mismatch (`room`/`username` vs `room_name`/`participant_name`).
   - `app/worker/livekit_worker.py` runs as a separate OS process (`IS_WORKER=1`) and proxies RAG/routing back to FastAPI over unauthenticated `POST /api/internal-search` and `POST /api/internal-route`.
6. **Fail-Open RAG Retrieval & No Zero-LLM Abstention**:
   - `search_qdrant` (`app/core/qdrant_client.py:691-743`) executes `Prefetch` + `Fusion.RRF` without a Qdrant `query_filter`, then post-filters via `if payload.get("is_approved") is False: continue` (failing **open** if missing).
   - `OfflineRAGPipeline` (`./qdrant_local_db`) and `execute_blue_green_reindex` (`app/api/rag.py:161-173`) omit `is_approved` / `visibility`, and `record_document` (`app/core/database.py:242`) uses `INSERT OR REPLACE` resetting `is_approved=1`.
   - LangGraph (`app/graph/workflow.py:21`, `app/graph/nodes.py:1259-1342`) transitions unconditionally `retrieve -> generate_answer` and calls the LLM with `MemorySaver` history even when `is_context_relevant=False`.
   - `MemorySaver` (`app/graph/workflow.py:24`) is keyed only by `thread_id=session_id`.
7. **Frontend Gaps**:
   - `frontend/src/middleware.ts` only checks `admin_session.includes(".")` on `/admin/:path*`, leaving `/`, `/settings`, `/analytics`, and all `/api/*` proxies unprotected.
   - 18 Next.js `/api/*` proxy routes drop `cookie`, `authorization`, and `x-csrf-token` headers; `AdminDocumentsPage` calls `/api/upload` instead of `/api/admin/documents`; `AdminRetrievalPage` sends a flat settings object instead of `{ settings: ... }`; `ClientWorkspacePage` calls `GET /api/settings` on mount.
   - Hostname mismatch: `frontend/package.json` runs `next dev -H 127.0.0.1`, `frontend/.env.local` uses `127.0.0.1`, while `start_dev.py:201-202` prints `http://localhost:3000`.
   - [`docs/rbac_prototype_reference.html`](file:///c:/Users/arehman/Desktop/AI%20Projects/VoiceRag/docs/rbac_prototype_reference.html) has been inspected for UI/UX workflows (Login, Accept-Invite password strength + server-locked email/role, Normal User distraction-free chat, Admin Console tabs for Chat/Users & Invites/KB Visibility/AI Settings/Audit Logs). All prototype-only widgets (Quick-Fill, Prototype Nav, Backend Trace drawer, Test 403 button, SQLite DB Inspector) and its `?token=` query-string format will be excluded in favor of `#token=` fragment + `history.replaceState()` and real backend APIs.

---

## 2. Current Architecture Inventory

### 2.1 Runtime & Multi-Process Topology
- **Next.js Frontend** (`localhost:3000` / `127.0.0.1:3000`): App Router UI + server-side `/api/*` Route Handlers (`frontend/src/app/api/**`), launched by `start_dev.py:188-196` via `npm run dev` (`next dev -H 127.0.0.1`).
- **FastAPI Backend** (`127.0.0.1:8000`): Single-worker `uvicorn` (`start_dev.py:170-177`, `run_server.py:6-14`, `reload=True` on Windows `ProactorEventLoop`). Sets `IS_FASTAPI_SERVER=1` (`app/main.py:6`) and exclusively holds the on-disk Qdrant lock (`./qdrant_storage` and `./qdrant_local_db`) and in-process singletons (`SemanticRouter`, `FastEmbed`, `TextCrossEncoder`, `MemorySaver`).
- **LiveKit SFU Server** (`ws://127.0.0.1:7880`): External WebRTC/WebSocket signaling server (`start_dev.py:50-73`).
- **LiveKit Agent Worker** (`app/worker/livekit_worker.py dev`): Separate OS process (`IS_WORKER=1`, `start_dev.py:182-185`). Cannot open on-disk Qdrant (`app/core/qdrant_client.py:88-89`), so it queries `http://127.0.0.1:8000/api/internal-search` and `http://127.0.0.1:8000/api/internal-route`, and writes directly to `./app.db` via `aiosqlite` WAL.

### 2.2 Databases & Persistent Stores
- **Active SQLite DB**: `./app.db` (`app/core/database.py:13`). (`voicerag.db` in root has 0 tables and is unused.)
  - `sessions (session_id PK, created_at, title)` — 215 rows. No `user_id`.
  - `chat_history (id PK, session_id FK, sender, content, citations_json, timestamp)` — 1,749 rows. Missing `(session_id, id)` index; `PRAGMA foreign_keys=ON` is never enabled.
  - `uploaded_documents (id PK, filename UNIQUE, chunk_count, status, uploaded_at, is_approved)` — 1 row. No `visibility` column.
  - `api_usage_records (id PK, request_id, conversation_id, service_type, provider, model_id, ..., metadata_json)` — 1,613 rows. `metadata_json` stores raw STT `transcript` (`livekit_worker.py:1118`).
  - Views: `v_session_usage_summary`, `v_provider_breakdown`.
- **Qdrant Vector Stores**:
  - Primary `./qdrant_storage`: collection/alias `enterprise_kb` (207 points, `payload_schema=[]` — no payload indexes; payload keys: `source_file`, `source`, `chunk_index`, `page_content`, `text`, `is_approved`). Vectors: `"dense"` (384d `BAAI/bge-small-en-v1.5` default) + `"sparse"` (`Qdrant/bm25`).
  - Offline `./qdrant_local_db`: collection `kb_offline_{slug}_{dim}d`. Vectors: `"dense"` (Ollama `qwen3-embedding:0.6b`) + `"bm25"` (`Qdrant/bm25` with IDF). Payload keys: `chunk_id`, `doc_title`, `section_title`, `text`, `body`, `chunk_index` (no `is_approved`, no `visibility`).
- **Config Store**: `.env` + `.config_version.json` (`app/api/settings.py:14, 295`, polled every 2s / per-turn by `ConfigSyncManager` in `app/worker/livekit_worker.py:449-570`).
- **Services Directory Note**: `app/services/` contains live implementations; `backend/services/` contains compatibility re-export shims.

### 2.3 Installed vs Required Python Dependencies (`.venv`)
- Already installed: `PyJWT 2.15.1`, `sqlalchemy 2.1.8`, `fastapi 0.162.2`, `uvicorn 0.54.0`, `qdrant-client 1.20.0`, `pytest 9.2.0`, `httpx 0.28.1`.
- Missing (required for Phases 1 & 6): `argon2-cffi`, `alembic`, `playwright`, and optionally `slowapi` (or clean SQLite/in-memory rate limiter for auth endpoints).

---

## 3. Proposed Authentication & Session Architecture

### 3.1 Separate Auth Database (`data/voicerag_auth.db`)
- Configured via `AUTH_DB_URL=sqlite:///./data/voicerag_auth.db` (excluded in `.gitignore` under `data/`).
- Managed by **SQLAlchemy** + **Alembic** (`alembic/` targeting `AuthBase.metadata` only, never touching `./app.db`).
- SQLite engine PRAGMAs enforced on every connection: `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=30000`, `foreign_keys=ON`.

### 3.2 Authentication & Password Hashing
- **Argon2id (`argon2-cffi`)**: `PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)`. Supports `verify()` + `check_needs_rehash()` on login. No plaintext passwords or SHA-256 password hashing.
- **First-Admin Bootstrap** (FastAPI `lifespan` startup):
  - Executes inside an immediate SQLite transaction (`BEGIN IMMEDIATE`) so concurrent processes cannot race.
  - Checks `SELECT COUNT(*) FROM users WHERE role = 'admin'`.
  - If `0`: validates `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (rejects missing/weak defaults in non-dev mode, or fails safely), hashes with Argon2id, inserts active admin, and appends `ADMIN_BOOTSTRAPPED` to `auth_audit_logs`.
  - Never overwrites an existing admin password on restart.

### 3.3 JWT + HttpOnly Cookie + CSRF Protection
- **JWT Claims** (`HS256`, pinned `algorithms=["HS256"]` on every `jwt.decode`):
  - `sub`: user UUID (`users.id`)
  - `jti`: session UUID (`user_sessions.jti`)
  - `role`: `"user"` or `"admin"` (informational only; DB is authoritative)
  - `token_version`: integer matching `users.token_version`
  - `iss`: `"voicerag-api"`, `aud`: `"voicerag-client"`
  - `iat`, `nbf`, `exp` (`ACCESS_TOKEN_EXPIRE_MINUTES=30`)
- **Validation Chain (`get_current_user`)**:
  1. Extract JWT from `HttpOnly` cookie (`voicerag_session`, `SameSite=Lax`, `Secure=COOKIE_SECURE`, `Path=/`, `Max-Age=1800`).
  2. Decode with pinned `HS256`, `iss`, `aud`, `require=["sub", "jti", "role", "token_version", "exp", "iat", "nbf"]`.
  3. Query `users` + `user_sessions` by `sub` and `jti`: verify user exists, `users.is_active == True`, `users.token_version == claim.token_version`, `user_sessions.revoked_at IS NULL`, `user_sessions.expires_at > now`.
  4. Update `user_sessions.last_seen_at` (throttled e.g. if >60s old to minimize SQLite write contention).
  5. Return DB-backed `AuthenticatedUser(id, email, full_name, role, is_active, token_version, jti)`.
- **CSRF Synchronizer Token (`CSRF_PROTECTION_ENABLED=true`)**:
  - Issue a non-HttpOnly `voicerag_csrf` cookie (`SameSite=Lax`, `Secure=COOKIE_SECURE`, `Path=/`) tied to session `jti` (HMAC-signed `jti` + random nonce) on login / invite redemption.
  - Require `X-CSRF-Token` matching `voicerag_csrf` on all cookie-authenticated `POST`, `PUT`, `PATCH`, `DELETE` routes (with explicit `Origin` validation against `ALLOWED_ORIGINS` on login/logout/accept-invite as well).
  - Never accept `Authorization: Bearer <ADMIN_PASSWORD>` or expose raw JWTs in JSON bodies.

### 3.4 Invitation Onboarding (`user_invitations`)
- **Creation (`POST /api/admin/invitations`)**: Admin only (with recent-auth/password confirmation for `admin` invites). Rejects or revokes existing pending invitations for the same normalized email. Generates `secrets.token_urlsafe(32)`, stores **only** `SHA-256(raw_token)` hex digest in `user_invitations.token_hash`, sets expiry (**48h** for `user`, **8h** for `admin`), logs `INVITE_CREATED`, and returns one-time URL `${APP_BASE_URL}/accept-invite#token=${raw_token}`.
- **Inspection (`GET /api/auth/invite-status` or `POST /api/auth/invite-status`)**: Prefer `POST` (or avoid logging token in query strings if `GET` is needed; note Phase 2 specifies `GET /api/auth/invite-status` — pass via header or query strictly unlogged, returning only `{ valid, email_masked/email, assigned_role, expires_at }` without leaking internals).
- **Redemption (`POST /api/auth/accept-invite`)**: Frontend extracts `#token=...` from `window.location.hash` and immediately clears it via `history.replaceState`. Backend executes atomic `BEGIN IMMEDIATE` transaction:
  - Lookup `token_hash`, validate `used_at IS NULL`, `revoked_at IS NULL`, `expires_at > now`.
  - Atomically claim (`UPDATE user_invitations SET used_at = :now WHERE id = :id AND used_at IS NULL AND revoked_at IS NULL` -> `rowcount == 1`; concurrent second request gets `HTTP 410 Gone`).
  - Insert `users` with `role = invitation.assigned_role` (ignoring any browser-supplied role/email) and Argon2id `password_hash`, create `user_sessions`, log `INVITE_REDEEMED`, issue session + CSRF cookies.

---

## 4. Database Relationships & Ownership Design

```text
data/voicerag_auth.db (SQLAlchemy + Alembic)          ./app.db (aiosqlite WAL + PRAGMA foreign_keys=ON)
┌─────────────────────────────────────────┐           ┌──────────────────────────────────────────────────┐
│ users                                   │           │ sessions                                         │
│  id (UUID PK)                           │◄─logical──│  session_id (TEXT PK)                            │
│  email (TEXT UNIQUE NOCASE INDEX)       │   user_id │  user_id (TEXT INDEXED, nullable for legacy)     │
│  full_name (TEXT)                       │           │  created_at, title                               │
│  password_hash (TEXT Argon2id PHC)      │           └───────────────────────┬──────────────────────────┘
│  role (TEXT: 'user' | 'admin')          │                                   │ FK (session_id) ON DELETE CASCADE
│  is_active (BOOL DEFAULT 1)             │           ┌───────────────────────▼──────────────────────────┐
│  token_version (INT DEFAULT 1)          │           │ chat_history                                     │
│  created_at, last_login_at              │           │  id, session_id (INDEXED), sender, content, ...  │
└───────┬───────────────────────┬─────────┘           └──────────────────────────────────────────────────┘
        │ FK invited_by         │ FK user_id
┌───────▼────────────────┐ ┌────▼────────────────┐    ┌──────────────────────────────────────────────────┐
│ user_invitations       │ │ user_sessions       │    │ uploaded_documents                               │
│  id (UUID PK)          │ │  id (UUID PK)       │    │  id, filename (UNIQUE), chunk_count, status,     │
│  email                 │ │  jti (UNIQUE INDEX) │    │  uploaded_at, is_approved,                       │
│  assigned_role         │ │  user_id (FK)       │    │  visibility ('public'|'admin_only'|'quarantined')│
│  token_hash (UNIQUE)   │ │  created_at         │    └──────────────────────────────────────────────────┘
│  invited_by (FK)       │ │  expires_at         │
│  expires_at, used_at,  │ │  revoked_at         │    ┌──────────────────────────────────────────────────┐
│  revoked_at, created_at│ │  last_seen_at       │    │ api_usage_records                                │
└────────────────────────┘ └─────────────────────┘    │  ..., conversation_id, user_id (INDEXED), ...    │
                                                      └──────────────────────────────────────────────────┘
┌─────────────────────────────────────────┐
│ auth_audit_logs (append-only)           │           ┌──────────────────────────────────────────────────┐
│  id (UUID PK), actor_email, action,     │           │ kb_auth_state (key/value or version table)       │
│  target, details, request_id, created_at│           │  acl_version (INT, bumped on visibility/KB edit) │
└─────────────────────────────────────────┘           └──────────────────────────────────────────────────┘
```

### Conversation Ownership Rules
- **Single-user query isolation**: Every conversation endpoint (`GET /api/sessions`, `GET /api/chat/history/{id}`, `POST /api/chat`, `POST /api/chat/stream`, `PATCH /api/sessions/{id}`, `DELETE /api/sessions/{id}`) derives `user_id = current_user.id` from the DB-backed auth dependency and enforces `WHERE user_id = ?`.
- **Prevent session-ID injection**: `save_chat_message` and `record_api_usage` must never `INSERT OR IGNORE INTO sessions` blindly for an existing `session_id` owned by a different `user_id`; if `sessions.user_id` exists and `!= current_user.id`, reject with `HTTP 403`/`404`.
- **Admin isolation**: Admins querying ordinary chat/session endpoints also see only `WHERE user_id = current_user.id` (their own conversations).
- **Legacy `sessions.user_id IS NULL` rows**: Quarantined from all Normal User queries (`WHERE user_id = ?` excludes `NULL`). Admins can still inspect aggregate usage in `/api/admin/analytics`.

---

## 5. Complete Route Inventory & Permission Matrix

### 5.1 FastAPI Routes (`app/main.py` & `app/api/*`) — All 51 Bindings Classified

| Endpoint | Methods | Current File:Line | Current Auth | Target RBAC Policy | Category |
|---|---|---|---|---|---|
| `/health` | `GET` | `app/main.py:159` | None | **Public** (strip `qdrant_storage` path; expose full diagnostics only via `/api/admin/diagnostics`) | Public |
| `/api/auth/login` | `POST` | `app/api/auth.py:82` | Public | **Public** (Argon2id + rate limit + CSRF/Origin + HttpOnly cookie; remove raw token from JSON) | Public |
| `/api/auth/logout` | `POST` | `app/api/auth.py:106` | None | **Authenticated** (revoke `jti`, clear session + CSRF cookies, CSRF-protected) | Authenticated User |
| `/api/auth/me` | `GET` | `app/api/auth.py:113` | Optional | **Authenticated** (`401` if invalid/expired; returns `{id, email, full_name, role, capabilities}`) | Authenticated User |
| `/api/auth/invite-status` | `GET` | *(New)* | — | **Public** (SHA-256 lookup; returns validity, email, `assigned_role`) | Public |
| `/api/auth/accept-invite` | `POST` | *(New)* | — | **Public** (transactional single-use redemption, Argon2id, Origin/rate-limit) | Public |
| `/api/chat`, `/api/chat/stream` | `POST` | `app/api/chat.py:131,207` | **None** | **Authenticated User** (`get_current_user`, CSRF, own `session_id` only, `role` bound to RAG filter) | Authenticated User / SSE |
| `/api/chat/history/{session_id}` | `GET` | `app/api/chat.py:219` | **None** | **Authenticated User** (`WHERE user_id = current_user.id`) | Authenticated User |
| `/api/sessions` | `GET` | `app/api/chat.py:224` | **None** | **Authenticated User** (`WHERE user_id = current_user.id`) | Authenticated User |
| `/api/sessions/{session_id}` | `PATCH`, `DELETE` | `app/api/chat.py:234,242` | **None** | **Authenticated User** (CSRF + `WHERE user_id = current_user.id` + revoke active LiveKit room on delete) | Authenticated User |
| `/api/sources` | `GET` | `app/api/chat.py:250` | **None** | **Authenticated User** (`user`: `is_approved=1 AND visibility='public'` only; `admin`: `public` + `admin_only`) | Authenticated User |
| `/api/get-join-token`, `/api/token` | `GET` | `app/main.py:207,208` | **None** | **Authenticated User** (bind server `user_id`, `role`, `jti`, owned `session_id` into LiveKit token; `canUpdateOwnMetadata=False`) | Authenticated User / Voice |
| `/api/offline-rag/chat` | `POST` | `app/api/offline_rag_routes.py:111` | **None** | **Authenticated User** (CSRF, strip/disallow arbitrary `chat_base_url`/`ollama_base_url` overrides for non-admins, enforce `visibility` filter) | Authenticated User / SSE |
| `/api/internal-search` | `POST` | `app/main.py:174` | **None** | **Internal Service Only** (`X-Internal-Service-Token` HMAC/constant-time check; requires `user_role` / `allowed_visibilities`) | Internal Service |
| `/api/internal-route` | `POST` | `app/api/internal_router.py:35` | **None** | **Internal Service Only** (`X-Internal-Service-Token` check) | Internal Service |
| `/api/admin/users`, `/api/admin/users/{id}` | `GET`, `PATCH` | *(New)* | — | **Admin Only** (`require_admin`, CSRF on `PATCH`, block self-demote/deactivate & last-admin loss, bump `token_version`) | Admin Only |
| `/api/admin/invitations`, `/api/admin/invitations/{id}` | `POST`, `GET`, `DELETE` | *(New)* | — | **Admin Only** (`require_admin`, CSRF, elevated check for `admin` invites) | Admin Only |
| `/api/admin/audit-logs` | `GET` | *(New)* | — | **Admin Only** (`require_admin`, paginated & filterable) | Admin Only |
| `/api/admin/kb/{doc_id}/visibility` | `PATCH` | *(New)* | — | **Admin Only** (`require_admin`, CSRF, fail-closed payload + SQLite update + cache bump) | Admin Only |
| `/api/admin/settings` | `GET`, `POST`, `PUT` | `app/api/admin.py:54,105` | `require_admin` | **Admin Only** (fix `ADMIN_PASSWORD` masking, CSRF, write-only secrets) | Admin Only / Config |
| `/api/admin/documents*`, `/api/admin/documents/{id}/approval` | `GET`, `POST`, `DELETE`, `PATCH` | `app/api/admin.py:166-255` | `require_admin` | **Admin Only** (CSRF, `os.path.basename` upload sanitization, explicit `visibility`) | Admin Only / File Access |
| `/api/admin/analytics*` | `GET` | `app/api/admin.py:262,277` | `require_admin` | **Admin Only** | Admin Only |
| `/api/admin/diagnostics`, `/api/admin/rag/reindex` | `GET`, `POST` | `app/api/admin.py:292,358` | `require_admin` | **Admin Only** (CSRF on POST) | Admin Only / Diagnostic |
| `/api/settings*` (all 8 handlers) | `GET`, `POST` | `app/api/settings.py:373-682` | **None** | **Admin Only** (`require_admin` + CSRF + `.env` allowlist & newline/bool fixes) | Admin Only / Config |
| `/api/providers*` (`/`, `/models`, `/voices`, `/test`) | `GET`, `POST` | `app/api/discovery.py:250-1047` | **None** | **Admin Only** (`require_admin` + SSRF `base_url` validation on `/test`) | Admin Only / Config |
| `/api/upload`, `/api/documents*` | `POST`, `GET`, `DELETE` | `app/api/upload.py:118-176` | **None** | **Admin Only** (`require_admin`, CSRF, `os.path.basename` + upload size cap) | Admin Only / File Access |
| `/api/rag/reindex*` | `POST`, `GET` | `app/api/rag.py:241,271` | **None** | **Admin Only** (`require_admin`, CSRF, preserve `is_approved` + `visibility`) | Admin Only |
| `/api/analytics/*` | `GET` | `app/api/analytics.py:15-63` | **None** | **Admin Only** (`require_admin`) | Admin Only |
| `/api/local-llm/*` | `GET`, `POST` | `app/api/local_llm_routes.py:40-154` | **None** | **Admin Only** (`require_admin`, CSRF on POST/SSE `/pull`, `/test`, `/detect`) | Admin Only / Config |
| `/api/offline-rag/ingest`, `/api/offline-rag/status` | `POST`, `GET` | `app/api/offline_rag_routes.py:70,138` | **None** | **Admin Only** (`require_admin`, CSRF, URL validation) | Admin Only / File Access |

### 5.2 Next.js Proxies & Pages (`frontend/src/`)
- **Proxy layer (`frontend/src/app/api/**`)**:
  - Replace ad-hoc `fetch` wrappers with a shared `backendProxy` helper forwarding `cookie`, `authorization`, `x-csrf-token`, `content-type`, `accept`, binary `multipart/form-data`, SSE streams, and **all** `Set-Cookie` headers (`getSetCookie()`).
  - **Retire local signing in `frontend/src/app/api/token/route.ts`**: Proxy directly to FastAPI `GET /api/get-join-token` (forwarding cookies) so FastAPI is the single authority validating the user's DB session, `session_id` ownership, and `role`.
- **Page access (`frontend/src/middleware.ts` + client auth bootstrap)**:
  - Public: `/login`, `/accept-invite` (clears `#token=...` immediately via `history.replaceState`).
  - Authenticated (`user` or `admin`): `/` (Normal User Workspace — no admin links/settings/prompts/diagnostics).
  - Admin Only: `/admin/*` (`/admin`, `/admin/users`, `/admin/documents`, `/admin/models`, `/admin/retrieval`, `/admin/analytics`, `/admin/audit`, `/admin/diagnostics`). Retire or admin-redirect `/settings` and `/analytics`.

---

## 6. WebSocket, LiveKit & SSE Security Design

1. **No FastAPI WebSockets exist**; real-time audio uses LiveKit SFU (`ws://127.0.0.1:7880`) and FastAPI SSE (`POST /api/chat`, `POST /api/chat/stream`, `POST /api/offline-rag/chat`).
2. **CORS & Origin Enforcement**:
   - Replace `allow_origins=["*"]` (`app/main.py:137`) with `ALLOWED_ORIGINS` (e.g. `http://localhost:3000`, `http://127.0.0.1:3000` — standardized to one consistent hostname, `http://localhost:3000`, across `start_dev.py`, `frontend/package.json`, and `.env`).
   - Validate `Origin` on auth/token/SSE endpoints and Next.js `/api/token` & `/api/chat`.
3. **Token Issuance & Worker Identity Binding**:
   - FastAPI `GET /api/get-join-token` (`Depends(get_current_user)`) validates that `session_id` belongs to `current_user.id` (or creates a new session owned by `current_user.id`).
   - Mints LiveKit `AccessToken` with `identity = f"user-{current_user.id}"`, `canUpdateOwnMetadata = False`, and HMAC-signed or server-verified metadata `{ "session_id": ..., "user_id": current_user.id, "role": current_user.role, "jti": current_user.jti, "token_version": current_user.token_version }`.
   - On worker join (`app/worker/livekit_worker.py:645`), `livekit_worker` verifies the participant metadata against `data/voicerag_auth.db` (once on join, not per-turn) and binds `user_id`, `role`, `jti`, `token_version` into the session closure and `AgenticVoiceState`.
4. **Multi-Process Session Revocation (Without Breaking Barge-In or 50ms Routing)**:
   - **Why not per-turn HTTP auth checks**: `check_semantic_route` (`livekit_worker.py:338`) has a strict **50ms** timeout, and `search_knowledge_base` uses `asyncio.CancelledError` for Branch A barge-in. Adding blocking auth roundtrips inside `handle_user_query` risks blowing the 50ms budget and stalling audio.
   - **Event-driven + out-of-turn revocation**:
     - On `POST /api/auth/logout`, `PATCH /api/admin/users/{id}` (deactivate/role-change), or `DELETE /api/sessions/{id}`, FastAPI revokes `jti` / increments `token_version` in `data/voicerag_auth.db` AND invokes LiveKit `RoomServiceClient.remove_participant` / `delete_room` for active rooms owned by that user/session.
     - Additionally, `livekit_worker.py`'s existing background `idle_config_watcher` (`lines 910, 1395`, running every 2s **outside** `turn_lock`) checks `user_sessions.revoked_at`, `users.is_active`, `users.token_version`, and JWT `exp` directly against `data/voicerag_auth.db` (indexed PK/JTI read in WAL mode, `<1ms`) and triggers `_cleanup_and_shutdown` / `_cleanup_standard_session` immediately on revocation or expiry.
5. **Frontend Teardown & Resilience**:
   - Guard `AudioDeviceResilience.handleMicTrackEnded` (`frontend/src/components/AudioDeviceResilience.tsx:82-118`) on `room.state === ConnectionState.Connected` and a `isUserDisconnectingRef` so auth-triggered disconnect does not race to re-enable the microphone.
   - Cancel background `graph.ainvoke` tasks in `app/api/chat.py:80-88` when `await request.is_disconnected()` triggers, and wire `request.signal` abort forwarding in `frontend/src/app/api/chat/route.ts`.
6. **Internal Service Auth**:
   - Protect `POST /api/internal-search` and `POST /api/internal-route` with `X-Internal-Service-Token` derived from `INTERNAL_SERVICE_SECRET` (or `JWT_SECRET` HKDF subkey) shared between FastAPI and `livekit_worker`.

---

## 7. RAG Visibility & Authorization Design

### 7.1 Visibility Model & Fail-Closed Legacy Migration
- **Allowed states on `uploaded_documents.visibility`**: `'public'`, `'admin_only'`, `'quarantined'`.
- **Migration**: Existing `uploaded_documents` rows and Qdrant chunks lacking explicit `visibility` classification MUST be set to `'quarantined'` (excluded from all retrieval, surfaced in an Admin migration report) until an Admin classifies each document as `'public'` or `'admin_only'`.
- **Fix `record_document` (`app/core/database.py:238-245`)**: Replace `INSERT OR REPLACE` with `INSERT ... ON CONFLICT(filename) DO UPDATE` preserving `is_approved` and `visibility` unless explicitly supplied.
- **Fix `execute_blue_green_reindex` (`app/api/rag.py:161-173`)**: Read `(is_approved, visibility)` from SQLite before reindexing and stamp both onto every Qdrant chunk payload.

### 7.2 Pre-Retrieval Qdrant Filtering & Authoritative Verification
1. **Payload Indexes**: Create `keyword` index on `visibility`, `source_file`, `source` and `bool` index on `is_approved` in `init_qdrant()`, `execute_blue_green_reindex()`, and `OfflineRAGPipeline._ensure_collection()`.
2. **Pre-Retrieval Filter** (`enterprise_kb` in `qdrant_client.py:691-717` AND `qdrant_local_db` in `offline_rag_pipeline.py:349-367`):
   - Normal User: `must=[is_approved == True, visibility == "public"]`
   - Admin: `must=[is_approved == True, visibility IN ["public", "admin_only"]]`
   - Attach this `Filter` to **both** `Prefetch(...)` branches (dense & sparse/BM25) AND `query_points(query_filter=...)` so restricted chunks never enter candidate pools or consume top-K slots.
3. **Authoritative Post-Retrieval Verification**:
   - Before the `>= 0.90` cosine fast-path (`qdrant_client.py:777`), before `CrossEncoder` reranking (`qdrant_client.py:801`, `offline_rag_pipeline.py:374`), and before any backfill:
     - Verify chunk payload has `is_approved is True` and `visibility in allowed_visibilities` (fail closed on missing/null).
     - Batch-check `SELECT filename, is_approved, visibility FROM uploaded_documents WHERE filename IN (...)` in `./app.db`; drop any chunk whose SQLite record is missing, unapproved, quarantined, or unauthorized.

### 7.3 Deterministic Zero-LLM Abstention Gate
- Wire `route_after_retrieval` (`app/graph/edges.py:12-16`) in `app/graph/workflow.py:21` so `is_context_relevant == False` (including 0 authorized chunks) routes to a deterministic `abstain` node (or immediate short-circuit in `generate_answer_node` before LLM setup and before reading `MemorySaver` history).
- Emits localized `FALLBACK_STRICT_RESPONSE` (EN/HI/AR), sets `citations=[]`, logs `RAG_ABSTENTION_GATE`, and makes **zero** LLM or reranker calls.
- Preserves existing Gate 2 (`classify_social_intent`) and Gate 2.5 (`SemanticRouter`) for greetings/chitchat (`"hello"`, `"thank you"`, etc.) without triggering KB abstention.
- Also fix `translate_query_node` (`app/graph/nodes.py:648-662`) so factual questions about newly uploaded docs (e.g. executive bonus PDFs not matching hardcoded `DOMAIN_CUES_REGEX`) still run retrieval instead of skipping Qdrant.

### 7.4 Cache & Checkpointer Isolation
- **LangGraph `MemorySaver`**: Namespace `thread_id` as `f"{user_id}::{role}::{session_id}"` in both `app/api/chat.py` and `app/worker/livekit_worker.py`, and validate session ownership before invoking the graph.
- **Any Retrieval/Answer Cache**: Must key on `(user_role, tuple(sorted(allowed_visibilities)), acl_version, query_params)` and increment `acl_version` on every upload, delete, approval, visibility change, or reindex.
- **Fail-Closed `PATCH /api/admin/kb/{doc_id}/visibility`**:
  - `admin_only -> public`: verify chunk inventory -> update Qdrant payloads -> verify updated chunks -> update SQLite `visibility='public'` -> bump `acl_version` -> audit `KB_VISIBILITY_CHANGED`.
  - `public -> admin_only`: immediately update SQLite `visibility='admin_only'` & bump `acl_version` (authoritative verifier blocks Normal Users instantaneously) -> update Qdrant payloads -> verify completeness -> audit `KB_VISIBILITY_CHANGED`. Record incomplete transitions in a reconciliation status field so an Admin can retry.

---

## 8. Migration Strategy & Phased Implementation Roadmap

Each phase executes brick-by-brick with real database inspection, automated tests, and browser/API verification before advancing:

- **Phase 1**: Install `argon2-cffi`, `alembic`, `playwright`; configure `.env` + `.gitignore` (`data/`, `*.db*`); standardize `localhost:3000` / `ALLOWED_ORIGINS`; build `app/auth/` models, `data/voicerag_auth.db`, Alembic initial migration, Argon2id hasher, `auth_audit_logs`, and transactional first-admin bootstrap.
- **Phase 2**: Implement JWT (`HS256`, `jti`, `token_version`, `iss`/`aud`), `HttpOnly` cookie, CSRF synchronizer token, rate limiting, `/api/auth/{login,logout,me,invite-status,accept-invite}`, and transactional single-use invitation redemption.
- **Phase 3**: Implement `get_current_user` / `require_admin`, `/api/admin/{users,invitations,audit-logs}`, lock down all unauthenticated sibling endpoints (`/api/settings*`, `/api/providers*`, `/api/upload`, `/api/documents*`, `/api/rag/*`, `/api/analytics/*`, `/api/local-llm/*`, `/api/offline-rag/*`), add `sessions.user_id` ownership isolation + `chat_history` index in `app.db`, secure `/api/get-join-token`, `/api/internal-search`, `/api/internal-route`, and LiveKit worker join/idle revocation.
- **Phase 4**: Add `uploaded_documents.visibility`, legacy quarantine migration, Qdrant payload indexes + pre-retrieval filters (`enterprise_kb` & `qdrant_local_db`), authoritative SQLite chunk verification, zero-LLM abstention gate, `MemorySaver` role namespacing, `acl_version` cache invalidation, and `PATCH /api/admin/kb/{doc_id}/visibility`.
- **Phase 5**: Standardize Next.js shared proxy (`getSetCookie()`, `x-csrf-token`, binary upload support, `/api/token` delegation), update `middleware.ts`, build `/login` and `/accept-invite`, isolate Normal User Workspace (`/`), and complete Admin Console (`/admin/users`, `/admin/documents`, `/admin/models`, `/admin/retrieval`, `/admin/analytics`, `/admin/audit`, `/admin/diagnostics`).
- **Phase 6**: Full security audit, real Qdrant isolation tests (with LLM call instrumentation), LiveKit/WebSocket/SSE revocation tests, VoiceRAG multilingual EN/HI/AR & barge-in regression tests, Playwright E2E scenarios 1–4, and final reports (`docs/rbac_security_test_report.md`, `docs/rbac_implementation_report.md`).

---

## 9. Regression Risks & Mitigations

| Risk | Affected Area | Mitigation |
|---|---|---|
| **50ms Semantic Router / Turn Latency Regression** | `app/worker/livekit_worker.py` (`check_semantic_route`) | Never perform blocking FastAPI auth calls per voice turn; authenticate at token minting, verify on room join, and run revocation polling in out-of-turn `idle_config_watcher` (`<1ms` indexed SQLite WAL check). |
| **Barge-In / Audio Teardown Breakage** | `livekit_worker.py` (`CancelledError`), `AudioDeviceResilience.tsx` | Never acquire `turn_lock` for auth checks; never catch `CancelledError` inside auth wrappers; gate `handleMicTrackEnded` on `ConnectionState.Connected` and disconnect reason. |
| **Multilingual (EN/HI/AR) or Greeting Regressions** | `intents.py`, `semantic_router.py`, `nodes.py`, `adapters.py` | Keep `user_id`/`role` out of prompt text; preserve Gate 2 social routing; ensure zero-LLM abstention triggers only for KB retrieval paths (`route == "rag"`), returning localized EN/HI/AR fallback strings. |
| **Factual Query Bypass in `translate_query_node`** | `app/graph/nodes.py:648-662` | Audit `DOMAIN_CUES_REGEX` gating so non-social factual queries against newly uploaded/public/admin PDFs do not skip Qdrant retrieval. |
| **`.env` Corruption / Buggy Type Coercion** | `app/api/settings.py:234-292,530`, `app/api/admin.py:141-152` | Add file lock, newline escaping/validation, key allowlist, proper `bool`/`Optional[str]` parsing, and mask `ADMIN_PASSWORD` / secrets strictly server-side. |
| **Broken Admin UI Endpoints** | `frontend/src/app/admin/documents/page.tsx`, `retrieval/page.tsx` | Route documents page to `/api/admin/documents` (fixing binary multipart proxy) and wrap retrieval settings payload as `{ settings: ... }`. |
| **Split Hostname Cookie Loss (`127.0.0.1` vs `localhost`)** | `start_dev.py`, `frontend/package.json`, `.env`, `CORSMiddleware` | Standardize on one hostname (`http://localhost:3000` or `http://127.0.0.1:3000`) across Next.js dev script, `APP_BASE_URL`, `ALLOWED_ORIGINS`, and startup banner. |
