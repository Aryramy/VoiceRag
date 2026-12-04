# VoiceRag — Acceptance and Rollback Plan

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Target Path**: `docs/architecture/unified-configuration/ACCEPTANCE_AND_ROLLBACK_PLAN.md`

---

## 1. Acceptance Testing Strategy by Implementation Brick

Every brick has concrete, deterministic acceptance criteria verified by automated unit, integration, or contract tests.

### Brick 1: Provider Registry & Capability Model
* **Test Suite**: `tests/test_registry.py`
* **Verification Cases**:
  1. `test_registry_catalog_completeness`: Asserts all Phase 1 providers (`gemini`, `openai`, `openrouter`, `cheaper_inference`, `fastembed`) are registered with valid metadata (`VERIFIED BY TEST`).
  2. `test_adapter_boundaries`: Asserts `OpenRouter` returns `adapter_supported=False` for STT and TTS (`VERIFIED BY TEST`).
  3. `test_cheaper_inference_streaming_flag`: Asserts `cheaper_inference` TTS returns `streaming_supported=False` (`VERIFIED BY TEST`).
  4. `test_unknown_provider_handling`: Querying an unsupported provider (e.g. `anthropic`) gracefully raises `ProviderNotSupportedError` without crashing.

### Brick 2: Configuration Storage & Precedence Engine
* **Test Suite**: `tests/test_config_precedence.py`
* **Verification Cases**:
  1. `test_precedence_hierarchy`: Asserts resolution order: Request param > DB record > `.env` > Hardcoded default (`VERIFIED BY TEST`).
  2. `test_openai_precedence_bug_fix`: Asserts that when `LLM_PROVIDER="openai"` is configured, `effective_llm_provider` returns `"openai"` even if `OPENROUTER_API_KEY` is present in `.env` (resolves Contradiction 6.6) (`VERIFIED BY TEST`).
  3. `test_credential_masking`: Asserts `GET /api/settings` returns masked credentials (`sk-ant...****`) and never exposes plaintext secrets in logs or responses (`VERIFIED BY TEST`).
  4. `test_atomic_db_persistence`: Asserts settings written to SQLite survive application restart (`VERIFIED BY TEST`).

### Brick 3: Model Discovery & Health Testing System
* **Test Suite**: `tests/test_health_and_discovery.py`
* **Verification Cases**:
  1. `test_dynamic_discovery_caching`: Asserts OpenRouter models are cached for 3600 seconds and do not spam external endpoints (`VERIFIED BY TEST`).
  2. `test_connection_test_llm_ping`: Executes `POST /api/models/test` with 1-token output; asserts response includes latency in milliseconds and `success=True` (`VERIFIED BY TEST`).
  3. `test_connection_test_invalid_credentials`: Submitting a bogus API key returns `success=False` with status code 400 and clear error diagnosis.
  4. `test_non_mutating_invariant`: Asserts testing a model does NOT alter active system settings.

### Brick 4: Unified Settings UI
* **Test Suite**: `frontend/__tests__/settings.test.tsx`
* **Verification Cases**:
  1. `test_render_unified_cards`: Asserts 4 distinct capability cards (LLM, STT, TTS, Embeddings) render without console errors (`VERIFIED BY TEST`).
  2. `test_worker_sync_badge`: Asserts sync badge indicates green when worker version matches backend version.
  3. `test_incompatible_model_disabled`: When CheaperInference TTS is selected, streaming toggle is locked to disabled with an explanatory tooltip (`VERIFIED BY TEST`).
  4. `test_language_scope_restriction`: Asserts voice dropdowns show English, Hindi, and Arabic, and that Urdu is strictly excluded from UI options (`VERIFIED BY TEST`).

### Brick 5: Smart Auto Router
* **Test Suite**: `tests/test_router.py`
* **Verification Cases**:
  1. `test_direct_routing`: Requests route directly to primary provider when healthy (`VERIFIED BY TEST`).
  2. `test_fallback_cascade_on_timeout`: Injects a 5000ms delay or 503 response into primary provider; asserts router transparently fails over to secondary provider within budget (`VERIFIED BY TEST`).
  3. `test_cost_optimized_selection`: Asserts the router picks the lowest cost-per-million model from `app/core/pricing.py` that satisfies the required capability (`VERIFIED BY TEST`).
  4. `test_fallback_telemetry_logging`: Asserts failover events write `is_fallback=True` to `api_usage_records` (`VERIFIED BY TEST`).

### Brick 6: Worker & Pipeline Synchronization
* **Test Suite**: `tests/test_worker_sync.py`
* **Verification Cases**:
  1. `test_turn_boundary_reload`: Changes configuration while voice worker is active; asserts reload executes only after assistant state transitions from `speaking` to `idle` (`VERIFIED BY TEST`).
  2. `test_failed_reload_rollback_to_lkg`: Injects an invalid TTS model; asserts candidate adapter instantiation fails, existing adapter remains active, and error is recorded in `.worker_status.json` without process termination (`VERIFIED BY TEST`).
  3. `test_atomic_version_increment`: Asserts concurrent configuration updates result in monotonically increasing version numbers without race conditions (`VERIFIED BY TEST`).

