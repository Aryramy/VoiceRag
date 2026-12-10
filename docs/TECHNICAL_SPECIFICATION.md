# VoiceRag Technical Specification

> **Document Scope & Grounding Policy**: Every version, module path, endpoint, SQLite schema, model ID, environment variable, and runtime behavior in this specification is verified directly against the VoiceRag repository (`app/`, `frontend/`, `alembic/`, `requirements.txt`, `frontend/package-lock.json`, `.env.example`, and `.venv`). Live credentials, API keys, passwords, and `.env` secret values are intentionally omitted.

---

## 1. System Overview & Runtime Topology

VoiceRag is an enterprise multilingual Retrieval-Augmented Generation (RAG) platform supporting **Text Chat (SSE)**, **Modular Voice (`STT → RAG/LLM → TTS`)**, and **Provider-Agnostic Bidirectional Live Voice (`Gemini Multimodal Live` & `OpenAI Realtime`)**.

### 1.1 Dual-Workspace Architecture
1. **Client Workspace (`/`)**: Authenticated conversational workspace for end users and administrators featuring SSE-streamed text RAG chat, inline clickable document citations (`[1]`, `[2]`), a dynamic voice stage & orb (`VoiceStage`, `VoiceOrb`), live WebRTC voice streaming (`LiveKitVoiceBridge`), Push-to-Talk or Hands-Free input, approved sources drawer (`SourcesDrawer`), session management, and a real-time per-user **Spend (USD) & Token Quota meter** (`GET /api/quota/me`, SSE `quota_status`, and LiveKit `lk.quota.*` alerts).
2. **Admin Control Plane (`/admin/*`)**: Role-gated administration portal (`require_admin` backend + `<AdminGuard>` frontend) providing:
   - **AI Provider & Voice Control Center (`/admin/models`)**: Decoupled Text LLM provider selection, Write-Only Secrets Vault, Voice Engine switcher (`modular_tts`, `gemini_live`, `openai_realtime`), Live Voice stream handshake tests, and 4-channel Persona Compiler preview.
   - **Knowledge Base, Versions & Privacy Governance (`/admin/documents`)**: Multi-format ingestion (`.pdf`, `.docx`, `.xlsx`, `.csv`, `.pptx`, `.md`, `.txt`, `.json`, `.yaml`/`.yml`, `.png`/`.jpg`/`.webp`), zero-downtime chunk-hash delta sync, version history & 1-click rollback, `Strict Local-Only` privacy lock, `needs_ocr` detection, document approval toggles, fail-closed `public` vs `admin_only` visibility management, and Qdrant reconciliation.
   - **Telemetry & Cost Analytics (`/admin/analytics`)**: Per-request & per-session token/audio/cost ledger, `Live Voice Cost` KPI card, per-user spend vs. active quota usage/status breakdown, and CSV export.
   - **User Management, Invitations, Quotas & Security Audit (`/admin/users`, `/admin/audit-logs`)**: Account lifecycle management, single-use invitation issuance (with per-invite initial quota overrides and global defaults for non-admin users), per-user recurring budgets / lifetime credits, one-off top-ups, non-destructive resets, pause controls, and append-only security audit inspection.
   - **Vector Retrieval, Diagnostics & Local LLM (`/admin/retrieval`, `/admin/diagnostics`)**: Blue-Green Qdrant reindexing, live component health heartbeat, and local Ollama / OpenAI-compatible runtime discovery.

### 1.2 Runtime Process Inventory

| Process / Service | Entrypoint | Default Bind / Port | Role & Inter-Process Protocol |
| :--- | :--- | :--- | :--- |
| **FastAPI Backend** (`IS_FASTAPI_SERVER=1`) | `app/main.py` (`uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`) | `127.0.0.1:8000` | REST + SSE HTTP server; owns embedded Qdrant disk lock (`./qdrant_storage`, or remote `QDRANT_URL`), FastEmbed/Reranker singletons, SQLite writes (`app.db`, `data/voicerag_auth.db`, `data/langgraph_checkpoints.db`), Auth/RBAC, per-user Quota enforcement (`app/core/quotas.py`), and `/api/internal-search`, `/api/internal-route`, & `/api/internal-quota/check` proxy endpoints for the worker. |
| **Next.js Frontend & BFF** | `frontend/` (`npm run start` / `next start`) | `localhost:3000` | Next.js 14 App Router UI and Same-Origin Backend-For-Frontend (BFF) API proxy (`frontend/src/lib/bffProxy.ts`) forwarding cookies/CSRF/SSE streams & HTTP `429` quota payloads to `FASTAPI_BACKEND_URL` (`http://127.0.0.1:8000`). |
| **LiveKit Voice Worker** (`IS_WORKER=1`) | `app/worker/livekit_worker.py dev` | Registers via WebSocket to LiveKit (`ws://127.0.0.1:7880`); internal agent HTTP health server on ephemeral port (e.g., `:58008`) | Runs LiveKit `AgentServer` / `AgentSession`; executes Branch A (Live Realtime) or Branch B (Modular Silero VAD + STT + LangGraph/FastAPI Proxy + TTS); proxies vector search (`POST /api/internal-search`), semantic routing (`POST /api/internal-route`), & mid-call quota checks (`POST /api/internal-quota/check`) over `X-Internal-Service-Token`. |
| **LiveKit Signaling / Media Server** | `bin/livekit-server.exe --dev` (external binary) | `127.0.0.1:7880` (WS/HTTP) + WebRTC media ports | Real-time WebRTC audio transport, room dispatch, participant data packets, and participant attribute updates. |
| **Local LLM / Offline Embeddings Runtime** *(Optional)* | External Ollama (`http://127.0.0.1:11434`), LM Studio, llama.cpp, or vLLM | `127.0.0.1:11434` (Ollama default) | Serves local chat models (`qwen3.5:4b`, `gemma3:1b`, `qwen3:8b`) via OpenAI-compatible `/v1/chat/completions` or Ollama `/api/chat` and `/api/embed`. |
| **Vector Store (Qdrant)** | In-process inside FastAPI (`AsyncQdrantClient(path=...)` default, or `url=QDRANT_URL`) | On-disk (`./qdrant_storage`, `./qdrant_local_db`) — or remote Qdrant server when `QDRANT_URL` is configured | Embedded hybrid dense+sparse vector search inside the FastAPI process (single-process `portalocker` file lock requiring `--workers 1`), or remote Qdrant server. |

### 1.3 Request Flow Architecture Diagrams

#### (a) Text RAG Chat Flow (`POST /api/chat/stream`)
```mermaid
flowchart LR
    Browser["Browser Client (/ + AuthContext)"] -->|"POST /api/chat + Cookie + X-CSRF-Token"| BFF["Next.js BFF (/api/chat/route.ts)"]
    BFF -->|"SSE Stream Proxy"| FastAPI["FastAPI (app/api/chat.py)"]
    FastAPI -->|"Depends(get_current_user) + role"| AuthDB[("data/voicerag_auth.db")]
    FastAPI -->|"Graph Invoke (thread_id=session_id)"| LG["LangGraph (app/graph/workflow.py)"]
    LG -->|"Gate 1-3 + Translation"| TQ["translate_query_node"]
    TQ -->|"Needs RAG"| Ret["retrieve_node -> Qdrant Hybrid + BAAI/bge-reranker-base"]
    TQ -->|"Social / Conversational"| Gen["generate_answer_node (persona_compiler text)"]
    Ret -->|"0 chunks pass threshold"| Abst["abstain_node (Zero-LLM fallback)"]
    Ret -->|"Approved & Role-Filtered Chunks"| Gen
    Gen -->|"External/Local LLM Stream"| LLM["Gemini / OpenAI / OpenRouter / CheaperInference / Ollama"]
    FastAPI -->|"Persist turns + api_usage_records"| AppDB[("app.db")]
```

#### (b) Modular Voice Flow (`VOICE_ENGINE_MODE="modular_tts"`)
```mermaid
flowchart LR
    Mic["Browser WebRTC Audio"] -->|"WebRTC Media"| LK["LiveKit Server (:7880)"]
    LK <-->|"RTC Room"| Worker["LiveKit Worker (Branch B: livekit_worker.py)"]
    Worker -->|"VAD Turn Segmentation"| Silero["Silero VAD"]
    Silero -->|"Audio Frames"| STT["STT Adapter (Gemini / OpenAI / OpenRouter / CheaperInference)"]
    STT -->|"Noise & Social Gates (Gates 1-2)"| IntRoute["POST /api/internal-route (HMAC Token)"]
    IntRoute -->|"Gate A: SemanticRouter"| FastAPI["FastAPI (:8000)"]
    Worker -->|"LangGraph RAG + response_mode=voice"| GraphW["LangGraph -> POST /api/internal-search"]
    GraphW --> FastAPI
    FastAPI -->|"Role-Filtered Qdrant Hybrid Search"| Qdrant[("./qdrant_storage")]
    Worker -->|"Spoken Prose (Markdown/Citations Stripped)"| TTS["TTS Adapter (GeminiTTS / OpenAI / OpenRouter / CheaperInference)"]
    TTS -->|"Synthesized PCM Frames"| LK
```

#### (c) Live Realtime Voice Flow (`gemini_live` | `openai_realtime`)
```mermaid
flowchart LR
    Client["Browser WebRTC Audio"] <-->|"WebRTC Audio + Data Channel"| LK["LiveKit Server (:7880)"]
    LK <-->|"AgentSession (Branch A)"| Worker["LiveKit Worker (VoiceEngineFactory)"]
    Worker -->|"VOICE_ENGINE_MODE=gemini_live"| Gem["GeminiLiveAdapter (BidiGenerateContent v1alpha WebSocket)"]
    Worker -->|"VOICE_ENGINE_MODE=openai_realtime"| OAI["OpenAIRealtimeAdapter (GA /v1/realtime WebSocket)"]
    Gem -->|"Tool Call: search_knowledge_base(query)"| Tool["retrieve_kb_tool_payload(user_role)"]
    OAI -->|"Tool Call: search_knowledge_base(query)"| Tool
    Tool -->|"X-Internal-Service-Token"| FastAPI["FastAPI /api/internal-search -> Qdrant"]
    FastAPI -->|"Grounded Chunks"| Tool
    Tool -->|"Grounded Facts"| Worker
    Worker -->|"metrics_collected -> cached text/audio tokens"| Telemetry[("app.db: api_usage_records")]
```

---

## 2. Core Tech Stack & Verified Dependency Inventory

### 2.1 Runtime Versions
- **Python**: `3.12.15` (MSC v.1944 64-bit AMD64, `.venv`)
- **Node.js**: `v26.13.1`
- **npm**: `11.20.0`
- **Next.js**: `14.2.0`
- **React / React DOM**: `18.3.1`
- **TypeScript**: `5.9.3` (declared `^5.4.0` in `frontend/package.json`)

### 2.2 Backend Frameworks & Libraries

| Package | Requirement (`requirements.txt`) | Installed (`.venv`) | Role in VoiceRag |
| :--- | :--- | :--- | :--- |
| `fastapi` | `>=0.110.0` | `0.162.2` | Core async HTTP/SSE REST API server and router architecture |
| `uvicorn` (`uvicorn[standard]`) | `>=0.28.0` | `0.54.0` | ASGI server hosting `app.main:app` |
| `starlette` | *(transitive)* | `1.10.0` | ASGI middleware, request/response primitives |
| `pydantic` | `>=2.6.0` | `2.14.3` | Request/response DTO validation & provider specs |
| `pydantic-settings` | `>=2.2.0` | `2.16.2` | Type-safe `.env` configuration loader (`app/config.py`) |
| `SQLAlchemy` | `>=2.0.0` | `2.1.8` | Sync ORM & session management for `data/voicerag_auth.db` |
| `alembic` | `>=1.14.0` | `1.20.1` | Schema migrations for authentication & RBAC database |
| `aiosqlite` | `>=0.20.0` | `0.22.1` | Non-blocking async SQLite driver for `app.db` |
| `argon2-cffi` | `>=25.1.0` | `25.1.0` | Genuine Argon2id password hashing & PHC verification |
| `PyJWT` | `>=2.10.0` | `2.15.1` | HS256 JWT minting/verification & LiveKit token signing |
| `cryptography` | *(transitive)* | `50.0.2` | Underlying cryptographic primitives for JWT & TLS |
| `httpx` | `>=0.27.0` | `0.28.1` | Persistent async connection pools for worker-to-API proxy & upstream provider REST calls |
| `aiohttp` | *(transitive)* | `3.14.5` | Direct WebSocket client for OpenAI Realtime handshake verification (`app/api/discovery.py`) |
| `websockets` | *(transitive)* | `17.4` | WebSocket transport support for Live APIs and LiveKit |
| `python-multipart` | `>=0.0.9` | `0.0.33` | Multipart file upload handling (`POST /api/upload`, `POST /api/admin/documents/upload`) |
| `python-dotenv` | `>=1.0.1` | `1.2.4` | `.env` reading & runtime environment sync |
| `psutil` | `>=5.9.0` | `7.2.2` | Hardware RAM/CPU/GPU profiling (`app/services/local_llm_service.py`) |
| `aiofiles` | *(transitive)* | `25.1.0` | Async file I/O support |
| `orjson` | *(transitive)* | `3.13.0` | High-speed JSON serialization |

