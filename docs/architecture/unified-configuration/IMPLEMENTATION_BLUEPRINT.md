# VoiceRag — Implementation Blueprint: Unified AI Configuration System

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Author**: Principal Software Architect & Lead System Orchestrator  
**Target Path**: `docs/architecture/unified-configuration/IMPLEMENTATION_BLUEPRINT.md`

---

## Executive Summary

The VoiceRag platform requires a decoupled, capability-based AI configuration system to replace its tightly coupled, legacy provider settings. An exhaustive empirical audit of the VoiceRag codebase revealed critical operational realities:
1. **OpenAI Reality**: While OpenAI SDK classes (`ChatOpenAI`, `livekit.plugins.openai`) are present, they are utilized strictly as client protocol wrappers targeting OpenRouter (`https://openrouter.ai/api/v1`) or CheaperInference (`https://api.cheaperinference.com/v1`). There is zero empirical runtime evidence of direct OpenAI (`api.openai.com`) execution in historical database logs (`VERIFIED IN SOURCE`, `VERIFIED BY TEST`).
2. **LiveKit Audio Pipeline Reality**: Native `GeminiTTSAdapter` was commented out in `app/worker/livekit_worker.py` due to Tier 1 rate limits. The active live voice worker currently proxies TTS through CheaperInference using `openai.TTS(model="gemini-3.8-flash-lite-tts")` with a non-streaming byte buffer (`VERIFIED IN SOURCE`).
3. **Configuration Precedence Bug**: In `app/config.py:184-189`, `effective_llm_provider` evaluates to `"openrouter"` whenever `OPENROUTER_API_KEY` is set, completely overriding explicit selections of `"openai"` (`VERIFIED IN SOURCE`).
4. **Embedding Storage Reality**: FastEmbed BGE-small (384-dimensional) is hardcoded in `app/core/qdrant_client.py:33-34`. However, original uploaded documents are fully persisted on disk in `data/knowledge_base/` (`app/api/upload.py:77-80`), making zero-downtime Blue-Green re-indexing physically feasible (`VERIFIED IN SOURCE`).
5. **Worker Synchronization Gap**: The LiveKit worker runs as an independent OS process spawned by `start_dev.py`. In-memory FastAPI settings updates do not reach the voice agent (`VERIFIED IN SOURCE`).

This blueprint provides the definitive, repository-grounded architectural specification for implementing the Unified AI Configuration system across seven sequential, dependency-ordered implementation bricks.

---

## Architectural Principles & Scope Boundaries

### 1. Scope Constraints
* **Phase 1 Providers**: Google Gemini, OpenAI, OpenRouter, CheaperInference.com (and local FastEmbed for embeddings).
* **Excluded Providers**: Anthropic, Groq, xAI, Mistral are strictly deferred to Phase 2.
* **Phase 1 Languages**: English (`en`), Hindi (`hi`), Arabic (`ar`). Urdu (`ur`) is strictly excluded from Phase 1 UI, mappings, and tests.
* **Zero Runtime Interruption**: Existing conversation sessions, WebSocket streams, and background ingestions must maintain operational stability.

### 2. Core Architectural Principles
* **Separation of Concerns**: Model capability configuration (LLM, STT, TTS, Embeddings) is strictly decoupled from vendor account credentials.
* **Atomic Versioning**: Configuration updates increment a monotonically increasing integer (`config_version`).
* **Turn-Boundary Worker Sync**: Live voice workers reload AI pipelines only at speech-turn boundaries, never mid-utterance.
* **Safe Fallback & Rollback**: Any pipeline reload failure triggers an immediate automatic rollback to the Last-Known-Good (LKG) operational configuration.
* **Blue-Green Vector Migration**: Qdrant collections are versioned per embedding model; the active collection pointer is updated only upon 100% indexing success.

---

## System Architecture Diagram

