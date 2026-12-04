# VoiceRag — Unified AI Configuration File Change Matrix

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Target Path**: `docs/architecture/unified-configuration/FILE_CHANGE_MATRIX.md`

---

## 1. Overview of Codebase Modifications

The Unified AI Provider Configuration architecture requires targeted additions and modifications across the backend (`app/`), worker (`app/worker/`), and frontend (`frontend/src/`).

### Modification Summary
* **New Backend Files**: 6 modules (`app/core/registry.py`, `app/core/config_store.py`, `app/core/config_sync.py`, `app/core/router.py`, `app/core/health_checker.py`, `app/api/models.py`)
* **Modified Backend Files**: 8 modules (`app/config.py`, `app/api/settings.py`, `app/api/chat.py`, `app/graph/nodes.py`, `app/core/database.py`, `app/core/qdrant_client.py`, `app/api/upload.py`, `start_dev.py`)
* **New Worker Files**: 1 module (`app/worker/sync_handler.py`)
* **Modified Worker Files**: 2 modules (`app/worker/livekit_worker.py`, `app/worker/adapters.py`)
* **New Frontend Files**: 7 components/types (`frontend/src/types/registry.ts`, `frontend/src/components/settings/CapabilityCard.tsx`, `frontend/src/components/settings/ModelSelector.tsx`, `frontend/src/components/settings/CredentialField.tsx`, `frontend/src/components/settings/HealthTester.tsx`, `frontend/src/components/settings/SyncStatusBadge.tsx`, `frontend/src/components/settings/VectorMigrationModal.tsx`)
* **Modified Frontend Files**: 2 files (`frontend/src/app/settings/page.tsx`, `frontend/src/types/settings.ts`)

---

## 2. New Modules to Create

| File Path | Brick | Responsibility | Dependencies | Risk Level |
| :--- | :---: | :--- | :--- | :---: |
| `app/core/registry.py` | 1 | Single source of truth for providers, models, capabilities, languages, and adapter mappings. | None | Low |
| `app/core/config_store.py` | 2 | Typed SQLite configuration persistence, schema migrations, and cache invalidation. | `app/core/database.py`, `app/core/registry.py` | Medium |
| `app/core/health_checker.py` | 3 | Non-mutating connection tests, latency measurement, and health check validation. | `app/core/registry.py` | Low |
| `app/api/models.py` | 3 | Endpoints for dynamic model listing (`/api/models`) and live connection testing (`/api/models/test`). | `app/core/registry.py`, `app/core/health_checker.py` | Low |
| `app/core/router.py` | 5 | Smart Auto Router logic: fallback cascades, cost-optimal routing, and latency routing. | `app/core/registry.py`, `app/core/pricing.py` | Medium |
| `app/core/config_sync.py` | 6 | Atomic IPC signaling via `.config_version.json` and worker status tracking via `.worker_status.json`. | None (stdlib `json`, `os`, `tempfile`) | Low |
| `app/worker/sync_handler.py` | 6 | Worker turn-boundary configuration polling, candidate adapter dry-run instantiation, and LKG rollback. | `app/worker/adapters.py`, `app/core/config_sync.py` | High |
| `app/core/migration.py` | 7 | Blue-Green Qdrant collection migration, document re-embedding from disk, and alias hot-swapping. | `app/core/qdrant_client.py` | High |
| `frontend/src/types/registry.ts` | 1 | TypeScript interfaces for capabilities, providers, models, routing modes, and test payloads. | None | Low |
| `frontend/src/components/settings/CapabilityCard.tsx` | 4 | Encapsulated UI card for individual capabilities (LLM, STT, TTS, Embeddings) with provider/model selection. | `frontend/src/types/registry.ts` | Low |
| `frontend/src/components/settings/ModelSelector.tsx` | 4 | Combobox supporting dynamic model discovery, custom model entry, and capability tagging. | None | Low |
| `frontend/src/components/settings/CredentialField.tsx` | 4 | Secure masked credential input with override toggles and source badges (ENV / DB). | None | Low |
| `frontend/src/components/settings/HealthTester.tsx` | 4 | In-card button triggering live capability ping with latency badge (green/yellow/red). | `frontend/src/types/registry.ts` | Low |
| `frontend/src/components/settings/SyncStatusBadge.tsx` | 4 | Header widget showing live voice worker sync state, active config version, and ACK timestamps. | None | Low |
| `frontend/src/components/settings/VectorMigrationModal.tsx` | 4, 7 | Step-by-step confirmation and progress modal for triggering vector re-indexing. | None | Medium |

---

## 3. Existing Files to Modify

### Backend & Core
#### 1. `app/config.py`
* **Architectural Responsibility**: Global application settings and environment loader.
* **Modifications**:
  * Deprecate hardcoded `effective_llm_provider` logic (`lines 184-189`) which previously forced OpenRouter if an OpenRouter key was set.
  * Add configuration precedence helper `resolve_setting(key, request_override=None)`.
  * Add capability-specific settings models (`LLMConfig`, `STTConfig`, `TTSConfig`, `EmbeddingConfig`, `RouterConfig`).
  * Preserve backward compatibility for all existing properties (`llm_provider`, `llm_model`, etc.).
* **Risk**: High. Regression in global settings affects all backend modules.
* **Mitigation**: Comprehensive unit tests asserting exact backward compatibility for legacy properties.

#### 2. `app/api/settings.py`
* **Architectural Responsibility**: REST endpoints for settings retrieval and updates.
* **Modifications**:
  * Refactor `GET /api/settings` to return the new unified schema while transforming data to legacy keys for older frontend clients.
  * Update `POST /api/settings` to validate against `UnifiedSettingsUpdateRequest`.
  * Persist configuration to `system_settings` table via `app/core/config_store.py`.
  * Trigger `ConfigSyncManager.notify_update()` to signal worker processes.
  * Mask all sensitive API keys on response (`sk-ant...****`).