### 2.3 AI, Voice & RAG SDKs

| Package | Requirement (`requirements.txt`) | Installed (`.venv`) | Role in VoiceRag |
| :--- | :--- | :--- | :--- |
| `langgraph` | `>=0.0.30` | `1.2.20` | StateGraph workflow orchestration (`translate_query → retrieve → generate_answer / abstain`) |
| `langgraph-checkpoint-sqlite` | `>=0.0.1` | `3.1.3` | Persistent `AsyncSqliteSaver` checkpointing wired to WAL-mode `data/langgraph_checkpoints.db` during FastAPI lifespan (`MemorySaver` fallback for isolated tests/worker) |
| `langchain-core` | `>=0.1.30` | `1.7.6` | `BaseMessage`, `HumanMessage`, `AIMessage`, `SystemMessage` abstractions |
| `langchain-openai` | `>=0.0.8` | `1.7.4` | Streaming chat client for OpenAI, OpenRouter, and CheaperInference (`ChatOpenAI`) |
| `langchain-community` | `>=0.4.0` | `0.4.2` | Hosts `FastEmbedEmbeddings` wrapper for local BGE embeddings |
| `langchain-text-splitters` | *(transitive)* | `1.1.3` | Markdown header/block-aware text splitter (`Language.MARKDOWN`) |
| `google-genai` | `>=3.1.0` | `3.1.0` | Google Gemini text generation, TTS audio synthesis, query translation, embeddings, & Live Bidi config |
| `openai` | *(transitive)* | `3.46.0` | OpenAI Realtime types (`SemanticVad`, `ServerVad`, `AudioTranscription`), REST STT/TTS/embeddings |
| `livekit-agents` | `>=0.8.0` | `1.8.11` | Voice agent runtime (`AgentServer`, `AgentSession`, `Agent`, `@llm.function_tool`) |
| `livekit-api` | `>=0.6.0` | `1.2.2` | LiveKit JWT room grant generation (`AccessToken`, `VideoGrants`) & room eviction (`RoomService`) |
| `livekit-plugins-openai` | `>=0.8.0` | `1.8.11` | OpenAI Realtime model (`realtime.RealtimeModel`), OpenAI STT & patched OpenAI-compatible TTS |
| `livekit-plugins-google` | `>=1.8.11` | `1.8.11` | Gemini Live `realtime.RealtimeModel` (`v1alpha`) and `GeminiSTT` |
| `livekit-plugins-silero` | `>=0.8.0` | `1.8.11` | Local neural Voice Activity Detection (`silero.VAD`) |
| `qdrant-client` | `>=1.15.3,<2.0.0` | `1.20.0` | Embedded local (`path=QDRANT_STORAGE_PATH`) or remote (`url=QDRANT_URL`) hybrid vector DB client (`Dense + Sparse BM25 + RRF Fusion`) |
| `fastembed` | `>=0.9.0` | `0.9.1` | ONNX local dense embeddings (`BAAI/bge-small-en-v1.5`), sparse `Qdrant/bm25`, & `TextCrossEncoder` (`BAAI/bge-reranker-base`, `BAAI/bge-reranker-v2-m3`) used by primary Qdrant and `OfflineRAGPipeline` |
| `pypdf` | `>=5.0.0` | `7.3.1` | BSD-3-Clause page-by-page PDF text & metadata extraction (commercially permissive replacement for PyMuPDF) |
| `pdfplumber` | `>=0.11.4` | `0.11.11` | MIT table-preserving PDF extraction processed in bounded 25-page batches with per-page `flush_cache()` |
| `pypdfium2` | `>=4.30.0` | `5.15.2` | Apache-2.0 / BSD-3-Clause scanned PDF page rasterizer (prebuilt wheel, zero Poppler/C++ Build Tools) |
| `python-docx` / `python-pptx` | `>=1.1.2` / `>=1.0.2` | `1.2.0` / `1.0.2` | MIT OOXML Word (`.docx`) & PowerPoint (`.pptx`) parsers |
| `openpyxl` / `defusedxml` | `>=3.1.5` / `>=0.7.1` | `3.1.5` / `0.7.1` | MIT streaming `read_only=True, data_only=True` Excel (`.xlsx`) parser with PSFL XML XXE/entity-expansion protection |
| `Pillow` / `PyYAML` | `>=10.4.0` / `>=6.0.2` | `13.0.0` / `6.0.3` | MIT-CMU image magic-byte/OCR prep (`.png`/`.jpg`/`.webp`) & MIT YAML (`safe_load_all`) parsing |
| `numpy` | `>=1.26.0` | `2.5.4` | Normalized vector cosine scoring & L2 similarity computations |
| `onnxruntime` | *(transitive)* | `1.31.1` | Local CPU inference engine for FastEmbed / Silero / BGE models |
| `prometheus_client` / `opentelemetry-*` | *(transitive via LiveKit/Uvicorn)* | `0.26.0` / `1.45.2` | Transitive metrics & OTel instrumentation dependencies |

### 2.4 Frontend Stack & UI Libraries (`frontend/package.json` & `frontend/package-lock.json`)

| Package | Declared (`package.json`) | Locked (`package-lock.json`) | Role |
| :--- | :--- | :--- | :--- |
| `next` | `14.2.0` | `14.2.0` | React App Router framework, static/dynamic route compilation & BFF API routes |
| `react` / `react-dom` | `^18.2.0` | `18.3.1` | Core UI runtime |
| `typescript` | `^5.4.0` | `5.9.3` | Static type checking |
| `tailwindcss` | `^3.4.0` | `3.4.19` | Utility-first dark-mode UI styling |
| `@livekit/components-react` | `^2.6.0` | `2.9.25` | `LiveKitRoom`, `RoomAudioRenderer`, `useVoiceAssistant`, `useRoomContext` hooks |
| `@livekit/components-styles` | `^1.1.0` | `1.2.0` | Base LiveKit component CSS |
| `livekit-client` | `^2.5.0` | `2.23.0` | Browser WebRTC track, audio device, & data-channel SDK |
| `lucide-react` | `^0.350.0` | `0.350.0` | UI icon system |
| `react-dropzone` | `^14.2.3` | `14.4.1` | Drag-and-drop KB file uploads |
| `clsx` / `tailwind-merge` | `^2.1.0` / `^2.2.0` | `2.1.1` / `2.6.1` | Dynamic class composition |

### 2.5 Dev, Testing & Workspace Tooling (Non-Runtime)

| Tool / Package | Location / Version | Classification | Purpose |
| :--- | :--- | :--- | :--- |
| `pytest` | `9.2.0` (`.venv`, `requirements.txt>=8.0.0`) | Dev / Testing | Python unit, API, RAG, and RBAC regression test runner |
| `playwright` | `1.65.3` (`.venv`) | Dev / Testing | Browser E2E test harness (`tests/test_rbac_e2e_playwright.py`) |
| `requests` | `2.34.2` (`requirements.txt>=2.31.0`) | Dev / Scripts | Used by test/eval scripts |
| `@m4ykeldev/notebooklm-mcp` | `^0.5.1` (root `package.json`) | Dev / IDE Tooling | Workspace-level MCP tool package (not imported by `app/` or `frontend/src/`) |
| `graphify` (`graphify-mcp`) | `.agents/mcp_config.json` & `.agents/rules/graphify.md` | Dev / IDE Tooling | Local code knowledge graph (`graphify-out/`) for AI-assisted navigation |

---

## 3. Authentication, Authorization & Security Architecture

### 3.1 Authentication & Immediate Revocation Flow
1. **Password Hashing (`app/auth/password.py`)**: Uses genuine **Argon2id** (`argon2.PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)`).
   - Login checks apply constant-cost dummy Argon2id verification (`_DUMMY_ARGON2ID_HASH`) when the email does not exist to eliminate timing-based user enumeration.
   - `check_needs_rehash()` upgrades outdated hashes upon login.
   - Password policy requires ≥ 8 chars and ≥ 2 character classes for standard users (`min_len=12` and `3` character classes for production bootstrap admin); common weak/placeholder passwords and known insecure default bootstrap passwords are rejected (`is_weak_password`).
2. **Session JWT Signing & Transport (`app/auth/jwt.py`, `app/auth/sessions.py`)**:
   - Algorithm pinned to **`HS256`** (`JWT_ALGORITHM = "HS256"`, verifying header `alg == "HS256"` before decode).
   - Mandatory claims enforced by `jwt.decode`: `sub` (user UUID), `jti` (session UUID), `role` (`"user" | "admin"`), `token_version` (`int`), `iss` (`"voicerag-api"`), `aud` (`"voicerag-client"`), `iat`, `nbf`, `exp`.
   - `JWT_SECRET` must be ≥ 32 characters (validated at startup in production and before any sign/verify).
   - TTL defaults to `ACCESS_TOKEN_EXPIRE_MINUTES = 30`.
   - Delivered exclusively in an **HttpOnly, SameSite=Lax** cookie named `voicerag_session` (legacy `admin_session` cookie is cleared automatically).
3. **Database-Backed Session & Immediate Revocation (`is_session_valid`)**:
   - Every authenticated request (`get_current_user` in `app/auth/dependencies.py`) validates: (a) signature & expiry, (b) `user.is_active == True`, (c) `user.token_version == claims["token_version"]`, and (d) matching `UserSession` row exists where `revoked_at IS NULL` and `expires_at > now`.
   - Role demotions, account deactivation, password changes/revocation, or logout atomically increment `user.token_version` and/or set `UserSession.revoked_at` in SQLite—and trigger best-effort LiveKit room eviction via `evict_user_voice_rooms(user_id)`.

### 3.2 RBAC Model & Knowledge Base Visibility Scoping
- **Roles**: Strictly two database-backed roles (`CheckConstraint("role IN ('user', 'admin')")`):
  - `user` capabilities: `chat:use`, `kb:read_public`, `conversations:own`
  - `admin` capabilities: `chat:use`, `kb:read_all`, `kb:write`, `users:invite`, `users:manage`, `settings:edit`, `audit:read`
- **FastAPI Server-Side Dependencies (`app/auth/dependencies.py`)**:
  - `get_current_user`: Enforces valid JWT cookie, active DB session, `token_version`, and CSRF (`enforce_csrf`).
  - `require_admin`: Wraps `get_current_user`; checks `current_user.role == "admin"`, logs `ACCESS_DENIED_403` to `auth_audit_logs` on failure, and returns `403`.
  - `require_internal_service` (`app/auth/internal_service.py`): Derives a deterministic HMAC-SHA256 service token from `JWT_SECRET` (`b"voicerag-internal-service-v1"`) verified via constant-time `hmac.compare_digest` on `X-Internal-Service-Token` for worker-to-backend RPC (`/api/internal-search`, `/api/internal-route`, `/api/internal-quota/check`).
- **Fail-Closed Knowledge Base Scoping (`app/auth/acl.py`, `app/core/qdrant_client.py`)**:
  - Documents have visibility states `'public' | 'admin_only' | 'quarantined'` (legacy pre-RBAC rows migrate to `'quarantined'`, never exposed).
  - `allowed_visibilities_for_role(role)` returns `("public", "admin_only")` only for `'admin'`; all other roles fail-closed to `("public",)`.
  - Pre-retrieval Qdrant `Filter(must=[is_approved == True, visibility in eff_visibilities], must_not=[is_active == False, (strict_local_only == True when not is_local_llm)])` plus post-retrieval authoritative verification against SQLite `uploaded_documents` ensure neither Qdrant payload drift, superseded versions, nor worker proxy requests can leak restricted or `strict_local_only` chunks to cloud LLMs/voice engines.
  - `auth_acl_state.kb_acl_version` increments atomically on upload, delta-sync cutover, rollback, visibility/privacy change, deletion, or reindex (`bump_kb_acl_version()`), invalidating in-memory retrieval caches (`build_auth_scoped_cache_key` includes `role`, `vis`, `acl_version`, `is_local`, `query`).