```mermaid
flowchart TD
    subgraph Frontend["Next.js 14 Frontend"]
        UI["Unified Settings UI\n(/settings)"]
        Forms["Capability Panels\n(LLM | STT | TTS | Embeddings)"]
        Tester["Connection & Latency Tester"]
    end

    subgraph FastAPI["FastAPI Backend (Port 8000)"]
        API["/api/settings & /api/models Routes"]
        Registry["Provider Registry\n(Capability & Model Catalog)"]
        Precedence["Configuration Precedence Engine\n(Request > DB > .env > Defaults)"]
        Discovery["Dynamic Model Discovery & Health Tester"]
        DB[(SQLite app.db\nsystem_settings)]
        SyncMgr["Worker Sync Manager\n(Atomic Versioning)"]
    end

    subgraph State["Disk & Persistence State"]
        ConfigFile[".config_version.json\n(Monotonic Counter)"]
        StatusFile[".worker_status.json\n(Health & Acknowledgement)"]
        DocsDir["data/knowledge_base/\n(Original Documents)"]
    end

    subgraph Workers["Independent Execution Subsystems"]
        LangGraph["LangGraph Orchestrator\n(Chat & Tool Execution)"]
        LiveKitWorker["LiveKit Voice Worker Process\n(livekit_worker.py)"]
        AudioPipeline["Audio Pipeline\n(STT -> LLM -> TTS)"]
        Qdrant[("Qdrant Vector DB\n(384d / 768d / 1536d Collections)")]
    end

    UI -->|"GET/PUT /api/settings"| API
    UI -->|"POST /api/models/test"| API
    API --> Registry
    API --> Precedence
    Precedence --> DB
    API --> Discovery
    API --> SyncMgr
    SyncMgr -->|"Atomic Write"| ConfigFile

    ConfigFile -.->|"Turn-Boundary Polling"| LiveKitWorker
    LiveKitWorker -->|"Health Ack"| StatusFile
    LiveKitWorker --> AudioPipeline
    AudioPipeline --> Registry

    Precedence --> LangGraph
    LangGraph --> Qdrant
    DocsDir -.->|"Blue-Green Reindex"| Qdrant
```

---

## Implementation Sequence: The Seven Bricks

```mermaid
flowchart LR
    B1["Brick 1\nProvider Registry"] --> B2["Brick 2\nConfig Precedence"]
    B2 --> B3["Brick 3\nDiscovery & Testing"]
    B3 --> B4["Brick 4\nUnified UI"]
    B2 --> B5["Brick 5\nSmart Auto Router"]
    B2 --> B6["Brick 6\nWorker Sync"]
    B1 --> B7["Brick 7\nEmbedding Migration"]
    B6 --> Ready["Unified System Operational"]
    B4 --> Ready
    B5 --> Ready
    B7 --> Ready
```

---

### Brick 1: Provider Registry & Capability Model
* **Goal**: Establish a single source of truth for all provider capabilities, adapter mappings, and capability boundaries.
* **Core Module**: `app/core/registry.py` and `frontend/src/types/registry.ts`.
* **Key Design**:
  * Decouple capability (`LLM`, `STT`, `TTS`, `EMBEDDING`) from provider (`gemini`, `openai`, `openrouter`, `cheaper_inference`, `fastembed`).
  * Implement five discrete validation states:
    1. `provider_supported`: Provider is registered in system catalog.
    2. `adapter_supported`: Code adapter exists for this capability.
    3. `model_supported`: Specific model is cataloged or dynamically discovered.
    4. `is_configured`: Required credentials and URLs are present.
    5. `runtime_tested`: Health check verification succeeded within TTL.
* **Evidence Baseline**:
  * OpenRouter has `adapter_supported=False` for STT and TTS (`VERIFIED IN SOURCE`).
  * CheaperInference has `streaming_supported=False` for TTS (`VERIFIED IN SOURCE`).

---

### Brick 2: Configuration Storage & Precedence Engine
* **Goal**: Resolve configuration ambiguity, fix hardcoded precedence bugs, and support atomic persistence.
* **Core Module**: `app/core/config_store.py` and refactored `app/config.py`.
* **Precedence Hierarchy**:
  1. `Per-Request Override` (WebSocket query param or HTTP header).
  2. `Database Override` (`system_settings` table in SQLite `app.db`).
  3. `Environment Variable` (`.env` file).
  4. `Hardcoded Safe Default`.
* **Fix for Contradiction 6.6**:
  * In `app/config.py`, deprecate `effective_llm_provider` ternary logic. The provider is explicitly derived from `LLM_PROVIDER` in settings unless explicitly unset.
* **Credential Isolation**:
  * Base URLs, models, and temperature are saved in `system_settings` table.
  * API keys are masked on read (`sk-ant...****`). Updates only overwrite keys if an explicit non-masked value is submitted.

---

### Brick 3: Model Discovery & Health Testing System
* **Goal**: Enable dynamic catalog discovery and safe credential verification without mutating application state.
* **Core Module**: `app/api/models.py` and `app/core/health_checker.py`.
* **Discovery Specifications**:
  * `gemini`: Calls Google `models.list()`.
  * `openai`: Calls `/v1/models` using configured base URL.
  * `openrouter`: Calls `https://openrouter.ai/api/v1/models` with 1-hour cache.
  * `cheaper_inference`: Uses verified curated static fallback catalog due to undocumented `/v1/models` behavior.
