# VoiceRag — Comprehensive Current-State Architecture & Configuration Audit

**Document:** DELIVERABLE 1 — `VOICERAG_CURRENT_STATE.md`  
**Audit Date:** November 18, 2026  
**Auditor Roles:** Lead Orchestrator, Senior Software Architect, AI Infrastructure Specialist, Independent QA Auditor  
**Repository Path:** `C:\Users\arehman\Desktop\AI Projects\VoiceRag`  
**Scope:** Repository layout, active technology stack, database schemas, vector storage, voice pipelines, and existing settings architecture.

---

## 1. Executive Architectural Summary

VoiceRag is an enterprise multimodal real-time voice and text conversational RAG (Retrieval-Augmented Generation) assistant. The application enables low-latency (<1s turn response), multilingual conversational interactions across English, Hindi/Urdu (in colloquial Roman script), and Gulf/Qatari Arabic.

The system runs across **three concurrent, decoupled processes** managed in development by [start_dev.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/start_dev.py#L102-L148):
1. **FastAPI Backend (`port 8000`)**: Hosts the REST API, LangGraph workflow execution, document ingestion/chunking, analytics, and settings endpoints.
2. **LiveKit Agent Worker**: A Python WebRTC agent process (`livekit_worker.py dev`) running an event-driven session loop with Silero Voice Activity Detection (VAD), pre-recorded low-latency voice acknowledgement playback, STT transcription, and TTS voice synthesis.
3. **Next.js 14 Frontend (`port 3000`)**: A React 18 App Router web interface featuring an interactive live audio visualizer (`@livekit/components-react`), streaming chat bubble interface with clickable inline citations, a drag-and-drop document manager, a cost/token analytics dashboard, and a 9-category visual settings console.

```mermaid
graph TD
    subgraph Client Layer
        Browser["User Browser (WebRTC Audio + Chat UI)"]
        NextJS["Next.js 14 App Router (Port 3000)"]
    end

    subgraph Transport & Signaling
        LiveKitServer["LiveKit Server (Port 7880 / WebRTC)"]
    end

    subgraph Processing & Worker Layer
        Worker["LiveKit Agent Worker (livekit_worker.py)"]
        Silero["Silero VAD (Local ONNX)"]
        AckMgr["AcknowledgementManager (<1ms RAM Audio)"]
    end

    subgraph Backend & AI Orchestration Layer
        FastAPI["FastAPI Backend (Port 8000)"]
        LangGraph["LangGraph Workflow (translate -> retrieve -> answer)"]
        GeminiSDK["Google GenAI SDK (3.1 Flash-Lite / 3.8 TTS)"]
        OpenAISDK["LangChain ChatOpenAI (OpenRouter / CheaperInference)"]
    end

    subgraph Data & Persistence Layer
        SQLite["SQLite (app.db - WAL Mode)"]
        Qdrant["Embedded Qdrant (./qdrant_storage - 384d BGE Hybrid)"]
        EnvFile[".env File (Root Config Store)"]
    end

    Browser <-->|WebRTC Audio Track| LiveKitServer
    Browser <-->|HTTP / React UI| NextJS
    NextJS <-->|Reverse Proxy API| FastAPI
    LiveKitServer <-->|WebRTC Data/Audio| Worker
    Worker --> Silero
    Worker --> AckMgr
    Worker <-->|HTTP Keep-Alive Proxy| FastAPI
    FastAPI --> LangGraph
    LangGraph --> GeminiSDK
    LangGraph --> OpenAISDK
    LangGraph <--> Qdrant
    FastAPI <--> SQLite
    Worker <--> SQLite
    FastAPI <--> EnvFile
```

---

## 2. Complete Repository Structure

```
VoiceRag/
├── app/
│   ├── __init__.py                       # Package marker
│   ├── config.py                         # Pydantic SettingsConfigDict loading from .env
│   ├── main.py                           # FastAPI application, CORS, lifecycle hooks, token generation
│   ├── api/                              # HTTP REST API Endpoints
│   │   ├── __init__.py
│   │   ├── analytics.py                  # Endpoints: /api/analytics/overview, /conversations, /breakdown
│   │   ├── chat.py                       # Endpoints: /api/chat, /api/chat/history, /api/sessions
│   │   ├── settings.py                   # Endpoints: GET/POST /api/settings, /api/settings/diagnostic
│   │   └── upload.py                     # Endpoints: POST /api/upload, GET/DELETE /api/documents
│   ├── assets/acknowledgements/          # RAM-cached conversational audio clips (<1ms playback)
│   │   ├── ar/                           # Arabic audio clips (e.g., lahza_wahida.wav, abshir_daqiqa.wav)
│   │   ├── en/                           # English audio clips (e.g., let_me_check.wav, one_moment.wav)
│   │   ├── hi/                           # Hindi/Hinglish audio clips (e.g., ek_second.wav, rukiye_check_karta_hoon.wav)
│   │   └── neutral/                      # Acoustic cues (e.g., soft_chime.wav, earcon.wav)
│   ├── core/                             # Core Data, Storage, and Telemetry Engine
│   │   ├── __init__.py
│   │   ├── database.py                   # Async SQLite (aiosqlite) with WAL mode, pooling, and telemetry
│   │   ├── ingest.py                     # PDF/MD text extraction and recursive markdown splitting
│   │   ├── pricing.py                    # Multi-provider pricing catalog, usage token extraction, cost math
│   │   ├── qdrant_client.py              # Embedded Qdrant client, dense BGE 384d + sparse BM25, cross-encoder rerank
│   │   └── state.py                      # AgenticVoiceState TypedDict definition
│   ├── graph/                            # LangGraph Multi-turn Conversational Graph
│   │   ├── __init__.py
│   │   ├── edges.py                      # route_after_retrieval routing logic
│   │   ├── nodes.py                      # translate_query_node, retrieve_node, generate_answer_node
│   │   ├── state.py                      # GraphState alias
│   │   └── workflow.py                   # StateGraph assembly, MemorySaver compilation
│   └── worker/                           # LiveKit Realtime Voice Agent Subsystem
│       ├── __init__.py
│       ├── acknowledgement.py            # AcknowledgementManager (zero-latency audio cues)
│       ├── adapters.py                   # Provider-replaceable adapters: GeminiSTT, GeminiTTSAdapter, OpenAI TTS
│       ├── audio_pipeline.py             # strip_citations_for_tts() and phonetic smoothing
│       └── livekit_worker.py             # LiveKit AgentServer entrypoint, VAD session loop, graph dispatch
├── frontend/                             # Next.js 14 Frontend Application
│   ├── package.json                      # Next.js, React 18, LiveKit WebRTC client, Tailwind
│   ├── tailwind.config.ts                # Tailwind design configuration
│   └── src/
│       ├── app/
│       │   ├── layout.tsx                # Root layout with sidebar navigation
│       │   ├── page.tsx                  # Main multimodal workspace (Voice visualizer + Chat + Document drawer)
│       │   ├── analytics/page.tsx        # Comprehensive usage & cost telemetry dashboard
│       │   ├── settings/page.tsx         # 9-category visual settings editor & diagnostic console
│       │   └── api/                      # Next.js Server-Side API proxies to FastAPI backend
│       │       ├── analytics/route.ts
│       │       ├── chat/route.ts
│       │       ├── health/route.ts
│       │       ├── settings/route.ts
│       │       ├── token/route.ts        # Next.js LiveKit JWT token generator
│       │       └── upload/route.ts
│       ├── components/
│       │   ├── ChatBox.tsx               # Chat message list with clickable markdown citations
│       │   ├── CitationViewer.tsx        # Collapsible drawer showing retrieved chunk text and scores
│       │   ├── Controls.tsx              # Audio/mic mute controls and view switchers
│       │   ├── DocumentUploader.tsx      # Drag-and-drop document upload interface
│       │   ├── Sidebar.tsx               # Navigation sidebar
│       │   ├── StatusBadge.tsx           # Connection state indicators
│       │   └── VoiceVisualizer.tsx       # WebRTC audio frequency bar visualizer
│       └── hooks/
│           ├── useChatSession.ts         # Hook managing text chat interactions and polling
│           └── useLiveKitSession.ts      # Hook managing WebRTC room lifecycle and audio tracks
├── tests/                                # Test Suite
│   ├── test_acknowledgement.py           # Verification of zero-latency audio cue streaming
│   ├── test_analytics.py                 # Telemetry persistence and calculation tests
│   ├── test_api.py                       # REST API endpoint tests
│   ├── test_gemini_multilingual.py       # Language detection, romanization, and Arabic handling
│   ├── test_phase5.py                    # Pre-flight integration test suite
│   ├── test_pipeline.py                  # End-to-end RAG pipeline tests
│   └── test_settings_api.py              # Settings masking, atomic updates, and diagnostic checks
├── data/knowledge_base/                  # Enterprise Grounding Documents (SLA policies, manuals)
├── models/fastembed_cache/               # Local offline ONNX weights for BGE-small embeddings
├── bin/                                  # Pre-compiled binaries (livekit-server.exe)
├── qdrant_storage/                       # Local on-disk Qdrant embedded collection storage
├── app.db                                # SQLite database (sessions, messages, docs, usage records)
├── .env                                  # Active environment configuration
├── .env.example                          # Documented environment template
├── requirements.txt                      # Backend dependencies
├── run_server.py                         # Standalone FastAPI runner
└── start_dev.py                          # Unified multi-process dev environment launcher
```

---

## 3. Technology Stack & Dependency Inspection

### 3.1 Backend Dependencies (`requirements.txt` vs `.venv` Installed)

| Package | Version in `requirements.txt` | Installed in `.venv` | Actively Imported In | Architectural Responsibility |
|---|---|---|---|---|
| **fastapi** | `>=0.110.0` | `0.162.2` | [app/main.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/main.py), `app/api/*.py` | Asynchronous HTTP REST framework, CORS handling, route dispatching. |
| **uvicorn** | `[standard]>=0.28.0` | `0.54.0` | [start_dev.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/start_dev.py#L114-L123), `run_server.py` | ASGI server running with ProactorEventLoop on Windows. |
| **pydantic** | `>=2.6.0` | `2.14.3` | [app/api/settings.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L7), `app/api/chat.py` | Request/response data validation schemas (`SettingItem`, `CategoryGroup`, `ChatRequest`). |
| **pydantic-settings** | `>=2.2.0` | `2.16.2` | [app/config.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L2) | Type-safe environment variable parsing from `.env` via `BaseSettings`. |
| **langgraph** | `>=0.0.30` | `1.2.20` | [app/graph/workflow.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/workflow.py#L1-L15) | Cyclic state machine orchestrating query translation, retrieval, and grounded answer synthesis. |
| **langgraph-checkpoint-sqlite** | `>=0.0.1` | `3.1.3` | *Transitive / Installed* | Available for SQLite state checkpointing; currently `workflow.py` utilizes in-memory `MemorySaver`. |
| **langchain-core** | `>=0.1.30` | `1.7.6` | [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L15-L16) | Message abstractions (`HumanMessage`, `AIMessage`, `SystemMessage`) and `RunnableConfig`. |
| **langchain-openai** | `>=0.0.8` | `1.7.4` | [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L17) | `ChatOpenAI` client connecting to OpenRouter, CheaperInference, or direct OpenAI endpoints. |
| **langchain-community** | `>=0.4.0` | `0.4.2` | [app/core/qdrant_client.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L24) | Wrapper providing `FastEmbedEmbeddings` integration. |
| **fastembed** | `>=0.9.0` | `0.9.1` | [app/core/qdrant_client.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L24-L26) | Offline local execution: 384d BGE dense embeddings, BM25 sparse hashing, and Cross-Encoder reranking. |
| **qdrant-client** | `>=1.8.0` | `1.20.0` | [app/core/qdrant_client.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L13-L23) | Embedded vector database client (`AsyncQdrantClient(path=STORAGE_PATH)`), hybrid RRF search. |
| **livekit-agents** | `>=0.8.0` | `1.8.11` | [app/worker/livekit_worker.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L15), [adapters.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L12) | WebRTC voice agent lifecycle, session management, audio emitters, STT/TTS base interfaces. |
| **livekit-api** | `>=0.6.0` | `1.2.2` | [app/main.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/main.py#L23) | Server-side JWT token generation (`AccessToken`, `VideoGrants`) for WebRTC room join authorization. |
| **livekit-plugins-openai** | `>=0.8.0` | `1.8.11` | [app/worker/adapters.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L31-L32) | OpenAI STT (`whisper-1`) and TTS (`tts-1`). Patched in `adapters.py` for non-streaming proxies. |
| **livekit-plugins-silero** | `>=0.8.0` | `1.8.11` | [app/worker/livekit_worker.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L19) | Local neural VAD for low-latency speech detection, turn endpointing, and barge-in interruption. |
| **livekit-plugins-google** | `>=1.8.11` | `1.8.11` | [app/worker/adapters.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L25) | `livekit.plugins.google.beta.GeminiSTT` for real-time bidirectional streaming audio transcription. |
| **google-genai** | `>=3.1.0` | `3.1.0` | [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L8-L10), [adapters.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L18) | Official Google GenAI SDK for Gemini 3.1 Flash-Lite reasoning and Gemini 3.8 Flash-Lite TTS audio. |
| **aiosqlite** | `>=0.20.0` | `0.22.1` | [app/core/database.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L2) | Asynchronous SQLite interface with WAL mode and connection pooling. |
| **pymupdf4llm** | `>=2.1.0` | `2.1` | [app/api/upload.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/upload.py#L21) | High-fidelity PDF-to-Markdown document conversion with full table structure extraction. |
| **python-multipart** | `>=0.0.9` | `0.0.33` | [app/api/upload.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/upload.py#L10) | Form-data parser for multipart document uploads in FastAPI. |
| **python-dotenv** | `>=1.0.1` | `1.2.4` | [app/api/settings.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L8) | Key-value `.env` parser and atomic file update engine. |
| **httpx** | `>=0.27.0` | `0.28.1` | [app/core/qdrant_client.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L12) | Persistent keep-alive HTTP client pool for cross-process search proxying. |
| **pytest** | `>=8.0.0` | `9.2.0` | `tests/*.py` | Test execution framework. |

### 3.2 Frontend Dependencies (`frontend/package.json`)

| Package | Version | Architectural Responsibility |
|---|---|---|
| **next** | `14.2.0` | React App Router framework, SSR pages, dynamic server API proxy routes. |
| **react** / **react-dom** | `^18.2.0` | Core UI library, state hooks, and component lifecycle management. |
| **@livekit/components-react** | `^2.6.0` | Real-time WebRTC room provider (`LiveKitRoom`), audio renderer, and animated audio visualizer. |
| **livekit-client** | `^2.5.0` | Low-level WebRTC protocol client handling tracks, peer connections, and signaling. |
| **livekit-server-sdk** | `^2.6.0` | Server-side JWT token generation inside Next.js App Router route handlers. |
| **react-dropzone** | `^14.2.3` | Drag-and-drop document upload interface for PDFs and Markdown files. |
| **lucide-react** | `^0.350.0` | Icon library across header, chat, controls, and settings tabs. |
| **tailwindcss** | `^3.4.0` | Utility CSS framework for responsive styling. |

---

## 4. Database Technologies & Data Schemas

### 4.1 Relational Storage: SQLite (`app.db`)
The relational database is a local SQLite database (`app.db`) accessed via `aiosqlite` with Write-Ahead Logging (`PRAGMA journal_mode=WAL`) enabled for concurrent reads and writes ([app/core/database.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L27-L29)).

Tables are created synchronously on startup via `init_db_sync()` ([database.py:24-123](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L24-L123)). No migration tool (such as Alembic) is present; schema definition is entirely idempotent SQL DDL:

#### 1. `sessions` Table
Tracks conversation sessions ([database.py:31-36](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L31-L36)).
```sql
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    title TEXT
);
```

#### 2. `chat_history` Table
Stores all user and agent messages with source citation JSON metadata ([database.py:38-47](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L38-L47)).
```sql
CREATE TABLE IF NOT EXISTS chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    sender TEXT,
    content TEXT,
    citations_json TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(session_id) REFERENCES sessions(session_id)
);
```

#### 3. `uploaded_documents` Table
Tracks document ingestion state and chunk counts ([database.py:49-56](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L49-L56)).
```sql
CREATE TABLE IF NOT EXISTS uploaded_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT UNIQUE,
    chunk_count INTEGER,
    status TEXT,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

#### 4. `api_usage_records` Table
Stores granular per-request telemetry for every STT, LLM, and TTS interaction ([database.py:58-85](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L58-L85)).
```sql
CREATE TABLE IF NOT EXISTS api_usage_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT,
    conversation_id TEXT,
    service_type TEXT NOT NULL,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cached_tokens INTEGER DEFAULT 0,
    audio_input_tokens INTEGER DEFAULT 0,
    audio_output_tokens INTEGER DEFAULT 0,
    audio_duration_seconds REAL DEFAULT 0.0,
    character_count INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0.0,
    pricing_version TEXT DEFAULT '2026-03-v1',
    is_estimated INTEGER DEFAULT 0,
    status TEXT DEFAULT 'success',
    error_message TEXT DEFAULT NULL,
    metadata_json TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_api_usage_convo_ts ON api_usage_records (conversation_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_api_usage_ts ON api_usage_records (timestamp);
CREATE INDEX IF NOT EXISTS idx_api_usage_provider_service ON api_usage_records (provider, service_type);
CREATE INDEX IF NOT EXISTS idx_api_usage_request_id ON api_usage_records (request_id);
```

#### 5. Reporting Views
- `v_session_usage_summary` ([database.py:87-105](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L87-L105)): Computes conversation-level aggregated costs, request counts, token counts, and audio durations.
- `v_provider_breakdown` ([database.py:108-122](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L108-L122)): Aggregates requests, failure counts, and costs by provider, service type, and model ID.

> [!IMPORTANT]
> **Database Finding**: There is **NO `settings` table** in `app.db`. All configuration is persisted to the file system in `.env`.

---

### 4.2 Vector Database: Embedded Qdrant (`./qdrant_storage`)
Vector retrieval is powered by an embedded on-disk instance of Qdrant ([app/core/qdrant_client.py:31-75](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L31-L75)):
- **Storage Location**: `./qdrant_storage` (on-disk SQLite/RocksDB embedded store).
- **Collection Name**: `enterprise_kb` ([qdrant_client.py:32](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L32)).
- **Dense Vector Parameters**:
  - Model: `BAAI/bge-small-en-v1.5` (via `FastEmbedEmbeddings`)
  - **Vector Dimension**: Strictly fixed to **384 dimensions** (`DENSE_DIM = 384`, [qdrant_client.py:34](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L34))
  - Distance Metric: `Distance.COSINE`
- **Sparse Vector Parameters**:
  - Model: `Qdrant/bm25` (via FastEmbed `Bm25`) for lexical matching
- **Reranker Engine**:
  - Model: `BAAI/bge-reranker-base` (via FastEmbed `TextCrossEncoder`)
- **Search Pipeline**:
  1. Dense vector embedding (384d) + BM25 sparse hashing.
  2. Hybrid execution via Qdrant Reciprocal Rank Fusion (`FusionQuery(fusion=Fusion.RRF)` with limit=40).
  3. Cross-encoder reranking of the top 40 candidates.
  4. Sigmoid normalization and score thresholding (`FALLBACK_SCORE_THRESHOLD = 0.30`).

---

## 5. Existing Settings Architecture

### 5.1 Architecture Overview
Configuration in VoiceRag is currently managed through a **file-based environment variable persistence model** rather than database rows.

```mermaid
sequenceDiagram
    autonumber
    actor Admin as User / Admin
    participant Frontend as Next.js Settings Page (src/app/settings/page.tsx)
    participant NextRoute as Next.js API Proxy (src/app/api/settings/route.ts)
    participant FastAPI as FastAPI Backend (app/api/settings.py)
    participant Config as app.config.settings (Singleton)
    participant EnvFile as .env File on Disk
    participant Worker as LiveKit Worker Process (Separate Process)

    Admin->>Frontend: View Settings
    Frontend->>NextRoute: GET /api/settings
    NextRoute->>FastAPI: GET http://127.0.0.1:8000/api/settings
    FastAPI->>EnvFile: Read raw keys via dotenv_values()
    FastAPI->>FastAPI: Mask secret keys (mask_secret)
    FastAPI-->>Frontend: Return { categories, effective }
    
    Admin->>Frontend: Modify values and click "Save Settings"
    Frontend->>NextRoute: POST /api/settings { settings: { KEY: VAL } }
    NextRoute->>FastAPI: POST http://127.0.0.1:8000/api/settings
    FastAPI->>FastAPI: Discard masked sentinels & unchanged keys
    FastAPI->>EnvFile: write_env_safely() (atomic .tmp -> .bak -> replace)
    FastAPI->>FastAPI: os.environ[key] = val
    FastAPI->>Config: setattr(settings, key, val) (FastAPI Process Updated)
    FastAPI-->>Frontend: Return { status: "success", updated_keys }
    
    note over Worker: LiveKit Worker is a separate OS process.<br/>It loaded .env once on boot.<br/>Worker does NOT receive in-memory updates!
```

### 5.2 Settings Display, Configuration, and Retrieval
- **Display Location**: `frontend/src/app/settings/page.tsx` (1,483 lines).
- **Organization**: Fragmented across **9 tab categories**:
  1. `ai_models`: Primary provider dropdown (`LLM_PROVIDER`) and model strings.
  2. `smart_router`: Fallback model and cascade settings.
  3. `stt`: Speech-to-text engine selection (`STT_PROVIDER`) and models.
  4. `tts`: Text-to-speech engine selection (`TTS_PROVIDER`) and models.
  5. `voices`: Multilingual voice persona strings (`GEMINI_TTS_VOICE_EN/HI/AR`).
  6. `rag`: Qdrant storage path, collection name, and score threshold.
  7. `security`: Masked API key inputs with reveal toggles.
  8. `integrations`: LiveKit URL, credentials, and custom endpoint overrides.
  9. `diagnostics`: System health status and LiveKit token ping test.
- **Backend Endpoint**:
  - `GET /api/settings` ([app/api/settings.py:275-329](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L275-L329)):
    - Reads values from `.env` via `dotenv_values()` with fallback to `os.environ` and `settings`.
    - Automatically masks keys defined in `SECRET_KEYS` via `mask_secret()` (e.g. `sk-or-...5a9b` or `********`).
    - Returns structured category groups and computed `effective` properties.

### 5.3 Settings Persistence & Atomic File Writing
- **Save Endpoint**:
  - `POST /api/settings` ([app/api/settings.py:331-382](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L331-L382)):
    - Payload: `{ settings: { [key: string]: string } }`
    - Security Guard: `is_masked_or_sentinel()` ignores masked values (e.g. `********` or `sk-or-...5a9b`) to prevent wiping credentials.
    - Atomic Disk Persistence: Calls `write_env_safely(updates)` ([settings.py:176-235](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L176-L235)). Reads `.env`, replaces matching lines via regex while preserving comments and order, writes to `.env.tmp`, copies existing `.env` to `.env.bak`, and executes `os.replace(".env.tmp", ".env")`.
    - Live In-Memory Mutation: Modifies `os.environ[key] = clean_val` and updates `settings` singleton attributes dynamically in the FastAPI process ([settings.py:364-371](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L364-L371)).

### 5.4 Scope and Lifecycle Evaluation
- **Global Scope**: All settings are application-wide; there is no user-level, project-level, or tenant-level isolation.
- **Immediate Effect (FastAPI)**: Text chat requests (`/api/chat`) and retrieval calls executed within the FastAPI process immediately reflect updated `settings` values without restarting the web server.
- **Delayed Effect (LiveKit Worker - CRITICAL GAP)**:
  - The LiveKit Agent Worker is spawned by [start_dev.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/start_dev.py#L127-L128) as an independent Python child process (`app/worker/livekit_worker.py dev`).
  - The worker process reads `config.settings` once on startup and initializes static adapter instances (`create_stt_adapter()`, `openai.TTS(...)`).
  - In-memory updates applied by FastAPI during `POST /api/settings` **do not propagate** across the process boundary.
  - **Live voice sessions continue using the startup configuration until the worker process is killed and restarted.**

---

## 6. Test Suite and Runtime Verification

The repository contains an active, passing test suite executed via Pytest:
- **`tests/test_settings_api.py`** (5 passed):
  - `test_get_settings_categories_and_masking`: Verifies 9 categories and secret masking.
  - `test_post_settings_update_safe_values`: Verifies safe updates preserving `.env` comments.
  - `test_post_settings_masked_sentinel_not_overwritten`: Verifies sentinels prevent credential loss.
  - `test_post_settings_new_real_secret_updates`: Verifies unmasked secrets update correctly.
  - `test_settings_diagnostic_and_health`: Verifies `/api/settings/diagnostic` and `/health`.
- **`tests/test_analytics.py`** (Passing): Verifies telemetry persistence, token aggregation, and cost calculations in `app.db`.
- **`tests/test_gemini_multilingual.py`** (Passing): Verifies language detection, Devanagari/Urdu romanization, and Gulf Arabic preservation.
- **`tests/test_acknowledgement.py`** (Passing): Verifies sub-1ms audio cue loading and non-blocking playback.

All source code and test suite artifacts confirm the architecture described above.