### 3.3 Invitation & Account Lifecycle
- **Single-Use Invitations (`app/auth/invitations.py`)**:
  - Admin generates a 32-byte URL-safe token (`secrets.token_urlsafe(32)`); only the **SHA-256 hex digest** (`token_hash`) is persisted in `user_invitations`.
  - Issuing an invitation for an email automatically revokes prior pending invitations for that normalized email.
  - Elevated confirmation (`confirm_password` or login within 10 minutes / `600s`) is required to invite a new `admin`.
  - TTLs: **48 hours** for `user`, **8 hours** for `admin`.
  - Redemption (`accept_invitation_transactional`) executes an atomic conditional `UPDATE user_invitations SET used_at = :now WHERE id = :id AND used_at IS NULL AND revoked_at IS NULL AND expires_at > :now`, preventing concurrent redemption races. When `initial_quota_json` is present on the invitation (explicit override or snapshotted from global `DEFAULT_QUOTA_*` on non-admin `user` invites; `admin` invites default to Unlimited unless explicitly capped), `user_quotas` is inserted inside the same SQLite `BEGIN IMMEDIATE` transaction.
- **Account Management Guards (`app/auth/admin_router.py`)**:
  - Admins cannot demote or deactivate themselves; last active admin safeguard prevents locking out admin control; deleted users must be non-admin (`role != "admin"`), deactivated (`is_active == False`), and must not own issued invitations (`ON DELETE RESTRICT` FK check). Deletion deletes user `UserSession` rows, conversations, and evicts active LiveKit rooms (`evict_user_voice_rooms`).

