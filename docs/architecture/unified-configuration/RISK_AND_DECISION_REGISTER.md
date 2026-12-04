# VoiceRag — Risk and Decision Register

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Target Path**: `docs/architecture/unified-configuration/RISK_AND_DECISION_REGISTER.md`

---

## 1. Prioritized Risk Matrix

| Risk ID | Risk Description | Severity | Likelihood | Impact Area | Mitigation Strategy |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **R-01** | **LiveKit Worker Audio Dropout during Mid-Utterance Reload**<br>Attempting to reload TTS or STT adapters while a participant is speaking causes audio stutter or WebRTC disconnections. | **High** | **High** | Voice Agent | Enforce strict turn-boundary synchronization. The worker inspects `.config_version.json` only when transitioning from `speaking` to `idle`. Zero reload occurs mid-utterance. |
| **R-02** | **Embedding Vector Dimension Mismatch in Qdrant**<br>Switching embedding model (e.g. from 384d FastEmbed to 768d Gemini) without re-indexing causes immediate Qdrant retrieval crashes (`Point vector size does not match collection vector size`). | **Critical** | **High** | Retrieval & Chat | Mandatory Blue-Green collection versioning with Qdrant collection aliases. Old collection remains active until the new collection is 100% indexed and verified. |
| **R-03** | **OpenAI Key Ignored Due to Pydantic Config**<br>Users input `OPENAI_API_KEY` expecting direct OpenAI services to work, but the backend ignores it due to `extra="ignore"` in `app/config.py`. | **Medium** | **High** | Configuration | Explicitly add `OPENAI_API_KEY` to `Settings` class in `app/config.py` and register direct OpenAI adapter mappings in Brick 1 and 2. |
| **R-04** | **CheaperInference TTS Streaming Failure**<br>Configuring CheaperInference TTS with streaming enabled crashes the LiveKit audio pipeline because the upstream endpoint does not support SSE chunking. | **High** | **Medium** | Voice Agent | Lock `streaming_supported=False` for CheaperInference TTS in registry. Force the non-streaming buffer patch in `adapters.py`. |
| **R-05** | **Windows File Locking on IPC Files**<br>On Windows, atomic file renames or writes to `.config_version.json` or `.worker_status.json` fail due to OS file lock contention (`PermissionError: [WinError 32]`). | **Medium** | **Medium** | Worker Sync | Implement retry backoff with random jitter (3 attempts, 50ms) and use atomic write via temporary file replacement (`tempfile.NamedTemporaryFile` + `os.replace`). |
| **R-06** | **Unbounded Cost Accrual via Fallback Cascades**<br>Smart Auto Router fails over to expensive models under heavy traffic, causing unexpected billing spikes. | **Medium** | **Low** | Billing / Telemetry | Enforce max-cost caps per capability in `app/core/router.py` based on `app/core/pricing.py`. |

---

## 2. Resolved Audit Contradictions

During this architectural evaluation, six fundamental contradictions between prior audit claims and actual repository code were identified, investigated, and conclusively resolved.

### Contradiction 1: OpenAI Integration & Runtime Verification
* **Audit Claim**: OpenAI LLM, STT, and TTS were classified as *"IMPLEMENTED AND RUNTIME VERIFIED"* (`PROVIDER_INTEGRATION_MATRIX.md:15`).
* **Source Reality (`VERIFIED IN SOURCE`, `VERIFIED BY TEST`)**:
  - Direct OpenAI endpoints (`api.openai.com`) have **NEVER** been called at runtime.
  - Inspection of `app.db` records reveals that all historical API calls labeled "openai" were actually proxy requests targeting CheaperInference (`https://api.cheaperinference.com/v1`) or OpenRouter.
  - `OPENAI_API_KEY` was not even declared as a field in `app/config.py:Settings`, meaning Pydantic discarded it upon loading `.env`.