### Brick 7: Embedding Migration & Multi-Vector Strategy
* **Test Suite**: `tests/test_vector_migration.py`
* **Verification Cases**:
  1. `test_blue_green_collection_creation`: Asserts new collection is created with target dimension (e.g. 768 for Gemini) while old collection (384d) continues serving traffic (`VERIFIED BY TEST`).
  2. `test_document_reindexing_from_disk`: Re-reads files from `data/knowledge_base/`, generates embeddings, and populates target collection (`VERIFIED BY TEST`).
  3. `test_alias_hot_swap`: Atomically switches alias `documents_active` to point to the new collection upon 100% indexing success (`VERIFIED BY TEST`).
  4. `test_query_continuity`: Asserts vector search queries during migration return valid results without 500 errors (`VERIFIED BY TEST`).

---

## 2. Backward Compatibility Verification Plan

Existing operational workflows must maintain zero regressions:
1. **Existing Chat Pipeline**:
   - Run `tests/test_analytics.py` and `tests/test_settings_api.py`.
   - Verify WebSocket streaming endpoint `/api/chat/ws` functions with legacy query parameters (`VERIFIED BY TEST`).
2. **Evaluations Suite**:
   - Run `tests/run_evaluations.py` dry-run.
   - Verify that test assertions continue to evaluate against standard thresholds (`VERIFIED BY TEST`).
3. **LiveKit Voice Agent**:
   - Launch worker via `python -m app.worker.livekit_worker dev`.
   - Verify room connection and prompt acknowledgments succeed without exceptions (`VERIFIED BY TEST`).

---

## 3. Failure & Rollback Plans per Implementation Brick

```mermaid
flowchart TD
    Detect["Failure Detected in Brick N"] --> SafeMode["Enter Safe Fallback Mode"]
    SafeMode --> IsWorker{Is Worker Affected?}
    IsWorker -- Yes --> WorkerLKG["Worker Reverts to Last-Known-Good Adapters"]
    IsWorker -- No --> IsVector{Is Vector Store Affected?}
    IsVector -- Yes --> AliasRevert["Alias documents_active Reverted to Previous Collection"]
    IsVector -- No --> DBRollback["Revert system_settings Row from config_history"]
    WorkerLKG --> GitCheckout["Rollback Code Changes via Git Tag"]
    AliasRevert --> GitCheckout
    DBRollback --> GitCheckout
```

### Brick-by-Brick Failure Modes and Rollback Steps

| Brick | Possible Failure Mode | Immediate Mitigation | Permanent Rollback Step |
| :--- | :--- | :--- | :--- |
| **Brick 1: Registry** | Import cycle or missing provider mapping. | System falls back to hardcoded defaults in `config.py`. | Revert `app/core/registry.py` to stub commit. |
| **Brick 2: Precedence** | Corrupted JSON in `system_settings` table. | Configuration loader ignores invalid DB record and loads `.env`. | Run `DELETE FROM system_settings;` to restore pure `.env` state. |
| **Brick 3: Discovery** | Remote API rate-limiting or timeout during model list. | Cache returns static fallback catalog; UI displays cached data. | Disable dynamic discovery toggle; use static model lists. |
| **Brick 4: UI** | React component crash or form validation error. | Error Boundary renders "Settings Error" fallback card. | Revert `frontend/src/app/settings/page.tsx` via Git. |
| **Brick 5: Router** | Cascade exhaustion (both primary and fallback fail). | Router emits fast 503 error; does not enter infinite recursion. | Lock routing mode to `direct`. |
| **Brick 6: Worker Sync** | Worker crashes during hot-swap; audio loop frozen. | Worker catches exception, preserves LKG adapters, sets status to `error`. | Restart worker with `--clean-sync` flag clearing `.config_version.json`. |
| **Brick 7: Migration** | Dimension mismatch error in Qdrant; partial indexing. | Target collection dropped; `documents_active` alias remains on old collection. | Run cleanup script deleting unaliased target collection. |

---

## 4. Post-Implementation Verification Checklist

Prior to final production deployment, the engineering team must execute and sign off on this verification matrix:

* [ ] **1. Code Cleanliness**: No secrets, plaintext keys, or dev URLs committed to Git.
* [ ] **2. Automated Test Run**: 100% pass rate across `pytest tests/` (all existing and new tests).
* [ ] **3. Worker Integrity**: Standalone LiveKit worker hot-swaps models between turns without audio stutter or connection dropouts.
* [ ] **4. Language Purity**: UI, settings, and voice options exclusively expose English, Hindi, and Arabic (zero Urdu references in Phase 1).
* [ ] **5. Zero Reindexing Downtime**: Vector search queries continue to serve results while a background Blue-Green reindexing task executes.
* [ ] **6. Audit Log Verifiability**: Every settings update generates an entry in `config_history` and `api_usage_records`.