### 3.4 Security Controls
- **Write-Only Secrets Vault (`app/api/settings.py`)**:
  - `SECRET_KEYS` (12 keys including provider API keys & `LIVEKIT_API_*`) are masked on `GET /api/settings` & `GET /api/admin/settings` via `mask_secret()` (`"********"` for short keys or `prefix...suffix` for longer keys). `FORBIDDEN_SETTINGS_KEYS` (`ADMIN_PASSWORD`, `ADMIN_SESSION_SECRET`, `APP_ENV`, `AUTH_DB_URL`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`, `INTERNAL_SERVICE_SECRET`, `JWT_SECRET`) are strictly blocked from read/write via settings endpoints.
  - Masked sentinels (`********`, `/^[•*]+$/`, `...`) are ignored on save so unchanged secrets are never overwritten; UI `SecretKeyField.tsx` disables the eye reveal toggle and hides copy on masked values.
  - `write_env_safely()` atomically rewrites `.env` via temp file + `os.replace`, preserving comments and key ordering.
- **Append-Only Audit Logs**: Protected at **both** layers—SQLAlchemy `before_update` / `before_delete` event listeners in `app/auth/models.py` AND SQLite triggers `trg_auth_audit_logs_no_update` and `trg_auth_audit_logs_no_delete` raising `ABORT`.
- **Rate Limiting (`app/auth/rate_limit.py`)**: Thread-safe sliding-window in-memory limiters: `login_rate_limiter` (10 req / 60s by IP & IP+email), `invite_status_rate_limiter` (30 req / 60s), `invite_accept_rate_limiter` (10 req / 60s), `invite_create_rate_limiter` (20 req / 60s).
- **CSRF & Origin Enforcement (`app/auth/csrf.py`)**: Cookie-authenticated `POST | PUT | PATCH | DELETE` requests require `Origin` / `Referer` matching `ALLOWED_ORIGINS` plus matching double-submit `voicerag_csrf` cookie & `X-CSRF-Token` header signed with HMAC-SHA256 bound to `session_jti`.
- **Local URL SSRF Guard (`app/services/local_llm_service.py`)**: Restricts local LLM/Ollama endpoints to unencrypted `http://` targeting strictly `{"127.0.0.1", "localhost", "::1", "host.docker.internal"}` without embedded credentials. External provider `base_url` overrides in `discovery.py` validate host allowlists (`api.openai.com`, `openrouter.ai`, `api.openrouter.ai`, `api.cheaperinference.com`, `generativelanguage.googleapis.com`).

### 3.5 Per-User Spend (USD) & Token Quotas (`app/core/quotas.py`)
- **Quota Modes & Window Calculation**:
  - **Recurring UTC Calendar Budgets**: `'daily'` (`YYYY-MM-DD`), `'weekly'` (ISO week `YYYY-Www`), and `'monthly'` (`YYYY-MM`), bounded by UTC calendar starts (`get_period_key_and_bounds()`).
  - **One-Time Credit Balance**: `'lifetime'` (`period_key="lifetime"`), cumulative all-time consumption from account activation (or `period_reset_at`).
  - **Timestamp & Timezone Safety**: `ensure_utc()` and `parse_timestamp_utc()` normalize naive SQLite datetimes and mixed `api_usage_records.timestamp` formats (`'YYYY-MM-DD HH:MM:SS'`, `'...T...Z'`, `'+00:00'`), using a `YYYY-MM-DD` date floor on `idx_api_usage_user_ts` paired with exact Python UTC boundary comparison (`row_ts >= max(calendar_start, period_reset_at)`).
  - **Account & Metric Scope**: Users/admins with no `user_quotas` row evaluate as `'unlimited'` (preventing upgrade lockouts). When assigned, total tokens sum `input_tokens + output_tokens + thinking_tokens + audio_input_tokens + audio_output_tokens`, excluding `'local_free'` telemetry unless `count_local_tokens=True` and always excluding `status='quota_blocked'`.
- **Top-Ups, Mode Changes & Non-Destructive Resets**:
  - **One-Off Top-Ups (`POST /api/admin/users/{user_id}/quota/topup`)**: Adds `bonus_spend_usd` / `bonus_tokens` scoped via `bonus_period_key`. For `'lifetime'` (`bonus_period_key="lifetime"`), credits persist permanently; for recurring modes (`bonus_period_key=current_period_key`), bonuses expire naturally on period rollover.
  - **Mode Transition Hygiene**: Changing `quota_mode` via `PUT /api/admin/users/{user_id}/quota` automatically clears stale `bonus_spend_usd`, `bonus_tokens`, and `bonus_period_key` (returning `bonus_cleared=True` and warning in the Admin UI).
  - **Non-Destructive Reset (`POST /api/admin/users/{user_id}/quota/reset`)**: Advances `period_reset_at = now_utc` (optionally clearing bonuses) without deleting historical `api_usage_records` telemetry rows.
- **3-Checkpoint Enforcement & Safety Guards**:
  1. **Checkpoint 1 — Text & Offline Chat (`app/api/chat.py`, `app/api/offline_rag_routes.py`)**: Enforces `enforce_user_quota(channel="text")` prior to LangGraph / Offline RAG execution (`HTTP 429` on `blocked` or `is_paused=True`), emits SSE `data: {"type": "quota_status", ...}` on `'warning'` / `'exceeded_soft'` and turn completion, and enforces a per-user in-flight concurrency cap (`TEXT_QUOTA_MAX_CONCURRENT_STREAMS=2`) under `hard_block`.
  2. **Checkpoint 2 — Pre-Join Voice Gate (`app/main.py` `/api/token`, `/api/get-join-token`)**: Enforces `enforce_user_quota(..., check_voice_buffer=True)` before minting LiveKit JWTs; blocks with `HTTP 429` (`quota_insufficient_voice_buffer`) if a cloud voice engine is active under `hard_block` and `remaining_spend_usd < VOICE_QUOTA_MIN_BUFFER_USD` (`0.02`).
  3. **Checkpoint 3 — Mid-Call LiveKit Worker Gate (`app/worker/livekit_worker.py`)**: Worker queries FastAPI `POST /api/internal-quota/check` (avoiding cross-process stale cache via `fresh=True` and debouncing `QUOTA_EXCEEDED` audit events every `60s`): post-turn in Live Realtime (`metrics_collected` -> `_enforce_live_quota_post_turn`) and pre-graph per turn in Modular Voice (`handle_user_query`). Broadcasts LiveKit data messages on topics `'lk.quota.warning'` / `'lk.quota.exceeded'`, speaks a closing notice, and cleanly shuts down the room on `'blocked'` / `'paused'`.
- **No-Admin-Self-Lockout Invariant**: Quota gates strictly protect chat and voice execution routes and never block `/api/admin/*`, `/api/auth/*`, or `/api/quota/me`. In-process `2.0s` read caching is invalidated immediately upon `record_api_usage()` and admin quota writes (`invalidate_quota_cache()`).

---

## 4. Databases, Vector Storage & File Persistence

### 4.1 SQLite Databases

The application uses three dedicated WAL-mode SQLite databases: `app.db`, `data/voicerag_auth.db`, and `data/langgraph_checkpoints.db`.

#### Database 1: `app.db` (Default `VOICERAG_APP_DB_PATH=./app.db`)
- **Driver / Mode**: `sqlite3` (sync schema init) + `aiosqlite==0.22.1` per-event-loop persistent connections (`weakref.WeakKeyDictionary` + `asyncio.Lock`).
- **PRAGMAs**: `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=10000`.

| Table / View | Primary Key & Columns | Foreign Keys & Indexes |
| :--- | :--- | :--- |
| **`sessions`** | `session_id` (TEXT PK), `created_at` (TIMESTAMP), `title` (TEXT), `user_id` (TEXT) | Index: `idx_sessions_user_created (user_id, created_at DESC)` |
| **`chat_history`** | `id` (INTEGER PK AUTOINCREMENT), `session_id` (TEXT), `sender` (TEXT), `content` (TEXT), `citations_json` (TEXT), `timestamp` (TIMESTAMP) | FK: `session_id → sessions(session_id) ON DELETE CASCADE`; Index: `idx_chat_history_session_id (session_id, id)` |
| **`uploaded_documents`** | `id` (INTEGER PK AUTOINCREMENT), `doc_family_id` (TEXT), `filename` (TEXT), `display_name` (TEXT), `doc_version` (INTEGER), `version_status` (TEXT: `'staging'\|'active'\|'superseded'\|'failed'\|'needs_ocr'`), `file_sha256` (TEXT), `format_type` (TEXT), `stored_path` (TEXT), `strict_local_only` (INTEGER), `delta_reused_chunks`, `delta_embedded_chunks`, `delta_deleted_chunks`, `chunk_count` (INTEGER), `status` (TEXT), `effective_date` (TEXT), `updated_at` (TEXT), `error_detail` (TEXT), `uploaded_at` (TIMESTAMP), `is_approved` (INTEGER), `visibility` (TEXT), `visibility_sync_status` (TEXT) | Indexes: `uq_uploaded_docs_active_family` (partial unique `WHERE version_status='active'`), `idx_uploaded_docs_family_ver (doc_family_id, doc_version DESC)`, `idx_uploaded_docs_filename_status (filename, version_status)`, `idx_uploaded_docs_vis_app (visibility, is_approved, version_status)` |
| **`api_usage_records`** | `id` (INTEGER PK AUTOINCREMENT), `request_id` (TEXT), `conversation_id` (TEXT), `session_id` (TEXT), `service_type` (TEXT NOT NULL), `channel` (TEXT), `capability` (TEXT), `operation` (TEXT), `provider` (TEXT NOT NULL), `model_id` (TEXT NOT NULL), `timestamp` (TEXT), `input_tokens`, `output_tokens`, `cached_tokens`, `thinking_tokens`, `audio_input_tokens`, `audio_output_tokens` (INTEGER), `audio_duration_seconds` (REAL), `character_count` (INTEGER), `billable_units` (REAL), `unit_type` (TEXT), `cost_usd` (REAL), `pricing_version` (TEXT), `pricing_status` (TEXT), `usage_source` (TEXT), `is_estimated` (INTEGER), `latency_ms` (REAL), `status` (TEXT), `error_message` (TEXT), `metadata_json` (TEXT), `user_id` (TEXT) | Indexes: `idx_api_usage_ts`, `idx_api_usage_cap_ts`, `idx_api_usage_user_ts`, `idx_api_usage_channel_ts`, `idx_api_usage_convo_ts`, `idx_api_usage_provider_service`, `idx_api_usage_request_id` |
| **Views** | `v_session_usage_summary`, `v_provider_breakdown` | Aggregated SQLite views over `api_usage_records` |

#### Database 2: `data/voicerag_auth.db` (`AUTH_DB_URL=sqlite:///./data/voicerag_auth.db`)
- **ORM / Migration Tool**: `SQLAlchemy==2.1.8` + `Alembic==1.20.1` (revisions `19d77e64ca8e_initial_auth_schema.py` → `4b7e2d1a9c03_add_user_quotas.py` → `9c4f8e1a2b07_add_branding_settings.py`).
- **PRAGMAs**: `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=30000` (via SQLAlchemy `connect` hook).

| Table | Primary Key & Columns | Constraints, Foreign Keys & Indexes |
| :--- | :--- | :--- |
| **`users`** | `id` (VARCHAR(36) PK), `email` (VARCHAR(320)), `full_name` (VARCHAR(255)), `password_hash` (VARCHAR(512)), `role` (VARCHAR(16)), `is_active` (BOOLEAN), `token_version` (INTEGER), `created_at` (DATETIME), `last_login_at` (DATETIME) | Check: `role IN ('user', 'admin')`; Unique index: `ix_users_email_nocase (email COLLATE NOCASE)` |
| **`user_invitations`** | `id` (VARCHAR(36) PK), `email` (VARCHAR(320)), `assigned_role` (VARCHAR(16)), `initial_quota_json` (TEXT NULL), `token_hash` (VARCHAR(64)), `invited_by` (VARCHAR(36)), `expires_at`, `used_at`, `revoked_at`, `created_at` (DATETIME) | Check: `assigned_role IN ('user', 'admin')`; FK: `invited_by → users(id) ON DELETE RESTRICT`; Unique index: `ix_user_invitations_token_hash`; Indexes: `ix_user_invitations_invited_by`, `ix_user_invitations_email_nocase` |
| **`user_quotas`** | `user_id` (VARCHAR(36) PK), `quota_mode` (VARCHAR(16)), `max_spend_usd` (FLOAT NULL), `max_tokens` (INTEGER NULL), `bonus_spend_usd` (FLOAT), `bonus_tokens` (INTEGER), `bonus_period_key` (VARCHAR(32) NULL), `enforcement_mode` (VARCHAR(16)), `warning_threshold_pct` (INTEGER), `count_local_tokens` (BOOLEAN), `period_reset_at` (DATETIME NULL), `is_paused` (BOOLEAN), `updated_by_user_id` (VARCHAR(36) NULL), `created_at`, `updated_at` (DATETIME) | Checks: `quota_mode IN ('daily','weekly','monthly','lifetime')`, `enforcement_mode IN ('hard_block','soft_warn')`, `warning_threshold_pct BETWEEN 1 AND 99`; FKs: `user_id → users(id) ON DELETE CASCADE`, `updated_by_user_id → users(id) ON DELETE SET NULL` |
| **`branding_settings`** | `id` (INTEGER PK, `id = 1`), `app_title`, `app_subtitle`, `app_description`, `organization_name`, `admin_portal_title`, `logo_light_file`, `logo_dark_file`, `logo_mark_file`, `favicon_file`, `primary_color`, `accent_color`, `default_theme`, `welcome_headline`, `welcome_subtext`, `starter_prompts_json`, `ai_disclaimer`, `login_notice`, `support_email`, `support_url`, `privacy_url`, `terms_url`, `copyright_text`, `version`, `updated_by_user_id`, `updated_at` | Checks: `id = 1`, `default_theme IN ('system','light','dark')`; FK: `updated_by_user_id → users(id) ON DELETE SET NULL` |
| **`user_sessions`** | `id` (VARCHAR(36) PK), `jti` (VARCHAR(64)), `user_id` (VARCHAR(36)), `created_at`, `expires_at`, `revoked_at`, `last_seen_at` (DATETIME) | FK: `user_id → users(id) ON DELETE CASCADE`; Unique index: `ix_user_sessions_jti`; Index: `ix_user_sessions_user_id` |
| **`auth_audit_logs`** | `id` (VARCHAR(36) PK), `actor_email` (VARCHAR(320)), `action` (VARCHAR(64)), `target` (VARCHAR(320)), `details` (TEXT), `request_id` (VARCHAR(64)), `created_at` (DATETIME) | **Triggers**: `trg_auth_audit_logs_no_update`, `trg_auth_audit_logs_no_delete`; Indexes: `ix_auth_audit_logs_action`, `ix_auth_audit_logs_actor_email`, `ix_auth_audit_logs_created_at`, `ix_auth_audit_logs_request_id` |
| **`auth_acl_state`** | `key` (VARCHAR(64) PK), `version` (INTEGER), `updated_at` (DATETIME) | Stores `kb_acl_version` monotonic cache counter |
| **`alembic_version`** | `version_num` (VARCHAR(32) PK) | Tracks Alembic migration head (`9c4f8e1a2b07`) |

#### Database 3: `data/langgraph_checkpoints.db` (`VOICERAG_CHECKPOINT_DB_PATH=./data/langgraph_checkpoints.db`)
- **Driver / Mode**: `aiosqlite==0.22.1` + `langgraph-checkpoint-sqlite==3.1.3` (`AsyncSqliteSaver`), initialized in FastAPI `lifespan` and closed cleanly on shutdown (`app/graph/workflow.py`).
- **PRAGMAs**: `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=30000`.
- **Tables & Retention**: `checkpoints`, `writes` (managed by `AsyncSqliteSaver.setup()`). Thread checkpoints (`{user_id}::{session_id}` and `{session_id}`) are purged via `delete_graph_checkpoints()` on `DELETE /api/sessions/{session_id}` and `delete_user_conversations()`.

### 4.2 Vector Storage (Qdrant)

1. **Primary Hybrid Store (`app/core/qdrant_client.py`)**:
   - **Mode**: Embedded local disk via `AsyncQdrantClient(path="./qdrant_storage")` by default (single-worker `--workers 1` required due to `portalocker` file locking), or remote Qdrant server via `AsyncQdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)` when `QDRANT_URL` is configured. Exclusively initialized by FastAPI; LiveKit worker (`IS_WORKER=1`) never touches disk directly and proxies via `POST /api/internal-search`.
   - **Collection**: `QDRANT_COLLECTION_NAME` (default `enterprise_kb`; Blue-Green reindexing writes to dimension-versioned physical collections and swaps the `enterprise_kb` Qdrant alias atomically via `CreateAlias`/`DeleteAlias`).
   - **Vector Config**: Named vectors:
     - `"dense"`: `VectorParams(size=384, distance=Distance.COSINE)` with `BAAI/bge-small-en-v1.5` (FastEmbed ONNX). Also supports dynamic reindexing to `768` (`text-embedding-004`), `1536` (`text-embedding-3-small`), or `3072` (`text-embedding-3-large`).
     - `"sparse"`: `SparseVectorParams()` using `Qdrant/bm25`.
   - **Payload Schema & Indexes**: `doc_family_id` (`KEYWORD`), `doc_version` (`INTEGER`), `is_active` (`BOOL`), `strict_local_only` (`BOOL`), `source_file` (`KEYWORD`), `source` (`KEYWORD`), `display_name`, `source_locator`, `section_path`, `chunk_hash`, `effective_date`, `visibility` (`KEYWORD`: `'public' | 'admin_only' | 'quarantined'`), `is_approved` (`BOOL`), `chunk_index` (`int`), `text`, `page_content`.
2. **Offline RAG Store (`app/services/offline_rag_pipeline.py`)**:
   - **Mode**: Dedicated local Qdrant store (`./qdrant_local_db`) using dynamic collections `kb_offline_{slug}_{dim}d` with dense Ollama embeddings (e.g., `qwen3-embedding:0.6b` 1024d or `bge-m3` 1024d) + `Qdrant/bm25` sparse with `Modifier.IDF` + optional FastEmbed ONNX `TextCrossEncoder` reranker (`BAAI/bge-reranker-v2-m3`, falling back gracefully to `BAAI/bge-reranker-base` if unsupported), kept synchronized via `sync_chunks_delta` (`doc_family_id`, `is_active`, `strict_local_only`, `chunk_hash`).

### 4.3 Document Storage, Multi-Format Parsing & Delta Sync Lifecycle
- **Upload & Archive Directory**: `VOICERAG_UPLOAD_DIR` (default `./data/knowledge_base`, resolved inside `VOICERAG_DATA_DIR` in portable mode, max file size `50 MB`). Supported formats: `.pdf`, `.docx`, `.xlsx`, `.csv`, `.pptx`, `.md`, `.txt`, `.json`, `.yaml`, `.yml`, `.png`, `.jpg`, `.jpeg`, `.webp`. Legacy binary `.doc`/`.xls`/`.ppt`, spoofed magic bytes, XML entity-expansion/XXE payloads (`defusedxml`), and OOXML ZIP bombs (>200 MB uncompressed) are rejected with HTTP `400`.
- **Version Archives**: Immutable source snapshots are archived under `.versions/<doc_family_id>/v<N>_<short_safe_name>` (truncated for Windows `MAX_PATH` safety), enabling 1-click rollback (`POST /api/admin/documents/{doc_family_id}/versions/{target_version}/rollback`).
- **Zero-Downtime Delta Sync (`app/core/delta_sync.py`)**:
  1. Per-family `asyncio.Lock` serializes concurrent updates. Identical `file_sha256` re-uploads short-circuit with `status="unchanged"` (`0` embeddings).
  2. Multi-format router (`app/core/document_parser.py`) emits structured `ParsedSegment` items; PDFs stream in 25-page batches with `flush_cache()`, Excel files stream via `openpyxl(read_only=True, data_only=True)` repeating Sheet + Column Headers on every row chunk, and scanned pages/images run Vision/local OCR (`operation="kb_ocr"`) respecting `strict_local_only` or return `version_status="needs_ocr"` when OCR yields 0 chunks.
  3. Unchanged chunks (`sha256(normalized_section_sans_page|normalized_text#occ)`) keep existing Qdrant vectors while syncing metadata (`source_file`, `display_name`, `doc_version`, `effective_date`, `visibility`, `is_approved`, `strict_local_only`); only new/modified chunks are batch-embedded (`CHUNK_EMBED_BATCH_SIZE=48`), upserted with `is_active=False`, atomically cut over (`batch_update_points` + `BEGIN IMMEDIATE` SQLite `superseded` → `active` + `bump_kb_acl_version()`), and obsolete vectors purged.
  4. Deletion (`DELETE /api/documents/{id_or_family}` or `DELETE /api/admin/documents/{id_or_family}`) removes `.versions/<doc_family_id>/` archives, all SQLite family rows, Qdrant/offline vectors, and bumps `kb_acl_version`.
- **Model Cache**: `FASTEMBED_CACHE_DIR` (`./.models_cache/fastembed` default) and `./.fastembed_cache` for offline pipeline.

---

## 5. AI Models, Providers, Voice Engines & RAG Pipeline

### 5.1 LLM Providers & Isolation (`app/config.py`, `app/core/registry.py`)

| Provider ID | Default Base URL | Default Chat / Fast Models | Notes & Isolation |
| :--- | :--- | :--- | :--- |
| **`gemini`** | `https://generativelanguage.googleapis.com` | `gemini-3.1-flash-lite` (supports `gemini-3.8-flash`, `gemini-2.5-flash`, `gemini-2.5-pro`, `gemma-4-26b-a4b-it`, etc.) | Primary cloud LLM; key fallback cascade (`gemini → openai → openrouter → cheaperinference`). |
| **`openai`** | `https://api.openai.com/v1` | `gpt-4o-mini` | `effective_chat_model` strictly prevents cross-provider model leakage (never injects Gemini/OpenRouter IDs into OpenAI, nor Live voice models into text chat). |
| **`openrouter`** | `https://openrouter.ai/api/v1` | `meta-llama/llama-3.1-8b-instruct` (or configured `OPENROUTER_CHAT_MODEL`) | Attaches `HTTP-Referer: https://voicerag.local`; preserves `provider/model` slugs & exact OpenRouter `usage.cost` extraction. |
| **`cheaperinference`** | `https://api.cheaperinference.com/v1` | `deepseek-v4-flash-0731` | Normalized from `cheaper_inference` / `cheaperinference`; streams via OpenAI-compatible client. |
| **`local`** | `http://127.0.0.1:11434` (`LOCAL_LLM_URL`) | Catalog presets: `gemma3:1b`, `qwen3.5:4b`, `qwen3:8b` (`app/config/local_model_catalog.json`) | Supports `ollama`, `lmstudio`, `llamacpp`, `vllm`; suppresses cloud fallback when `VOICE_PROVIDER=disabled` or `OFFLINE_ONLY=True`. |

### 5.2 Provider-Independent Voice Engines (`app/voice/`)
Text/RAG `LLM_PROVIDER` is decoupled from `VOICE_ENGINE_MODE` (`"modular_tts" | "gemini_live" | "openai_realtime"`). Legacy `VOICE_MODE` and `GEMINI_LIVE_ENABLED` map automatically to `effective_voice_engine_mode`.

| Engine Mode | Adapter / Transport | Models & Voices | Turn Detection, Session Limits & Vault Key |
| :--- | :--- | :--- | :--- |
| **`modular_tts`** *(Standard)* | LiveKit `AgentSession` Branch B: `Silero VAD` → `create_stt_adapter()` → LangGraph RAG → `create_tts_adapter()` | **STT**: Gemini (`gemini-3.5-transcribe-live`), OpenAI (`whisper-1`), OpenRouter (`openai/gpt-4o-mini-transcribe`), CheaperInference (`whisper-1`). **TTS**: Gemini (`gemini-3.8-flash-lite-tts` + `Kore`/`Puck`/`Leda`), OpenAI (`tts-1`/`tts-1-hd`/`gpt-4o-mini-tts` + 9 voices), OpenRouter (~42 speech/ElevenLabs models via `/audio/speech`), CheaperInference (`tts-1` non-streaming fallback patch). | `Silero VAD` (`min_speech_duration=0.12`, `activation=0.60`, `deactivation=0.45`). Supports per-language TTS voice resolution (`EN`, `HI`, `AR`) without session restarts for hot-reloadable TTS voices. *(Deepgram, Cartesia, and Edge TTS are **Not implemented / None detected**).* |
| **`gemini_live`** | `GeminiLiveAdapter` (`livekit.plugins.google.realtime.RealtimeModel`, `api_version="v1alpha"`, `modalities=[AUDIO]`, `tool_behavior=NON_BLOCKING`) | Models: `gemini-3.8-live`, `gemini-3.8-live-extended-thinking` (`ThinkingConfig` `LOW`/`MEDIUM`/`HIGH`). Voices: `Charon`, `Puck`, `Kore`, `Fenrir`, `Aoede`, `Leda`. | Server automatic activity detection (`silence_duration_ms=700`, `prefix_padding_ms=300`, `LOW` sensitivities). Supports mid-session voice updates (`supports_mid_session_voice_update=True`). Requires `GEMINI_API_KEY` in Vault regardless of `LLM_PROVIDER`. |
| **`openai_realtime`** | `OpenAIRealtimeAdapter` (`livekit.plugins.openai.realtime.RealtimeModel`, GA v1 `/realtime`, `modalities=["audio"]`) | Models: `gpt-realtime-2.1-mini` *(default)*, `gpt-realtime-2.1`. Voices (10): `alloy`, `ash`, `ballad`, `coral`, `echo`, `sage`, `shimmer`, `verse`, `marin`, `cedar`. | VAD: `semantic_vad` *(default, eagerness `auto | low | medium | high`)* or `server_vad` (`threshold=0.5`, `silence_duration_ms=500`). `input_audio_transcription="gpt-4o-mini-transcribe"`, `input_audio_noise_reduction="near_field"`. **Mid-session voice lock**: forbids voice changes after first audio output (`has_emitted_audio=True`). Session cap: proactive 55-minute reconnect warning (`3300s` before 60-minute limit). Requires `OPENAI_API_KEY` in Vault regardless of `LLM_PROVIDER`. |

### 5.3 RAG, Routing & Persona Compilation Pipeline
1. **Document Parsing & Chunking**:
   - `app/core/document_parser.py`: Multi-format router emitting `ParsedSegment` (`text`, `source_locator`, `section_path`, `page_number`, `content_type`), converted into retrieval-ready chunks by `chunk_parsed_segments()` (repeating Excel/CSV sheet & headers, preserving fenced code blocks, tagging parent sections).
   - `app/services/offline_rag_pipeline.py`: `sync_chunks_delta` & `chunk_with_parent_titles()` synchronize versioned chunks into `kb_offline_*` with `doc_family_id`, `is_active`, `strict_local_only`, and freshness stamping (`[Source: <display_name> | v<ver> | <locator> | Updated: <YYYY-MM-DD>]`).
2. **Hybrid Search, Reranking & Fail-Closed Gates (`app/core/qdrant_client.py`)**:
   - **Query Expansion**: Expands domain acronyms (`emergency` → `URGENT`, `turnaround` → `SLA`, `escalate` → `escalation`, etc.).
   - **RRF Fusion**: Prefetches top-40 dense cosine candidates + top-40 sparse BM25 candidates combined with Qdrant `Fusion.RRF`.
   - **Calibrated Scoring & Fast-Path**: Calibrates raw cosine similarity `(raw_cos - 0.585) / 0.35`; if `top_candidate_score >= 0.90`, skips cross-encoder reranking for low latency. Otherwise applies `TextCrossEncoder("BAAI/bge-reranker-base")` (`ENABLE_RERANKER` / `get_reranker()`) and lexical anchor boosting.
   - **Fail-Closed Thresholds**: `FALLBACK_SCORE_THRESHOLD=0.30`, `RERANKER_GATE_THRESHOLD=0.28`, `RERANKER_CHUNK_FLOOR=0.15`. If zero chunks clear the gate, `is_context_relevant=False` routes directly to zero-LLM deterministic abstention (`abstain_node`).
3. **3-Layer Turn Gating & LangGraph Orchestration (`app/graph/workflow.py`, `app/core/intents.py`, `app/core/semantic_router.py`)**:
   - **Gate 1 (`is_noise_or_phantom`)**: Drops Whisper phantom phrases, filler vocables, punctuation, and noise loops cleanly.
   - **Gate 2 (`classify_social_intent`)** & **Layer A (`SemanticRouter`)**: Fast-paths pure social greetings, gratitude, closing acks (unless assistant previously asked a confirmation question), and meta-control requests (`ENABLE_SEMANTIC_SOCIAL_ROUTER=True`, `SEMANTIC_ROUTER_THRESHOLD=0.78`, rejected immediately on domain terms or factual interrogatives).
   - **LangGraph Nodes**: `START → translate_query (translation + fast intent/query rewrite)` → conditional `route_after_query_analysis`: (`retrieve` | `generate_answer`) → conditional `route_after_retrieval`: (`generate_answer` | `abstain`) → `END`. Bound to WAL-mode `AsyncSqliteSaver` (`data/langgraph_checkpoints.db`) during FastAPI `lifespan`, with `MemorySaver` fallback for isolated unit tests and the LiveKit worker process.
4. **Single Source of Truth Persona Compiler (`app/core/persona_compiler.py`)**:
   - Compiles one `AgentPersona` (`name`, `role`, `speaking_style`, `custom_style_desc`, `greeting`, `behavior_instructions`, `custom_system_prompt`, `voice_delivery_notes`) across `"text"`, `"voice"`, `"gemini_live"`, `"openai_realtime"`, plus a `compact=True` mode for local LLM inference:
     - **Layer 1**: Agent Identity, Role, Speaking Style, Behavior & Custom Instructions.
     - **Layer 2**: Channel Rules (Text: ~800-char concise + `[1]` citations or detailed breakdown; Voice/Live: spoken prose only, no Markdown/citation brackets, `voice_delivery_notes`, plus OpenAI Realtime tool-call preamble & unclear-audio rules).
     - **Layer 3 (Highest Priority)**: Strict RAG Grounding & Safety rules overriding persona on conflict.

---

## 6. Complete API & External Integration Inventory

### 6.1 Internal Backend FastAPI Routes

| Method | Path | Auth / Dependency | Protocol | Description |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public (`[]`) | REST | Live health, Qdrant readiness, and indexed chunk count |
| `POST` | `/api/internal-search` | `require_internal_service` | REST | HMAC-authenticated hybrid vector search proxy preserving `user_id`/`session_id`/`channel` telemetry |
| `POST` | `/api/internal-route` | `require_internal_service` | REST | HMAC-authenticated semantic router proxy for LiveKit worker |
| `POST` | `/api/internal-quota/check` | `require_internal_service` | REST | Authoritative LiveKit worker mid-call quota check & debounced `QUOTA_EXCEEDED` audit |
| `GET` | `/api/token` | `get_current_user` | REST | Pre-join quota & voice buffer check (`429`), then issues LiveKit room JWT + attaches `quota` |
| `GET` | `/api/get-join-token` | `get_current_user` | REST | Alias issuing authenticated LiveKit room JWT with pre-join quota gate |
| `GET` | `/api/quota/me` | `get_current_user` | REST | Returns signed-in user's own live Spend & Token quota status (never quota-blocked) |
| `POST` | `/api/auth/login` | Public + Origin/RateLimit | REST | Argon2id login; sets HttpOnly `voicerag_session` + `voicerag_csrf` cookies |
| `POST` | `/api/auth/logout` | `get_current_user` + CSRF | REST | Revokes `jti`, clears auth cookies, writes `LOGOUT` audit log |
| `GET` | `/api/auth/me` | `get_current_user` | REST | Returns authenticated user profile & role capabilities |
| `GET` | `/api/auth/invite-status` | Public + RateLimit | REST | Validates SHA-256 invite token status without leaking PII |
| `POST` | `/api/auth/accept-invite` | Public + Origin/RateLimit | REST | Atomically redeems single-use invite, creates account & session |
| `GET` | `/api/admin/users` | `require_admin` | REST | Lists accounts with live per-user quota evaluations (no password hashes/secrets) |
| `GET` / `PUT` | `/api/admin/users/{user_id}/quota` | `require_admin` (+ CSRF on PUT) | REST | Read or upsert per-user quota policy (clears stale bonus when `quota_mode` changes) |
| `POST` | `/api/admin/users/{user_id}/quota/topup` | `require_admin` + CSRF | REST | Grants one-off Spend USD / Token credits scoped to current period or lifetime |
| `POST` | `/api/admin/users/{user_id}/quota/reset` | `require_admin` + CSRF | REST | Non-destructive window reset (`period_reset_at = now_utc`) preserving `api_usage_records` |
| `PATCH` | `/api/admin/users/{user_id}` | `require_admin` + CSRF | REST | Updates role/status & increments `token_version` / revokes sessions |
| `DELETE` | `/api/admin/users/{user_id}` | `require_admin` + CSRF | REST | Deletes deactivated non-admin user, sessions, conversations & evicts rooms |
| `POST` | `/api/admin/invitations` | `require_admin` + CSRF + RateLimit | REST | Creates single-use invitation (elevated confirmation for `admin` invites) |
| `GET` | `/api/admin/invitations` | `require_admin` | REST | Lists invitations with computed status (`pending`/`redeemed`/`expired`/`revoked`) |
| `DELETE` | `/api/admin/invitations/cleanup` | `require_admin` + CSRF | REST | Purges non-pending expired/revoked/redeemed invitations |
| `DELETE` | `/api/admin/invitations/{invitation_id}` | `require_admin` + CSRF | REST | Revokes pending or deletes non-pending invitation |
| `GET` | `/api/admin/audit-logs` | `require_admin` | REST | Paginated, filterable query over append-only `auth_audit_logs` |
| `GET` | `/api/admin/settings` | `require_admin` | REST | Returns masked settings vault & effective runtime state |
| `POST` / `PUT` | `/api/admin/settings` | `require_admin` + CSRF | REST | Validates & atomically updates `.env` Vault settings |
| `GET` | `/api/admin/documents` | `require_admin` | REST | Lists uploaded KB documents & approval/visibility status |
| `POST` | `/api/admin/documents/upload` | `require_admin` + CSRF | REST | Multipart upload with visibility (`public` | `admin_only`) |
| `DELETE` | `/api/admin/documents/{filename}` | `require_admin` + CSRF | REST | Deletes file, SQLite row, and Qdrant vectors |
| `PATCH` | `/api/admin/documents/{doc_id}/approval` | `require_admin` + CSRF | REST | Updates `is_approved` in SQLite & Qdrant + bumps ACL version |
| `PATCH` | `/api/admin/kb/{doc_id}/visibility` | `require_admin` + CSRF | REST | Transitions visibility (`public` ↔ `admin_only`) with Qdrant sync |
| `GET` | `/api/admin/kb/migration-report` | `require_admin` | REST | Reports quarantined or unsynchronized KB documents |
| `POST` | `/api/admin/kb/reconcile` | `require_admin` + CSRF | REST | Reconciles Qdrant visibility payloads for `reconcile_needed` docs |
| `GET` | `/api/admin/analytics` | `require_admin` | REST | Admin overview KPIs, trends, sessions, provider cost breakdown, & per-user quota status (`user_quotas`) |
| `GET` | `/api/admin/analytics/events` | `require_admin` | REST | Paginated granular `api_usage_records` event ledger |
| `GET` | `/api/admin/analytics/export` | `require_admin` | REST | Formula-sanitized CSV telemetry export |
| `GET` | `/api/admin/analytics/conversations/{session_id}` | `require_admin` | REST | Request-level telemetry trace for a conversation |
| `GET` | `/api/admin/diagnostics` | `require_admin` | REST | Heartbeat across FastAPI, Qdrant, Reranker, SemanticRouter, & LiveKit |
| `POST` | `/api/admin/rag/reindex` | `require_admin` + CSRF | REST | Queues full KB document reindexing preserving visibility |
| `POST` | `/api/admin/voice/test-live` | `require_admin` + CSRF | REST | Independent Vault key check + Live WebSocket handshake & WAV preview |
| `POST` | `/api/admin/voice/test-openai-realtime` | `require_admin` + CSRF | REST | Dedicated alias for testing OpenAI Realtime handshake & audio synthesis |
| `GET` | `/api/admin/persona/preview` | `require_admin` | REST | Read-only compiled prompt bundle (`text`, `voice`, `gemini_live`, `openai_realtime`) |
| `POST` | `/api/chat` | `get_current_user` + CSRF | REST | Synchronous RAG chat turn |
| `POST` | `/api/chat/stream` | `get_current_user` + CSRF | **SSE** | Streams tokens, citations, route metadata, & RAG status events |
| `GET` | `/api/chat/history/{session_id}` | `get_current_user` | REST | Returns history for caller-owned conversation |
| `GET` | `/api/sessions` | `get_current_user` | REST | Lists caller-owned chat/voice sessions |
| `PATCH` | `/api/sessions/{session_id}` | `get_current_user` + CSRF | REST | Renames caller-owned session |
| `DELETE` | `/api/sessions/{session_id}` | `get_current_user` + CSRF | REST | Deletes caller-owned session & history |
| `GET` | `/api/sources` | `get_current_user` | REST | Lists approved documents filtered by caller's role (`public` vs `public + admin_only`) |
| `GET` | `/api/analytics/overview` | `require_admin` | REST | Aggregated KPI cost/token summary |
| `GET` | `/api/analytics/conversations` | `require_admin` | REST | Session-level cost analytics |
| `GET` | `/api/analytics/conversations/{session_id}` | `require_admin` | REST | Session telemetry records |
| `GET` | `/api/analytics/breakdown` | `require_admin` | REST | Provider/capability/model breakdown |
| `GET` | `/api/providers` | `require_admin` | REST | Lists providers & Vault key configuration status |
| `GET` | `/api/providers/{provider}/models` | `require_admin` | REST | Fetches curated/live models for `llm`, `stt`, `tts`, `embedding`, `live` |
| `GET` | `/api/providers/{provider}/voices` | `require_admin` | REST | Returns supported voice personas per provider/model |
| `POST` | `/api/providers/test` | `require_admin` + CSRF | REST | Non-mutating health check + audio preview for LLM/STT/TTS/Embedding/Live |
| `GET` / `POST` | `/api/settings` | `require_admin` (+ CSRF on POST) | REST | Read masked 15-category settings (`providers`..`offline_rag`, `quotas`) or update `.env` safely |
| `POST` | `/api/settings/test` | `require_admin` + CSRF | REST | Compatibility proxy to `/api/providers/test` |
| `GET` / `POST` | `/api/settings/agent` | `require_admin` (+ CSRF on POST) | REST | Read/update agent persona, style, greeting, and `voice_delivery_notes` |
| `POST` | `/api/settings/agent/reset` | `require_admin` + CSRF | REST | Resets agent persona fields to defaults |
| `POST` | `/api/settings/reset-prompt` | `require_admin` + CSRF | REST | Clears custom system prompt & behavior instructions |
| `GET` | `/api/settings/diagnostic` | `require_admin` | REST | Legacy diagnostic check for LiveKit & Qdrant |
| `POST` | `/api/rag/reindex` | `require_admin` + CSRF | REST | Zero-downtime Blue-Green Qdrant collection migration |
| `GET` | `/api/rag/reindex/status` | `require_admin` | REST | Live Blue-Green reindex progress |
| `POST` / `GET` / `DELETE` | `/api/upload`, `/api/documents`, `/api/documents/{filename}` | `require_admin` (+ CSRF on mutating) | REST | KB upload, document listing, and deletion |
| `GET` | `/api/local-llm/catalog` & `/status` | `require_admin` | REST | Local model presets & local server health |
| `POST` | `/api/local-llm/detect` & `/test` | `require_admin` + CSRF | REST | Loopback local runtime discovery & tok/s benchmark probe |
| `POST` | `/api/local-llm/pull` | `require_admin` + CSRF | **SSE** | Streams Ollama `/api/pull` download progress |
| `POST` | `/api/offline-rag/ingest` | `require_admin` + CSRF | REST | Ingests text into `./qdrant_local_db` offline pipeline |
| `POST` | `/api/offline-rag/chat` | `get_current_user` + CSRF | **SSE** | Streams offline RAG answer using Ollama/local runtime |
| `GET` | `/api/offline-rag/status` | `require_admin` | REST | Reports offline RAG singleton & reranker cache status |

### 6.2 External APIs & Cloud Connections

| Service / Provider | Outbound Endpoint(s) | Transport Protocol | Authentication Method |
| :--- | :--- | :--- | :--- |
| **Google Gemini (REST)** | `https://generativelanguage.googleapis.com/v1beta/models` (via `google-genai`) | HTTPS / REST | `x-goog-api-key` / SDK `api_key` (`GEMINI_API_KEY`) |
| **Google Gemini Live** | `BidiGenerateContent` (`v1alpha`, via `livekit-plugins-google`) | WSS (WebSocket) | `GEMINI_API_KEY` |
| **OpenAI (REST)** | `https://api.openai.com/v1/{models,chat/completions,embeddings,audio/transcriptions,audio/speech}` | HTTPS / REST + SSE | `Authorization: Bearer <OPENAI_API_KEY>` |
| **OpenAI Realtime Live** | `wss://api.openai.com/v1/realtime` (`process_base_url` over `OPENAI_REALTIME_BASE_URL` / `OPENAI_BASE_URL`) | WSS (WebSocket, GA v1) | `Authorization: Bearer <OPENAI_API_KEY>` |
| **OpenRouter** | `https://openrouter.ai/api/v1/{models,chat/completions,audio/speech,audio/transcriptions,audio/speech/models}` | HTTPS / REST + SSE | `Authorization: Bearer <OPENROUTER_API_KEY>` + `HTTP-Referer: https://voicerag.local` |
| **CheaperInference** | `https://api.cheaperinference.com/v1/{models,chat/completions,audio/speech,audio/transcriptions}` | HTTPS / REST + SSE | `Authorization: Bearer <CHEAPER_INFERENCE_API_KEY>` |
| **LiveKit Server** | `LIVEKIT_URL` (`ws://127.0.0.1:7880` default or `wss://` Cloud) | WebSocket (Signaling) + WebRTC (SRTP Media) | `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` HMAC JWT grants |
| **Local LLM Runtime** | `http://127.0.0.1:11434` (Ollama/LM Studio/vLLM/llama.cpp; strictly loopback HTTP via SSRF guard) | HTTP / REST + NDJSON/SSE | Optional `Bearer <LOCAL_LLM_API_KEY>` |

---

## 7. Tools, Function Calling, MCP Servers & Integrations

### 7.1 Runtime Agent Tools
During active Live Voice calls (`gemini_live` and `openai_realtime` in `app/worker/livekit_worker.py`), the `Agent` exposes one LiveKit function tool:
- **`search_knowledge_base(query: str) -> str`** (`@llm.function_tool` with `8.0s` `asyncio.wait_for` timeout):
  - **Auth / RBAC Context**: Uses the session's database-verified `bound_user_role` (`"user" | "admin"`) captured during room join, passing `user_role=bound_user_role` into `retrieve_kb_tool_payload()` → `search_qdrant()` → FastAPI `/api/internal-search`. Non-admin sessions cannot retrieve `admin_only` chunks even via voice tool invocation.
  - **Execution**: Runs hybrid Qdrant retrieval (`top_k=6`), sets `tool_used_in_turn[0] = True`, stores formatted citations in `pending_citations_ref`, updates LiveKit participant attributes (`lk.agent.searching_kb`, `lk.agent.citations`), and returns up to 6 full normalized `[Source X: filename]` text blocks verbatim or `"NO_RELEVANT_DOCUMENTS_FOUND: ..."`.
- Note: Text Chat (`app/graph/nodes.py`) and Modular Voice Branch B execute RAG deterministically through the LangGraph state graph rather than LLM-initiated tool calls.

### 7.2 MCP (Model Context Protocol) Servers & Clients
- **Runtime Application (`app/`, `frontend/src/`)**: **None detected / Not implemented.** Neither FastAPI nor Next.js hosts an MCP server (`FastMCP`) or runs an MCP client during production execution.
- **Dev / IDE Workspace Configuration (Non-Runtime)**:
  - `.agents/mcp_config.json`: Configures local `graphify` MCP server (`graphify-mcp` reading `graphify-out/graph.json`) for codebase architecture exploration.
  - Root `package.json`: Declares `"@m4ykeldev/notebooklm-mcp": "^0.5.1"` as a standalone workspace dev dependency.
  - Runtime test suite `tests/test_rbac_e2e_playwright.py` and `.venv` include `playwright==1.65.3` for E2E verification.

### 7.3 Background Workers, Schedulers & Hot-Reload Watchers
- **`ConfigSyncManager` (`app/worker/livekit_worker.py`)**: Per-session configuration synchronization monitor that diffs `.env` changes (`load_dotenv(override=True)`) on room turns and idle intervals, applying hot updates (TTS voice, persona/agent instructions, LiveKit metadata attributes, VAD `turn_detection` on OpenAI Realtime) while enforcing mid-session voice lock once `has_emitted_audio=True` and emitting a proactive 55-minute reconnect notice (`OPENAI_REALTIME_MAX_SESSION_SECONDS = 3300`).
- **Async Background Telemetry & Persistence Queues**:
  - `persist_queue` (`asyncio.Queue`) in `livekit_worker.py` asynchronously saves user/agent transcripts to `app.db` (`save_chat_message`) without blocking audio frames.
  - `record_usage_background()` spawns tracked tasks (`_BACKGROUND_TELEMETRY_TASKS`) to flush cost records non-blockingly.
- **Background Ingestion & Reindex Tasks**: FastAPI `BackgroundTasks` drives document indexing (`process_document_background`), Blue-Green reindexing (`execute_blue_green_reindex`), and bulk reindexing (`/api/admin/rag/reindex`).

---

## 8. Telemetry, Cost Analytics & Diagnostics

### 8.1 Modality-Aware Pricing & Ledger (`app/core/pricing.py`, `app/core/database.py`)
- **Pricing Catalog**: `PRICING_CATALOG["2026-04-v2"]` using exact-match then longest-substring matching across `llm`, `live_model`, `stt`, `tts`, `embedding`, and `rerank`:
  - **OpenAI Realtime (`live_model`)**:
    - `gpt-realtime-2.1`: `$4.00` text in / `$24.00` text out / `$0.40` cached text in; `$32.00` audio in / `$64.00` audio out / `$3.20` cached audio in per 1M tokens.
    - `gpt-realtime-2.1-mini`: `$0.60` text in / `$2.40` text out / `$0.06` cached text in; `$10.00` audio in / `$20.00` audio out / `$1.00` cached audio in per 1M tokens.
  - **Gemini Live (`live_model`)**: `gemini-3.8-live` & `gemini-3.8-live-extended-thinking` (`$0.35` text in, `$1.50` text out, `$0.0875` cached text, `$1.50` thinking, `$2.10` audio in, `$8.50` audio out per 1M tokens). Side-channel hook `install_realtime_thinking_hook` captures Gemini `thoughts_token_count`.
  - Also catalogs Gemini 2.x/3.x/Gemma 4 models, estimated preview entries for `gemini-4-{argon,carbon,hydrogen,neon}` and `gemini-omni-{1.2-flash,flash-preview}` (`pricing_status="estimated"`), OpenAI (`gpt-4o`, `gpt-4o-mini`, `whisper-1`, `tts-1`, `tts-1-hd`, `gpt-4o-mini-tts`, `text-embedding-3-*`), OpenRouter/ElevenLabs speech & LLM models, CheaperInference DeepSeek models, and marks local models (`provider="local"`, `qwen3*`, `bge-*`, `silero`) as `pricing_status="local_free"` (`$0.00`).
- **End-to-End `user_id` Attribution**: Every authenticated Text Chat turn (`nodes.py`, including OpenRouter rewrite fallback & `romanize_script`), Offline RAG turn (`offline_rag_routes.py`, `offline_rag_pipeline.py` recording `stream_local_chat` `usage_out`), worker Qdrant retrieval proxy (`/api/internal-search`), Modular Voice turn (STT, `GeminiTTSAdapter`/`GeminiLiveTTSAdapter` + fallback, `romanize_script`, `handle_user_query`), and Live Realtime turn (`gemini_live` & `openai_realtime`) carries `user_id` into `api_usage_records` and invalidates that user's quota cache on commit.
- **Cached Audio vs. Cached Text Accounting**: `calculate_cost_detailed()` subtracts `cached_text_tokens` from total `input_tokens` and `cached_audio_tokens` from total `audio_input_tokens` separately before applying respective cached rates (never double-counting cached tokens).
- **Billable Unit Types & Pricing Statuses**:
  - `unit_type`: `'tokens' | 'audio_seconds' | 'characters' | 'requests'`
  - `pricing_status`: `'exact' | 'estimated' | 'local_free' | 'unpriced'`
  - `usage_source`: `'provider_exact' | 'estimated' | 'estimated_chars'`
- **Analytics Endpoints**:
  - `/api/admin/analytics`, `/api/admin/analytics/events`, `/api/admin/analytics/export` (CSV output escapes formula prefixes `=`, `+`, `-`, `@` with leading `'`), `/api/admin/analytics/conversations/{session_id}`, plus `/api/analytics/*`.

### 8.2 Diagnostics, Health & Logging
- **Public Health (`GET /health`)**: Returns Qdrant readiness (`qdrant_ready`), active collection name, and indexed chunk count (`indexed_chunks`).
- **Admin Diagnostics (`GET /api/admin/diagnostics`)**: Reports component latencies & health for `fastapi`, `qdrant` (collection, `points_count`, `dense_dimension`, `storage_path`), `reranker` (`BAAI/bge-reranker-base`, thresholds), `semantic_router`, and `livekit`.
- **Logging**: Standard Python `logging` (`uvicorn`, `livekit_worker` UTF-8 stdout handler at `INFO`, noisy `aiosqlite`/`livekit.agents.transcription` clamped to `WARNING`/`ERROR`, `[PERF]` timing tags for retrieval, TTFT, and TTS latency).

---

## 9. Frontend Architecture & Route Map

### 9.1 Next.js App Router Pages (`frontend/src/app/`)

| Route | Workspace | Purpose |
| :--- | :--- | :--- |
| `/` | Client | Primary conversational RAG Workspace (Text Chat + Voice Stage & Orb + Citations/Sources Drawer + Transcript Rail) |
| `/login` | Auth | Standard client sign-in (`POST /api/auth/login`) with `returnUrl` sanitization |
| `/accept-invite` | Auth | Single-use invitation validation (`GET /api/auth/invite-status`) & password setup (`POST /api/auth/accept-invite`) |
| `/analytics` | Client/Admin | User-accessible analytics view page |
| `/settings` | Client/Admin | Client-side settings entry view (`settings/page.tsx`) |
| `/admin` | Admin | Admin Control Plane landing / dashboard overview |
| `/admin/login` | Auth | Dedicated administrator login portal |
| `/admin/models` | Admin | Unified AI Provider, Secrets Vault & Voice Engine Control Center (`UnifiedProviderSettings.tsx`) |
| `/admin/voices` | Admin | Dedicated voice persona route |
| `/admin/documents` | Admin | Multi-format upload, version history & rollback, delta stats, `Strict Local-Only` privacy lock, visibility governance & reconciliation |
| `/admin/retrieval` | Admin | Blue-Green Qdrant reindexing & retrieval tuning |
| `/admin/analytics` | Admin | Usage & cost analytics dashboard (`Live Voice Cost`), per-user quota usage/status table, granular request ledger & CSV export |
| `/admin/users` | Admin | RBAC user management, per-user Spend/Token Quota edit/top-up/reset modals, invite initial quotas & Global Invite Defaults |
| `/admin/branding` | Admin | White-label studio: live Light/Dark preview, identity copy, PNG/WEBP/JPEG/ICO logo & favicon uploads, WCAG color validation, onboarding prompts & legal links |
| `/admin/audit-logs` | Admin | Filterable, paginated viewer over append-only `auth_audit_logs` (`QUOTA_*` and `BRANDING_*` events) |
| `/admin/diagnostics` | Admin | System diagnostics & latency heartbeat console |

### 9.2 Frontend BFF API Routes (`frontend/src/app/api/`)
30 route handlers proxy same-origin browser calls to FastAPI via `proxyToBackend()` / `proxyJsonToBackend()` (`frontend/src/lib/bffProxy.ts`), preserving `Set-Cookie`, `X-CSRF-Token`, HTTP `429` JSON bodies, and unbuffered SSE streams (`streamSse: true`):
- Auth: `/api/auth/{login,logout,me,invite-status,accept-invite}`
- Public Branding (Cache/Binary Safe): `/api/branding` (forwards `If-None-Match` & `304`), `/api/branding/assets/[filename]` (binary `arrayBuffer()` proxy with `X-Content-Type-Options: nosniff`)
- Core Workspace: `/api/chat`, `/api/token`, `/api/quota/me`, `/api/upload`, `/api/sources`, `/api/sessions/[id]`, `/api/health`, `/api/offline-rag/[[...path]]`
- Admin Catch-All & Settings/Discovery/RAG: `/api/admin/[...path]` (including `PUT /api/admin/branding`, multipart `POST /api/admin/branding/assets/{slot}`, `DELETE /api/admin/branding/assets/{slot}`, `POST /api/admin/branding/reset`), `/api/analytics/{overview,conversations,breakdown}`, `/api/providers`, `/api/providers/[provider]/{models,voices}`, `/api/providers/test`, `/api/rag/reindex{/status}`, `/api/settings{,/agent,/agent/reset,/reset-prompt}`, `/api/local-llm/[[...path]]`

### 9.3 Key Frontend Subsystems
- **Enterprise Branding Provider (`frontend/src/context/BrandingContext.tsx`, `frontend/src/components/ui/BrandLogo.tsx`)**: Fetches public `GET /api/branding`, computes `--brand-primary`, `--brand-accent`, WCAG-contrast `--brand-primary-foreground`, and `--accent` / `--accent-hover` / `--accent-subtle` hex CSS variables on `document.documentElement.style`, updates `document.title` and `<link rel="icon">`, applies `default_theme` only when `localStorage.voicerag_theme` is unset, and renders theme-aware custom logos/marks across Login, Accept Invite, Client Workspace, and Admin Control Plane.
- **Auth & CSRF Client (`frontend/src/lib/apiClient.ts`, `frontend/src/context/AuthContext.tsx`)**: Reads non-HttpOnly `voicerag_csrf` cookie into `X-CSRF-Token` on `POST`/`PUT`/`PATCH`/`DELETE`, sends `credentials: "include"`, broadcasts `voicerag:unauthorized` on `401`, and avoids Next.js Edge middleware origin drift by letting `<AuthProvider>` / `<AdminGuard>` enforce redirects cleanly on the browser origin.
- **SSE Chat & Session Hook (`frontend/src/hooks/useChatSession.ts`, `frontend/src/components/ChatBox.tsx`)**: Parses streamed SSE tokens, document source citations (`CitationViewer.tsx`), RAG status telemetry, SSE `quota_status` events, and local-storage-backed session state synced with `/api/chat` and `/api/sessions`.
- **Client Quota UI (`frontend/src/lib/quotaTypes.ts`, `ClientSidebar.tsx`, `VoiceStage.tsx`, `TranscriptRail.tsx`)**: Renders a live sidebar footer Spend/Token meter, disables chat composer / Start Voice Call controls cleanly on `blocked`/`paused` status with contextual banners, unwraps structured HTTP `429` error payloads in `useLiveKitSession.ts`, and listens for real-time `RoomEvent.DataReceived` `lk.quota.warning` / `lk.quota.exceeded` events in `LiveKitVoiceBridge.tsx`.
- **LiveKit WebRTC Bridge & Voice Orb (`frontend/src/hooks/useLiveKitSession.ts`, `frontend/src/components/client/LiveKitVoiceBridge.tsx`, `frontend/src/components/client/VoiceOrb.tsx`, `frontend/src/lib/voiceOrbState.ts`)**: Fetches short-lived room tokens from `/api/token`, connects `LiveKitRoom` + `RoomAudioRenderer`, synchronizes active voice/model metadata (`AgentVoiceBadge.tsx`), supports push-to-talk & hands-free controls, and maps WebRTC + RAG streaming states through a single deterministic state machine (`mapVoiceRagOrbState`: `idle | listening | analyzing | speaking`).
- **Control Center UI (`frontend/src/components/settings/UnifiedProviderSettings.tsx`, `SecretKeyField.tsx`)**: Displays active `LLM`, `Voice`, and `RAG` header model pills, 3+2 provider grid, write-only `SecretKeyField`, unified 3-card Voice Engine Selector (`modular_tts` | `gemini_live` | `openai_realtime`) showing only the active engine config, `Voice Delivery Notes`, and a 4-tab `Preview Compiled Prompt` drawer (`text`, `voice`, `gemini_live`, `openai_realtime`).

---

## 10. Environment Variables, Build/Run Operations & Known Constraints

### 10.1 Categorized Environment Variables (`app/config.py`)

#### A. Security, Auth & Server Configuration
| Variable | Default | Purpose | Secret? |
| :--- | :--- | :--- | :--- |
| `APP_ENV` | `"development"` | Runtime mode (`development` vs `production` strict security checks) | No |
| `AUTH_DB_URL` | `"sqlite:///./data/voicerag_auth.db"` | SQLAlchemy database URL for RBAC auth DB | No |
| `VOICERAG_APP_DB_PATH` | `./app.db` *(via env lookup)* | Override path for telemetry/chat/doc SQLite DB | No |
| `VOICERAG_CHECKPOINT_DB_PATH` | `./data/langgraph_checkpoints.db` *(via env lookup)* | Override path for LangGraph `AsyncSqliteSaver` checkpoint DB | No |
| `JWT_SECRET` | `""` | Signing secret (≥32 chars) for HS256 JWTs, CSRF HMAC, & worker internal HMAC token | **Yes** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | JWT & cookie session TTL | No |
| `COOKIE_SECURE` | `False` | Sets `Secure` flag on auth/CSRF cookies (must be `true` in production HTTPS) | No |
| `CSRF_PROTECTION_ENABLED` | `True` | Enables synchronizer-token + Origin validation | No |
| `APP_BASE_URL` | `"http://127.0.0.1:3000"` | Canonical frontend origin for invitation links | No |
| `ALLOWED_ORIGINS` | `"http://127.0.0.1:3000,http://localhost:3000"` | Comma-separated CORS & CSRF allowed origins | No |
| `BOOTSTRAP_ADMIN_EMAIL` | `""` | Initial admin email bootstrapped if 0 admins exist | No |
| `BOOTSTRAP_ADMIN_PASSWORD` | `""` | Initial admin bootstrap password | **Yes** |
| `ADMIN_PASSWORD` / `ADMIN_SESSION_SECRET` | `""` / `""` | Legacy admin config fields (forbidden from settings endpoints) | **Yes** |
| `FASTAPI_BACKEND_URL` | `"http://127.0.0.1:8000"` | Next.js BFF upstream target URL (`frontend/src/lib/bffProxy.ts`) | No |
| `DEFAULT_QUOTA_MODE` / `ENFORCEMENT` / `WARNING_PCT` | `"monthly"` / `"hard_block"` / `80` | Global invite default quota window, enforcement mode & alert threshold (`1..99`) | No |
| `DEFAULT_QUOTA_MAX_SPEND_USD` / `MAX_TOKENS` / `COUNT_LOCAL_TOKENS` | `""` / `""` / `False` | Global invite default spend/token caps (blank = unlimited; non-admin invites only) | No |
| `VOICE_QUOTA_MIN_BUFFER_USD` / `TEXT_QUOTA_MAX_CONCURRENT_STREAMS` | `0.02` / `2` | Cloud voice pre-join USD buffer & max concurrent active chat streams (`hard_block`) | No |
| `VOICERAG_BRANDING_DIR` | `"./data/branding"` | Hardened disk directory storing verified logo & favicon files (`{slot}_{sha256[:12]}.{ext}`) | No |

#### B. LLM, Embedding & Provider Vault Keys
| Variable | Default | Purpose | Secret? |
| :--- | :--- | :--- | :--- |
| `LLM_PROVIDER` | `"gemini"` | Active Text/RAG LLM (`gemini`, `openai`, `openrouter`, `cheaperinference`, `local`) | No |
| `ROUTING_MODE` | `"smart_router"` | Query routing mode | No |
| `EMBEDDING_PROVIDER` | `"local"` | Embedding engine (`local`, `gemini`, `openai`, `openrouter`) | No |
| `GEMINI_API_KEY` | `""` | Google Gemini API key (REST & Live) | **Yes** |
| `GEMINI_CHAT_MODEL` / `GEMINI_FAST_MODEL` | `"gemini-3.1-flash-lite"` / `"gemini-3.1-flash-lite"` | Gemini primary & utility/translation models | No |
| `OPENAI_API_KEY` | `""` | OpenAI API key (LLM, STT, TTS, Embeddings & Realtime Live) | **Yes** |
| `OPENAI_BASE_URL` | `"https://api.openai.com/v1"` | OpenAI REST base URL | No |
| `OPENAI_CHAT_MODEL` / `OPENAI_FAST_MODEL` | `"gpt-4o-mini"` / `"gpt-4o-mini"` | OpenAI primary & fast chat models | No |
| `OPENROUTER_API_KEY` | `""` | OpenRouter API key | **Yes** |
| `OPENROUTER_BASE_URL` | `"https://openrouter.ai/api/v1"` | OpenRouter API base URL | No |
| `OPENROUTER_CHAT_MODEL` / `OPENROUTER_FAST_MODEL` | `"meta-llama/llama-3.1-8b-instruct"` | OpenRouter chat & fast models | No |
| `OPENROUTER_EMBEDDING_MODEL` | `"text-embedding-3-small"` | OpenRouter embedding model | No |
| `CHEAPER_INFERENCE_API_KEY` | `""` | CheaperInference API key | **Yes** |
| `CHEAPER_INFERENCE_BASE_URL` | `"https://api.cheaperinference.com/v1"` | CheaperInference API base URL | No |
| `CHEAPER_INFERENCE_MODEL` | `"deepseek-v4-flash-0731"` | CheaperInference chat model | No |
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_CHAT_MODEL` / `LLM_FAST_MODEL` | `""` / `""` / `"meta-llama/llama-3.1-8b-instruct"` | Generic OpenAI-compatible LLM overrides | **Yes** (Key) / No |
| `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` / `EMBEDDING_MODEL` | `""` / `""` / `"BAAI/bge-small-en-v1.5"` | Embedding overrides | **Yes** (Key) / No |

#### C. Voice Engines, Speech, LiveKit & VAD
| Variable | Default | Purpose | Secret? |
| :--- | :--- | :--- | :--- |
| `VOICE_ENGINE_MODE` | `""` *(effective `"modular_tts"`)* | Canonical Voice Engine (`modular_tts` \| `gemini_live` \| `openai_realtime`) | No |
| `VOICE_MODE` / `GEMINI_LIVE_ENABLED` | `"standard"` / `False` | Legacy bidirectional voice flags mapped automatically to `VOICE_ENGINE_MODE` | No |
| `VOICE_PROVIDER` | `None` | Set `"disabled"` to enforce offline text-only mode | No |
| `STT_PROVIDER` / `TTS_PROVIDER` | `"gemini"` / `"openai"` | Modular voice STT and TTS providers | No |
| `GEMINI_LIVE_MODEL` / `VOICE` / `THINKING_LEVEL` | `"gemini-3.8-live"` / `"Charon"` / `"LOW"` | Gemini Multimodal Live config | No |
| `GEMINI_LIVE_SYSTEM_INSTRUCTION` | `""` | Legacy live instruction synced with `VOICE_DELIVERY_NOTES` | No |
| `OPENAI_REALTIME_MODEL` / `VOICE` | `"gpt-realtime-2.1-mini"` / `"marin"` | OpenAI Realtime GA v1 model & voice | No |
| `OPENAI_REALTIME_VAD_MODE` / `EAGERNESS` / `BASE_URL` | `"semantic_vad"` / `"auto"` / `""` | OpenAI Realtime turn detection & endpoint override | No |
| `GEMINI_STT_MODEL` / `GEMINI_TTS_MODEL` | `"gemini-3.5-transcribe-live"` / `"gemini-3.8-flash-lite-tts"` | Modular Gemini speech models | No |
| `GEMINI_TTS_VOICE_EN` / `HI` / `AR` / `DEFAULT` | `"Kore"` / `"Puck"` / `"Leda"` / `"Kore"` | Language-specific Gemini TTS voices | No |
| `OPENROUTER_STT_*` / `OPENROUTER_TTS_*` | `openai/gpt-4o-mini-transcribe` / `elevenlabs/eleven-v4-turbo` / `"george"` | OpenRouter speech models & voices | No |
| `OPENAI_TTS_BASE_URL` / `MODEL` / `VOICE` | `https://api.openai.com/v1` / `"tts-1"` / `"alloy"` | OpenAI TTS overrides | No |
| `STT_API_KEY` / `BASE_URL` / `MODEL` & `TTS_*` / `TTS_HINGLISH_*` | `""` / `whisper-1` / `Kore` | Capability-specific speech overrides | **Yes** (Keys) / No |
| `LIVEKIT_URL` | `"ws://127.0.0.1:7880"` | LiveKit signaling URL | No |
| `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | Dev placeholders *(omitted)* | LiveKit server credentials | **Yes** |
| `SILERO_VAD_MIN_SPEECH_DURATION` / `ACTIVATION` / `DEACTIVATION` | `0.12` / `0.60` / `0.45` | Silero VAD parameters (requires worker restart) | No |

#### D. RAG, Local LLM, Semantic Router & Agent Persona
| Variable | Default | Purpose | Secret? |
| :--- | :--- | :--- | :--- |
| `LOCAL_LLM_URL` / `API_KEY` / `MODEL` / `RUNTIME` | `"http://127.0.0.1:11434"` / `""` / `""` / `"ollama"` | Local inference server settings | **Yes** (`LOCAL_LLM_API_KEY`) / No |
| `LOCAL_DISABLE_THINKING` / `SCRUB_THINK_TAGS` / `MAX_TOKENS` / `NUM_CTX` | `True` / `True` / `200` / `4096` | Local LLM streaming & context controls | No |
| `OFFLINE_EMBED_MODEL` / `RERANK_*` / `OFFLINE_QDRANT_PATH` | `"qwen3-embedding:0.6b"` / `"BAAI/bge-reranker-v2-m3"` (`0.35`) / `"./qdrant_local_db"` | Offline RAG pipeline configuration | No |
| `QDRANT_URL` / `QDRANT_API_KEY` | `""` / `""` | Optional remote Qdrant server URL & API key (when set, bypasses embedded on-disk storage) | **Yes** (`QDRANT_API_KEY`) / No |
| `QDRANT_STORAGE_PATH` / `QDRANT_COLLECTION_NAME` | `"./qdrant_storage"` / `"enterprise_kb"` | Default embedded Qdrant local storage path & active collection | No |
| `FALLBACK_SCORE_THRESHOLD` / `RERANKER_GATE_THRESHOLD` / `CHUNK_FLOOR` | `0.30` / `0.28` / `0.15` | Retrieval grounding thresholds & fail-closed cutoff | No |
| `FALLBACK_STRICT_RESPONSE` | `"I'm sorry, but I couldn't find specific information regarding that in my knowledge base."` | Zero-LLM abstention message | No |
| `FASTEMBED_CACHE_DIR` / `OFFLINE_MODELS_ONLY` / `ENABLE_RERANKER` | `.models_cache/fastembed` / `False` / `False` | Local ONNX cache & reranker toggle | No |
| `ENABLE_DOCUMENT_OCR` / `OCR_MAX_PAGES` / `DOC_ZIP_MAX_UNCOMPRESSED_MB` / `CHUNK_EMBED_BATCH_SIZE` | `True` / `25` / `200` / `48` | Document OCR enablement/cap, OOXML ZIP-bomb cap & delta embedding batch size | No |
| `ENABLE_GATE1_NOISE_FILTER` / `GATE2_SOCIAL_FASTPATH` / `SEMANTIC_SOCIAL_ROUTER` / `SEMANTIC_ROUTER_THRESHOLD` | `True` / `True` / `True` / `0.78` | Hot-reloadable conversational gating controls | No |
| `AGENT_NAME` / `DESCRIPTION` / `SPEAKING_STYLE` / `CUSTOM_SPEAKING_STYLE_DESC` | `"VoiceRag Assistant"` / `"Enterprise multilingual voice & RAG assistant"` / `"friendly"` / `""` | Canonical `AgentPersona` identity & tone | No |
| `AGENT_BEHAVIOR_INSTRUCTIONS` / `AGENT_GREETING` / `CUSTOM_SYSTEM_PROMPT` / `VOICE_DELIVERY_NOTES` | `""` / `"Hello! How can I help you today?"` / `""` / `""` | Behavioral directives, greeting, & delivery notes | No |

### 10.2 Build & Startup Commands

```powershell
# 1. Start LiveKit Signaling Server (external binary)
.\bin\livekit-server.exe --dev

# 2. Start FastAPI Backend (from repo root)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# (or dev hot-reload with ProactorEventLoop on Windows): .\.venv\Scripts\python.exe run_server.py

# 3. Start LiveKit Voice Worker (separate process with IS_WORKER=1)
$env:IS_WORKER="1"; $env:PYTHONPATH="."; .\.venv\Scripts\python.exe app\worker\livekit_worker.py dev

# 4. Build & Start Next.js Frontend
cd frontend
.\node_modules\.bin\tsc.cmd --noEmit
npm run build
npm run start
```
*(Or use `.\.venv\Scripts\python.exe start_dev.py` to pre-flight check LiveKit `:7880`, run `test_phase5.py`, and launch all 3 processes together.)*

### 10.3 Test Suite Inventory (`tests/`)
37 test & evaluation scripts exist under `tests/`:
- **Auth, RBAC, Quotas, Branding & E2E Security**: `test_branding.py`, `test_user_quotas.py`, `test_rbac_phase1.py`, `test_rbac_phase2.py`, `test_rbac_phase3.py`, `test_rbac_phase4.py`, `test_rbac_e2e_playwright.py`
- **Voice Engines & Persona**: `test_openai_realtime_and_persona.py`, `test_gemini_live_realtime.py`, `test_gemini_multilingual.py`, `test_model_aware_voices.py`, `test_openai_tts_isolation.py`, `test_cheaperinference_voice_precedence.py`, `test_openrouter_voice_binding.py`, `test_livekit_worker_gating.py`, `test_livekit_worker_voice_binding.py`, `test_phase1_livekit_worker.py`
- **RAG, Retrieval, Local LLM & Telemetry**: `test_local_llm_and_offline_rag.py`, `test_qdrant_outage_handling.py`, `test_reranker_cache.py`, `test_retrieval_recall_and_gating.py`, `test_semantic_router_and_reranker.py`, `test_semantic_router_and_social_guards.py`, `test_noise_and_social_gates.py`, `test_conversational_intelligence_flow.py`, `test_telemetry_analytics.py`, `test_analytics.py`
- **Settings, Discovery, Workspace & Regressions**: `test_settings_api.py`, `test_provider_model_isolation.py`, `test_unified_ai_configuration.py`, `test_phase1_dual_workspace.py`, `test_defect_fixes.py`, `test_pipeline.py`, `test_api.py`, `test_phase5.py`, plus manual/eval scripts (`run_6turn_qa.py`, `run_evaluations.py`).
- **Command**: `.\.venv\Scripts\python.exe -m pytest tests/<test_file>.py -v`

### 10.4 Documented Operational Constraints
1. **Embedded Qdrant Single-Worker Lock**: In default embedded mode (`QDRANT_URL` unset), `AsyncQdrantClient(path="./qdrant_storage")` acquires an exclusive `portalocker` OS file lock. FastAPI must run with a single worker (`--workers 1`, enforced against `WEB_CONCURRENCY > 1`); the LiveKit worker (`IS_WORKER=1`) and standalone test processes cannot open `./qdrant_storage` concurrently while FastAPI holds the lock—the worker must route vector search via HTTP `POST /api/internal-search` using `X-Internal-Service-Token`. For multi-worker deployments, configure `QDRANT_URL` (and optional `QDRANT_API_KEY`).
2. **SQLite Concurrent Writer Behavior**: Both `app.db` and `data/voicerag_auth.db` operate in WAL mode (`busy_timeout=30000`). While concurrent reads proceed non-blockingly, external scripts writing concurrently during heavy server activity can encounter lock contention unless using a separate DB path (`VOICERAG_APP_DB_PATH`).
3. **Windows Non-Admin & Thread-Pool Constraints**:
   - `upload.py` and `main.py` force `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, and `HF_HUB_DISABLE_SYMLINKS_WARNING=1` to avoid Windows non-admin symlink errors with HuggingFace Hub and thread contention during ONNX inference.
   - `run_server.py` forces `asyncio:ProactorEventLoop` on `win32`; PowerShell ExecutionPolicy can block `npm.ps1` / `npx.ps1` (`cmd /c` avoids this cleanly).
4. **LiveKit & Realtime Audio Constraints**:
   - OpenAI Realtime forbids changing `voice` mid-session after the first audio frame is emitted (`apply_hot_reload` queues voice changes until a new session) and caps sessions at 60 minutes (proactive 55-minute reconnect notice implemented).
   - `Silero VAD` threshold parameters (`SILERO_VAD_*`) require restarting `livekit_worker.py` to apply.
5. **Pre-RBAC Legacy Tests**: Older unauthenticated endpoint tests (`test_settings_api.py`, `test_api.py`, etc.) require FastAPI `require_admin` / `get_current_user` overrides or valid session/CSRF cookies since RBAC enforcement was enabled.