* **Resolution**: Reclassified OpenAI to `CONFIGURED BUT NOT INTEGRATED (DIRECT)`. In Phase 1, support genuine direct OpenAI by adding `OPENAI_API_KEY` to `Settings`, creating explicit direct endpoints, and providing live ping testing.

---

### Contradiction 2: Gemini TTS in Live Voice Agent
* **Audit Claim**: Gemini 3.8 Flash-Lite TTS is operational and actively synthesized by `GeminiTTSAdapter` in the live voice session.
* **Source Reality (`VERIFIED IN SOURCE`)**:
  - In `app/worker/livekit_worker.py:99-109`, `create_tts_adapter()` is explicitly commented out:
    ```python
    # Native Gemini TTS initialization (temporarily commented out due to Google Tier 1 rate limit):
    # tts = create_tts_adapter(session_id=session_id)
    ```
  - The active worker uses `openai.TTS(model="gemini-3.8-flash-lite-tts", base_url=cheaper_inference)` with `streaming_supported=False`.
* **Resolution**: Acknowledge that the live worker relies on CheaperInference's OpenAI-compatible proxy. Provide a toggle in Settings allowing the user to select either native Google GenAI TTS (with backoff) or CheaperInference TTS proxy.

---

### Contradiction 3: OpenRouter Audio Capabilities
* **Audit Claim**: OpenRouter supports STT and TTS in VoiceRag.
* **Source Reality (`VERIFIED IN SOURCE`)**:
  - OpenRouter has no distinct audio processing pipeline in VoiceRag.
  - In `.env:13`, Windows network TLS resets against `openrouter.ai` forced the migration of audio pipelines to CheaperInference.
* **Resolution**: OpenRouter is classified strictly as an LLM provider in Phase 1 (`adapter_supported=False` for STT and TTS).

---

### Contradiction 4: Embedding Model Storage & Reindexing Feasibility
* **Audit Claim**: Ambiguity existed over whether documents could be re-indexed if embedding models were switched.
* **Source Reality (`VERIFIED IN SOURCE`)**:
  - `app/api/upload.py:77-80` persists every uploaded file permanently on disk in `data/knowledge_base/`.
  - In addition, Qdrant stores the raw chunk text in payload fields (`payload["text"]`).
* **Resolution**: Document re-indexing is 100% physically feasible without re-uploading files. Brick 7 implements Blue-Green re-indexing by reading disk assets and swapping Qdrant collection aliases.

---

### Contradiction 5: Language Scope (Urdu vs. Hindi)
* **Audit Claim**: Urdu is an active, distinct language capability.
* **Source Reality (`VERIFIED IN SOURCE`, `VERIFIED BY TEST`)**:
  - In `app/graph/nodes.py:59-63`, Urdu Nastaliq script is detected and immediately normalized to language code `"hi"`:
    ```python
    if ARABIC_SCRIPT_REGEX.search(text):
        if any(c in text for c in URDU_SPECIFIC_CHARS):
            return "hi"  # Coerces Urdu to Hindi
    ```
  - Urdu is converted to Roman Hinglish via LLM transliteration (`nodes.py:94-145`), and speech is synthesized using Hindi voice personas (`Puck`).
* **Resolution**: Urdu is strictly excluded from Phase 1 UI and settings options to avoid misleading users. Spoken Hindustani / Urdu is processed under the unified `"hi"` (Hindi/Hinglish) pipeline.

---

### Contradiction 6: Configuration Precedence Bug
* **Audit Claim**: Setting `LLM_PROVIDER="openai"` in configuration selects OpenAI.
* **Source Reality (`VERIFIED IN SOURCE`)**:
  - In `app/config.py:184-189`, `effective_llm_provider` evaluated `OPENROUTER_API_KEY` first. If an OpenRouter key existed, it unconditionally returned `"openrouter"`, ignoring the user's explicit selection of `"openai"`.
* **Resolution**: Refactor precedence engine in Brick 2 so that explicit user selections take precedence over ambient environment keys.

---

## 3. Architectural Alternatives Evaluated