* **Connection Testing Protocol**:
  * Dedicated endpoint `POST /api/models/test`.
  * LLM: Executes a 1-token test prompt (`"ping"`, max_tokens=1).
  * STT: Transcribes a static 0.5s silent WAV buffer.
  * TTS: Synthesizes a 1-word audio string (`"test"`).
  * Embeddings: Generates vector for `"test"`.
  * Measures round-trip latency and validates credential permissions.

---

### Brick 4: Unified Settings UI
* **Goal**: Replace the fractured settings tabs with an intuitive, capability-centric management console.
* **Core Module**: `frontend/src/app/settings/page.tsx` and modular components in `frontend/src/components/settings/`.
* **Layout Structure**:
  * `SettingsHeader`: Save Status, Current Config Version, Active Preset Selector, Export/Import.
  * `GlobalCredentialsSection`: Master API keys for Gemini, OpenAI, OpenRouter, CheaperInference.
  * `CapabilityCards`: Four distinct cards for **LLM Reasoning**, **Speech-to-Text**, **Text-to-Speech**, and **Embeddings**.
  * `WorkerStatusBanner`: LiveKit worker sync indicator displaying connected status, active version, and turn status.
* **UX Safety Controls**:
  * Disabling incompatible models dynamically based on registry capabilities.
  * Explicit warnings when selecting non-streaming TTS for voice agent.
  * Embedding change triggers modal warning about vector re-indexing.

---

### Brick 5: Smart Auto Router
* **Goal**: Intelligent fallback routing and cost/latency optimization across verified providers.
* **Core Module**: `app/core/router.py`.
* **Routing Modes**:
  1. `Direct`: Always routes to the explicitly configured primary provider.
  2. `Fallback`: Routes to primary; upon network timeout (>= 5000ms) or 5xx/429 status, cascades to secondary provider.
  3. `Cost-Optimized`: Selects lowest-cost verified model according to `app/core/pricing.py`.
  4. `Latency-Optimized`: Selects lowest-latency verified model from recent health checks.
* **Safety Invariant**:
  * Fallback models must match input context window and output requirements.
  * The router logs all failovers to `api_usage_records` with `is_fallback=True`.

---

### Brick 6: Worker & Pipeline Synchronization
* **Goal**: Propagate configuration changes from FastAPI to the separate LiveKit voice process safely without audio dropouts.
* **Core Module**: `app/core/config_sync.py` and `app/worker/sync_handler.py`.
* **Mechanism**:
  * **Signaling**: FastAPI increments `config_version` in `.config_version.json` via atomic rename.
  * **Worker Interception**: In `livekit_worker.py`, the turn loop checks version between assistant speech turns.
  * **Safe Reload**:
    1. Instantiates candidate adapters (`candidate_stt`, `candidate_llm`, `candidate_tts`).
    2. Runs lightweight dry-run check.
    3. If valid, hot-swaps active references in `VoiceRagAssistant`.
    4. Writes acknowledgment to `.worker_status.json`.
    5. If instantiation fails, preserves existing adapters and writes error to `.worker_status.json`.

---

### Brick 7: Embedding Migration & Multi-Vector Strategy
* **Goal**: Allow migration between embedding models (FastEmbed 384d, Gemini 768d, OpenAI 1536d) without vector index corruption.
* **Core Module**: `app/core/migration.py` and `app/core/qdrant_client.py`.
* **Blue-Green Collection Architecture**:
  * Collections are named by model and dimension: `documents_bge_small_384`, `documents_gemini_text_004_768`, `documents_openai_3_small_1536`.
  * An alias `documents_active` points to the currently serving collection.
  * Re-indexing pipeline reads original stored documents from `data/knowledge_base/`, computes new embeddings, populates candidate collection, verifies count, and atomically switches the `documents_active` alias.
  * Zero downtime; retrieval queries continue using old collection until switch is complete.

---

## Success Criteria & Sign-Off Checklist
* [x] Complete alignment with existing repository file paths and runtime behavior.
* [x] No application source code modified during planning phase.
* [x] All 7 implementation bricks thoroughly architected with backward compatibility.
* [x] Discrepancies and audit contradictions resolved with empirical source code evidence.
* [x] Subsystem rollback strategies fully documented.

---
**Status**: `BLUEPRINT READY FOR OWNER REVIEW`