* **Risk**: Medium. Settings API must not drop existing settings or break frontend clients.
* **Mitigation**: Schema validation with Pydantic v2; contract testing.

#### 3. `app/core/database.py`
* **Architectural Responsibility**: SQLite database engine and schema management.
* **Modifications**:
  * Add `system_settings` table schema migration:
    ```sql
    CREATE TABLE IF NOT EXISTS system_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        category TEXT NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    ```
  * Add `config_history` table for tracking audit logs and previous configurations.
* **Risk**: Low. Safe `CREATE TABLE IF NOT EXISTS` migration.

#### 4. `app/api/chat.py` & `app/graph/nodes.py`
* **Architectural Responsibility**: LangGraph pipeline execution for conversational RAG.
* **Modifications**:
  * Modify LLM factory invocation in `nodes.py` to obtain model configuration via `app/core/router.py`.
  * Pass per-request overrides from WebSocket query parameters if supplied.
* **Risk**: Medium. Chat orchestration must maintain streaming response integrity.

#### 5. `app/core/qdrant_client.py` & `app/api/upload.py`
* **Architectural Responsibility**: Vector store management and document ingestion.
* **Modifications**:
  * Remove hardcoded `fastembed` 384d assumption from collection creation.
  * Support dynamic collection alias `documents_active`.
  * Allow `upload.py` to embed documents using currently active embedding model from configuration.
* **Risk**: High. Vector dimension mismatch can cause Qdrant runtime errors.
* **Mitigation**: Strict validation asserting vector dimensions match target collection.

---

### Worker Subsystem
#### 6. `app/worker/livekit_worker.py`
* **Architectural Responsibility**: Standalone LiveKit voice agent process.
* **Modifications**:
  * Integrate `WorkerSyncHandler` into the `VoiceRagAssistant` session lifecycle.
  * Check `.config_version.json` at the conclusion of each assistant speech turn.
  * On version mismatch, execute atomic adapter hot-swap.
  * On success, publish heartbeat and acknowledgment to `.worker_status.json`.
  * On failure, retain existing adapters, log warning, and report error status without crashing the process.
* **Risk**: High. Worker instability can terminate live voice calls.
* **Mitigation**: Turn-boundary reload only; strict dry-run verification before swapping active references.

#### 7. `app/worker/adapters.py`
* **Architectural Responsibility**: Audio and LLM adapters for LiveKit pipeline.
* **Modifications**:
  * Refactor `GeminiTTSAdapter` to support rate-limit backoff and dynamic voice selection for English, Hindi, and Arabic.
  * Formalize `CheaperInferenceTTSAdapter` as a distinct class instead of an ad-hoc monkey-patched `openai.TTS` instance.
  * Expose explicit `streaming_supported` property on all adapter instances.
* **Risk**: Medium. Audio stream formatting must conform to LiveKit byte chunk contracts.

---

### Frontend Subsystem
#### 8. `frontend/src/app/settings/page.tsx`
* **Architectural Responsibility**: Frontend Settings view.
* **Modifications**:
  * Replace the three fractured tabs (`General`, `Voice & Audio`, `Providers`) with the unified capability architecture.
  * Integrate `CapabilityCard` components for LLM, STT, TTS, and Embeddings.
  * Add live worker sync indicator and version tracking.
  * Integrate in-place connection testing with latency display.
* **Risk**: Medium. User experience regressions.
* **Mitigation**: Component-driven architecture with fallback to legacy tab layout if unified mode is disabled by feature flag.

#### 9. `frontend/src/types/settings.ts`
* **Architectural Responsibility**: Frontend TypeScript definitions.
* **Modifications**:
  * Extend types to support `UnifiedSettings`, `CapabilityConfig`, `ProviderCapabilities`, and `ModelMetadata`.
* **Risk**: Low. TypeScript compile-time verification prevents runtime type mismatches.

---

## 4. Modification Dependency Graph

```mermaid
flowchart TD
    %% Brick 1
    R1["app/core/registry.py"] --> R2["frontend/src/types/registry.ts"]
    
    %% Brick 2
    R1 --> CS["app/core/config_store.py"]
    DB["app/core/database.py"] --> CS
    CS --> CFG["app/config.py"]
    CFG --> API_SET["app/api/settings.py"]
    
    %% Brick 3
    R1 --> HC["app/core/health_checker.py"]
    HC --> API_MOD["app/api/models.py"]
    
    %% Brick 5
    R1 --> RTR["app/core/router.py"]
    CFG --> RTR
    RTR --> NODES["app/graph/nodes.py"]
    
    %% Brick 6
    CFG --> SYNC["app/core/config_sync.py"]
    SYNC --> W_SYNC["app/worker/sync_handler.py"]
    W_SYNC --> LK_W["app/worker/livekit_worker.py"]
    
    %% Brick 7
    R1 --> MIG["app/core/migration.py"]
    MIG --> QDR["app/core/qdrant_client.py"]
    
    %% Brick 4
    API_SET --> UI_PAGE["frontend/src/app/settings/page.tsx"]
    API_MOD --> UI_PAGE
    R2 --> UI_PAGE
```

---

## 5. Rollback & Safety Checklist per File
* Every file modification must maintain full backward compatibility for existing callers.
* All configuration reading operations must gracefully fall back to `.env` values if database records are absent.
* No existing database rows in `conversations`, `messages`, or `api_usage_records` may be altered or dropped.
* Git checkpoints must be tagged prior to beginning any modifications.