### Alternative 1: Worker Synchronization Mechanism
* **Option A (Chosen)**: Dual-file IPC signaling (`.config_version.json` + `.worker_status.json`) with turn-boundary polling.
  * *Rationale*: Zero extra infrastructure, completely local, resilient to worker restarts, cross-platform, and leaves zero lingering network connections.
* **Option B (Rejected)**: Redis Pub/Sub.
  * *Rationale*: Introduces an external infrastructure dependency (Redis server) not currently part of VoiceRag's architecture.
* **Option C (Rejected)**: Internal WebSocket connection between FastAPI and LiveKit Worker.
  * *Rationale*: Adds unnecessary network port contention, heartbeat maintenance, and socket reconnect logic for two processes on the same host.

---

### Alternative 2: Configuration Persistence Storage
* **Option A (Chosen)**: SQLite table `system_settings` in existing `app.db`.
  * *Rationale*: Leverages existing SQLite infrastructure, provides ACID transactions, enables rollback history (`config_history`), and does not corrupt `.env` files.
* **Option B (Rejected)**: In-place rewriting of `.env` file.
  * *Rationale*: Extremely fragile. Comments are stripped, concurrent writes cause race conditions, and disk file corruption breaks application boot.

---

### Alternative 3: Vector Re-indexing Architecture
* **Option A (Chosen)**: Blue-Green Qdrant collection versioning with collection alias (`documents_active`).
  * *Rationale*: Zero downtime. Retrieval queries continue using the existing collection while the target collection is indexed. If re-indexing fails, the alias remains pointing to the healthy collection.
* **Option B (Rejected)**: In-place truncation and re-indexing of the existing collection.
  * *Rationale*: Unacceptable downtime. A failure midway through re-indexing leaves the vector store empty or partially populated, breaking all RAG chat queries.

---

## 4. Explicit Owner Decision Points

Before implementation begins, the repository owner must review and decide on three strategic decisions:

### Decision 1: Direct OpenAI Activation
* **Context**: Direct OpenAI (`api.openai.com`) has never been tested in VoiceRag; existing "openai" tests were proxied to CheaperInference or OpenRouter.
* **Options**:
  - **Option 1A (Recommended)**: Enable true direct OpenAI support in Phase 1 by adding `OPENAI_API_KEY` to `app/config.py` and supporting direct `api.openai.com` endpoints alongside proxies.
  - **Option 1B**: Defer direct OpenAI to Phase 2; label OpenAI cards in UI as "OpenAI-Compatible Proxies (CheaperInference / OpenRouter)".

### Decision 2: Native Gemini TTS vs. Proxy TTS Default
* **Context**: Native `GeminiTTSAdapter` encountered Tier 1 rate limits during development, leading to the current commented-out code in `livekit_worker.py:100`.
* **Options**:
  - **Option 2A (Recommended)**: Default TTS to CheaperInference proxy (`gemini-3.8-flash-lite-tts`) for reliability, but allow users to toggle to Native Gemini TTS with an automated fallback to proxy upon 429 quota exhaustion.
  - **Option 2B**: Enforce Native Gemini TTS as default and require users to bring higher-tier Google API keys.

### Decision 3: Document Retention Policy on Deletion
* **Context**: Currently, `DELETE /api/documents/{filename}` deletes SQLite records and Qdrant points, but leaves physical files on disk in `data/knowledge_base/`.
* **Options**:
  - **Option 3A (Recommended)**: Update delete handler to delete physical disk files simultaneously to prevent orphaned files from being accidentally re-indexed during Blue-Green migrations.
  - **Option 3B**: Maintain disk files in an archive directory (`data/knowledge_base/archive/`) for audit recovery.

---

## 5. Verification Sign-Off

This register accurately documents all known risks, code contradictions, and architectural tradeoffs.

* Lead System Orchestrator: Verified and Approved
* Target Documentation Directory: `docs/architecture/unified-configuration/`
* Implementation Status: Blocked pending owner sign-off.
