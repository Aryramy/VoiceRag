# VoiceRag — Unified AI Provider Configuration Design Proposal

**Document:** DELIVERABLE 5 — `UNIFIED_CONFIGURATION_DESIGN.md`  
**Audit Date:** November 18, 2026  
**Auditor Roles:** Senior Software Architect, AI Infrastructure Specialist, Independent QA Auditor  
**Repository Path:** `C:\Users\arehman\Desktop\AI Projects\VoiceRag`  
**Scope:** Architectural design proposal for a unified, capability-aware AI provider configuration system, dynamic model discovery, centralized credential reuse, Smart Auto Router coexistence, embedding migration protection, and backward compatibility strategy.

> [!IMPORTANT]
> **Notice**: This document is a **design proposal only**. In accordance with non-negotiable audit rules, no application code, database schemas, or configuration files have been altered.

---

## 1. High-Level Proposed Architecture

The proposed design transforms VoiceRag's existing fragmented 9-tab settings into a **centralized, capability-aware architecture**. It introduces:
1. A **Centralized Provider & Capability Registry** on the backend.
2. A **Dynamic Model Discovery Engine** querying upstream provider `/v1/models` catalogs with a 1-hour in-memory cache.
3. A **Shared Credential Store** enabling one API key to power LLM, STT, and TTS without manual re-entry.
4. An **Embedding Migration Guard** preventing vector dimension mismatches ($384 \neq 768 \neq 1536$).
5. A **LiveKit Worker Hot-Reload Signal** ensuring voice sessions pick up configuration changes without manual terminal restarts.

```mermaid
graph TD
    subgraph "Frontend Layer (src/app/settings/page.tsx)"
        UnifiedUI["Unified Settings Console<br/>(Single-Page Grid)"]
        LLMCard["1. LLM Orchestration Card"]
        STTCard["2. Speech-to-Text Card"]
        TTSCard["3. Text-to-Speech Card"]
        EmbedCard["4. Vector Embeddings Card"]
        SharedCreds["Global Credential Drawer<br/>(Shared Provider Keys)"]
        ConnTester["Live Connection Tester"]
    end

    subgraph "API & Registry Layer (FastAPI)"
        Registry["Capability-Aware Provider Registry<br/>(app/core/registry.py)"]
        DiscoveryAPI["Model Discovery API<br/>(/api/providers/{provider}/models)"]
        TestAPI["Connection Test API<br/>(/api/settings/test)"]
        SettingsAPI["Unified Settings API<br/>(/api/settings)"]
    end

    subgraph "Execution Engines"
        LangGraph["LangGraph Multi-Turn Engine<br/>(Manual vs Smart Auto Router)"]
        LiveKitWorker["LiveKit Agent Worker<br/>(Dynamic Signal Reload)"]
        QdrantStore["Qdrant Hybrid Store<br/>(Namespaced Collections: kb_{model}_{dim})"]
    end

    UnifiedUI --> LLMCard
    UnifiedUI --> STTCard
    UnifiedUI --> TTSCard
    UnifiedUI --> EmbedCard
    UnifiedUI --> SharedCreds
    UnifiedUI --> ConnTester

    LLMCard <--> DiscoveryAPI
    STTCard <--> DiscoveryAPI
    TTSCard <--> DiscoveryAPI
    EmbedCard <--> DiscoveryAPI
    ConnTester <--> TestAPI
    UnifiedUI <--> SettingsAPI

    SettingsAPI --> Registry
    SettingsAPI --> LiveKitWorker
    SettingsAPI --> QdrantStore
    LangGraph --> Registry
```

---

## 2. Recommended UI Structure

The new user interface will replace the 9-tab sidebar with **one centralized, responsive page** composed of 4 capability cards, a credential manager, and a diagnostic panel.

### 2.1 UI Layout Specification

```
+------------------------------------------------------------------------------------------------------------------------+
|  VoiceRag — Unified AI Provider Configuration                                               [Discard]  [Save Settings]  |
+------------------------------------------------------------------------------------------------------------------------+
|                                                                                                                        |
|  [SECTION 1: LLM ORCHESTRATION & REASONING]                                                                            |
|  +------------------------------------------------------------------------------------------------------------------+  |
|  | Routing Mode: (o) Manual Model Selection   ( ) Application Smart Auto Router   ( ) Native OpenRouter Auto        |  |
|  |                                                                                                                  |  |
|  | Provider: [ Google Gemini               v ]   Credentials: [ Key: ****************** (from Shared) ] [Test Conn] |  |
|  | Chat Model: [ gemini-3.1-flash-lite     v ]   (Dynamic from Google GenAI catalog)                                |  |
|  | Fast Model: [ gemini-3.1-flash-lite     v ]   (For query translation & entity extraction)                        |  |
|  | Custom Base URL: [ (Optional endpoint override)                                                               ] |  |
|  +------------------------------------------------------------------------------------------------------------------+  |
|                                                                                                                        |
|  [SECTION 2: SPEECH-TO-TEXT (STT)]                                                                                     |
|  +------------------------------------------------------------------------------------------------------------------+  |
|  | Provider: [ Google Gemini               v ]   Credentials: [ Shared Gemini Key Active               ] [Test Conn] |  |
|  | STT Model: [ gemini-3.5-transcribe-live v ]   (Multilingual auto-detect: EN, HI, AR)                              |  |
|  | Custom Endpoint / Fallback: [ https://openrouter.ai/api/v1                                                    ] |  |
|  +------------------------------------------------------------------------------------------------------------------+  |
|                                                                                                                        |
|  [SECTION 3: TEXT-TO-SPEECH (TTS)]                                                                                     |
|  +------------------------------------------------------------------------------------------------------------------+  |
|  | Provider: [ Google Gemini               v ]   Credentials: [ Shared Gemini Key Active               ] [Test Conn] |  |
|  | TTS Model: [ gemini-3.8-flash-lite-tts  v ]   Voice Mapping: EN: [Kore v]  HI: [Puck v]  AR: [Leda v]               |  |
|  | Streaming Mode: [ Direct SSE Stream   v ]   Non-Streaming Fallback: [ Enabled for CheaperInference             ] |  |
|  +------------------------------------------------------------------------------------------------------------------+  |
|                                                                                                                        |
|  [SECTION 4: VECTOR EMBEDDINGS & RAG RETRIEVAL]                                                                        |
|  +------------------------------------------------------------------------------------------------------------------+  |
|  | Active Embedding Model: [ BAAI/bge-small-en-v1.5 (Local FastEmbed, 384 dimensions)                             v ] |  |
|  | Collection Status: [ enterprise_kb_bge_384 (1,240 chunks indexed) - HEALTHY                                    ] |  |
|  | Score Threshold: [ 0.30 ] (Strict hallucination prevention abstention cutoff)                                     |  |
|  |                                                                                                                  |  |
|  | [!] Change Embedding Model (Requires Collection Reindexing):                                                     |  |
|  |     Target Model: [ text-embedding-3-small (OpenAI, 1536 dim) v ]  [Trigger Safe Reindex & Migration]             |  |
|  +------------------------------------------------------------------------------------------------------------------+  |
|                                                                                                                        |
|  [SECTION 5: SHARED CREDENTIAL VAULT]                                                                                 |
|  +------------------------------------------------------------------------------------------------------------------+  |
|  | Google Gemini Key:    [ AIzaSyD...94ea              ] [Reveal] [Powering: LLM, STT, TTS]           [Status: Valid] |  |
|  | OpenAI API Key:       [ sk-proj-...0182             ] [Reveal] [Powering: Backup LLM, Backup STT]   [Status: Valid] |  |
|  | OpenRouter API Key:   [ sk-or-v1...5a9b             ] [Reveal] [Powering: Secondary LLM Tier]       [Status: Valid] |  |
|  | CheaperInference Key: [ ci-live...8831              ] [Reveal] [Powering: Tertiary Cascade]         [Status: Valid] |  |
|  | LiveKit Secret:       [ ********************        ] [Reveal] [WebRTC Signaling Server]            [Status: Valid] |  |
|  +------------------------------------------------------------------------------------------------------------------+  |
+------------------------------------------------------------------------------------------------------------------------+
```

---

## 3. Capability-Aware Provider Registry Design

### 3.1 Existing State Assessment
VoiceRag currently lacks a formalized provider registry. Instead, provider settings are hardcoded across three distinct places:
- `CATEGORIES` dictionary in [app/api/settings.py:29-128](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L29-L128).
- Ad-hoc fallback properties in [app/config.py:65-234](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L65-L234).
- Static `<option>` tags in [frontend/src/app/settings/page.tsx:621-626](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L621-L626).

### 3.2 Proposed Centralized Provider Registry Model
We recommend introducing a centralized registry module (`app/core/registry.py`) providing structured metadata for all providers:

```python
from typing import List, Dict, Any, Optional
from pydantic import BaseModel

class CapabilitySpec(BaseModel):
    supported: bool
    discovery_mode: str          # "dynamic_api" | "curated_catalog" | "offline_local"
    default_model: str
    dimension: Optional[int] = None       # For embeddings (e.g. 384, 768, 1536)
    supports_streaming: bool = True
    requires_custom_endpoint: bool = False

class ProviderMetadata(BaseModel):
    provider_id: str             # "google-gemini", "openai", "openrouter", "cheaper-inference", "fastembed"
    display_name: str
    default_base_url: str
    credential_key: str          # e.g. "GEMINI_API_KEY", "OPENAI_API_KEY"
    capabilities: Dict[str, CapabilitySpec]  # "llm", "stt", "tts", "embedding"
    verification_endpoint: str   # internal test method
```

### 3.3 Provider Capability Registration Matrix

| Provider ID | Display Name | Supported Capabilities | Discovery Mechanism | Default Credential Key | Default Base URL |
|---|---|:---:|---|---|---|
| `google-gemini` | Google Gemini | **LLM, STT, TTS** | Curated verified catalog (`gemini-3.1-flash-lite`, `3.5-stt`, `3.8-tts`) | `GEMINI_API_KEY` | `https://generativelanguage.googleapis.com` |
| `openai` | OpenAI | **LLM, STT, TTS, Embedding** | Dynamic REST API (`GET https://api.openai.com/v1/models`) | `OPENAI_API_KEY` | `https://api.openai.com/v1` |
| `openrouter` | OpenRouter | **LLM, STT, TTS** | Dynamic REST API (`GET https://openrouter.ai/api/v1/models`) | `OPENROUTER_API_KEY` | `https://openrouter.ai/api/v1` |
| `cheaper-inference` | CheaperInference | **LLM, STT, TTS** | Curated catalog (`deepseek-v4-flash-0731`, `whisper-1`, `gemini-tts`) | `CHEAPER_INFERENCE_API_KEY`| `https://api.cheaperinference.com/v1` |
| `fastembed` | FastEmbed (Local) | **Embedding, BM25, Reranker**| Offline local models (`BAAI/bge-small-en-v1.5`, `Qdrant/bm25`) | None (Free / 100% Offline) | `local://models/fastembed_cache` |
| `anthropic` | Anthropic | **LLM** | Dynamic REST API (`/v1/models`) *(Future extension)* | `ANTHROPIC_API_KEY` | `https://api.anthropic.com/v1` |
| `groq` | Groq | **LLM, STT** | Dynamic REST API (`GET https://api.groq.com/openai/v1/models`) | `GROQ_API_KEY` | `https://api.groq.com/openai/v1` |

---

## 4. Dynamic Model Discovery API Design

### 4.1 Proposed Endpoints

To replace the 13 hardcoded text inputs in the frontend, the backend will expose dedicated discovery endpoints:

```
GET /api/providers
Response: List of registered providers with capability support flags.

GET /api/providers/{provider_id}/models?capability={llm|stt|tts|embedding}
Response: List of available, filtered models for that provider and capability.
```

### 4.2 Endpoint Response Schema
```json
{
  "provider_id": "openrouter",
  "capability": "llm",
  "cached": true,
  "timestamp": "2026-11-18T09:30:00Z",
  "models": [
    {
      "model_id": "meta-llama/llama-3.1-8b-instruct",
      "display_name": "Llama 3.1 8B Instruct",
      "context_length": 131072,
      "pricing": {
        "input_per_million": 0.055,
        "output_per_million": 0.055
      },
      "supports_streaming": true,
      "recommended_tier": "fast"
    },
    {
      "model_id": "openai/gpt-4o-mini",
      "display_name": "GPT-4o Mini",
      "context_length": 128000,
      "pricing": {
        "input_per_million": 0.15,
        "output_per_million": 0.60
      },
      "supports_streaming": true,
      "recommended_tier": "chat"
    }
  ]
}
```

### 4.3 Upstream Discovery Implementation Strategy
1. **OpenRouter Discovery**: Fetch `GET https://openrouter.ai/api/v1/models`. Filter models by `context_length`, pricing, and architecture.
2. **OpenAI Discovery**: Fetch `GET https://api.openai.com/v1/models` using the provided Bearer token. Filter by ID prefix:
   - For `llm`: filter `gpt-*`, `o1-*`, `o3-*`.
   - For `stt`: filter `whisper-*`.
   - For `tts`: filter `tts-*`.
   - For `embedding`: filter `text-embedding-*`.
3. **Caching**: Store discovery results in an in-memory TTL cache (`cachetools.TTLCache(maxsize=100, ttl=3600)` — 1 hour expiration). Fall back to static cached defaults if upstream networks are unreachable.

---

## 5. Centralized Credential Architecture & Reuse

### 5.1 Credential Tree
To eliminate redundant API key inputs across sections, credentials should be decoupled into a **Shared Credential Store**:

```
Shared Provider Credentials
├── Google Gemini Key (GEMINI_API_KEY)
│   ├── Automatically inherited by: LLM Orchestration
│   ├── Automatically inherited by: Speech-to-Text (Gemini 3.5 Transcribe Live)
│   └── Automatically inherited by: Text-to-Speech (Gemini 3.8 Flash-Lite TTS)
├── OpenAI Key (OPENAI_API_KEY)
│   ├── Automatically inherited by: LLM Orchestration (gpt-4o-mini)
│   ├── Automatically inherited by: Speech-to-Text (whisper-1)
│   └── Automatically inherited by: Text-to-Speech (tts-1)
├── OpenRouter Key (OPENROUTER_API_KEY)
│   ├── Automatically inherited by: Secondary LLM Tier
│   └── Automatically inherited by: STT / TTS pass-through proxies
└── CheaperInference Key (CHEAPER_INFERENCE_API_KEY)
    ├── Automatically inherited by: Tertiary LLM Tier (DeepSeek Flash)
    └── Automatically inherited by: Active LiveKit Worker TTS Proxy
```

### 5.2 Explicit Override Support
While shared keys provide seamless defaults, each capability section retains an optional **"Override Credential"** toggle. If a user needs a separate OpenAI key for TTS (e.g. an account with higher audio concurrency limits), they can supply a custom key without disrupting LLM orchestration.

---

## 6. Smart Auto Router Coexistence Architecture

VoiceRag's routing options must be cleanly partitioned into three mutually exclusive, transparent modes:

```mermaid
graph TD
    UserQuery[Incoming User Turn] --> ModeCheck{Active Routing Mode}

    subgraph "Mode 1: Manual Provider / Model Selection"
        ModeCheck -->|Mode == 'manual'| ExecManual[Execute Selected Provider & Model Only]
        ExecManual -->|Fail| FailManual[Return Explicit Provider Error to Client]
    end

    subgraph "Mode 2: Application Smart Auto Router (Recommended)"
        ModeCheck -->|Mode == 'smart_router'| Tier1[Tier 1: Google Gemini 3.1 Flash-Lite]
        Tier1 -->|429 / Timeout / Error| Tier2[Tier 2: OpenRouter / OpenAI gpt-4o-mini]
        Tier2 -->|429 / Timeout / Error| Tier3[Tier 3: CheaperInference DeepSeek Flash]
        Tier3 -->|All Upstreams Failed| Tier4[Tier 4: Multilingual Abstention Refusal]
    end

    subgraph "Mode 3: Native OpenRouter Auto Router"
        ModeCheck -->|Mode == 'openrouter_auto'| ExecORAuto[Call OpenRouter endpoint with model='openrouter/auto']
        ExecORAuto -->|Fail| Tier3
    end
```

### Routing Mode Definitions:
1. **Manual Selection**: Runs strictly against the single provider and model configured by the user. If an error occurs, the error is immediately returned to the user without attempting failover.
2. **Application Smart Auto Router (VoiceRag Default)**: Preserves the proven 4-tier cascade in [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py):
   - Tier 1: Gemini 3.1 Flash-Lite (lowest cost, sub-500ms TTFT)
   - Tier 2: OpenRouter / OpenAI (high-availability reasoning backup)
   - Tier 3: CheaperInference DeepSeek Flash (cost-effective fallback)
   - Tier 4: Multilingual grounded abstention
3. **OpenRouter Native Auto Router**: Directly sets `model="openrouter/auto"` on OpenRouter requests, allowing OpenRouter's algorithmic load-balancer to pick the upstream model.

---

## 7. Embedding Migration Protection & Dimension Safety

### 7.1 The Vector Dimension Trap
Qdrant vector parameters are immutable. Changing embedding models across providers changes the vector dimensionality:
- `BAAI/bge-small-en-v1.5` (FastEmbed): **384 dimensions**
- `text-embedding-004` (Google Gemini): **768 dimensions**
- `text-embedding-3-small` (OpenAI): **1536 dimensions**
- `text-embedding-3-large` (OpenAI): **3072 dimensions**

Attempting to search a 384-dimensional collection with a 1536-dimensional query vector results in a silent retrieval collapse: Qdrant rejects the vector, the graph catches the exception, and the assistant returns empty context for all queries.

### 7.2 Safety Architecture Specification

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Admin / User
    participant UI as Settings UI (Embedding Card)
    participant API as Backend Settings API
    participant ReindexAPI as POST /api/rag/reindex
    participant Qdrant as Qdrant Storage Engine

    Admin->>UI: Select New Embedding Model (e.g. OpenAI text-embedding-3-small - 1536d)
    UI->>UI: Detect Dimension Change: 384d -> 1536d
    UI->>Admin: Show Migration Warning Modal<br/>"Existing knowledge base must be re-embedded into a new 1536d collection."
    
    Admin->>UI: Confirm Migration & Click "Re-index Knowledge Base"
    UI->>ReindexAPI: POST /api/rag/reindex { model: "text-embedding-3-small", dim: 1536 }
    ReindexAPI->>Qdrant: Create new collection "enterprise_kb_openai_1536"
    ReindexAPI->>ReindexAPI: Read raw Markdown/PDF documents from disk
    ReindexAPI->>ReindexAPI: Batch embed chunks with OpenAI text-embedding-3-small
    ReindexAPI->>Qdrant: Upsert points into "enterprise_kb_openai_1536"
    ReindexAPI->>API: Atomically update active collection pointer in settings
    ReindexAPI-->>UI: Migration Complete (100% Chunks Re-indexed)
```

### 7.3 Guardrails to Implement in Code:
1. **Dynamic Collection Namespacing**: Replace hardcoded `COLLECTION_NAME = "enterprise_kb"` with namespaced identifiers:
   `COLLECTION_NAME = f"enterprise_kb_{model_slug}_{dimension}"`
2. **Pre-flight Dimension Verification in `search_qdrant`**:
   Before dispatching queries, inspect the active collection metadata:
   ```python
   info = await client.get_collection(COLLECTION_NAME)
   if info.config.params.vectors["dense"].size != len(query_vector):
       raise DimensionMismatchError(
           f"Collection expects {info.config.params.vectors['dense'].size}d, "
           f"but model produced {len(query_vector)}d"
       )
   ```
3. **UI Migration Modal**: The frontend must disallow saving a new embedding model without either:
   - Selecting a collection that already exists with that dimension, OR
   - Triggering the automated re-indexing workflow.

---

## 8. LiveKit Worker Dynamic Process Synchronization

### 8.1 The Worker Desynchronization Problem
Because the LiveKit Agent Worker is a separate Python process spawned by [start_dev.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/start_dev.py#L127-L128), it does not share memory with the FastAPI backend. Changes made via `POST /api/settings` mutate `.env` and FastAPI memory, but the live voice worker continues running with its boot-time configuration.

### 8.2 Proposed Synchronization Mechanism
To provide zero-downtime hot-reloading for voice turns without requiring users to kill `start_dev.py`:
1. **Configuration Timestamp Marker**: When `POST /api/settings` writes to `.env`, write a Unix timestamp to `.config_version`.
2. **Turn Boundary Check in Worker**: In `livekit_worker.py` ([livekit_worker.py:120](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L120)), before processing a new user turn:
   ```python
   current_version = read_config_version()
   if current_version > worker_cached_version:
       logger.info("Configuration change detected! Reloading voice adapters...")
       reload_worker_adapters()
       worker_cached_version = current_version
   ```
3. This guarantees that voice agents adapt to new voices, keys, or models on the very next conversational turn without interrupting active WebRTC streams.

---

## 9. Backward Compatibility & Implementation Recommendations

### 9.1 Compatibility Matrix
The proposed design preserves all existing application capabilities:
- **Provider Adapters**: Reuses `GeminiSTT`, `GeminiTTSAdapter`, and `openai.TTS` in [app/worker/adapters.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py).
- **LangGraph Checkpointing & State**: Preserves `AgenticVoiceState` in [app/core/state.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/state.py) and workflow in [app/graph/workflow.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/workflow.py).
- **Cost Telemetry**: Reuses `api_usage_records` and `pricing.py` catalog without modifying database table schemas.
- **Sub-1ms Audio Acknowledgement**: Retains `AcknowledgementManager` in [app/worker/acknowledgement.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/acknowledgement.py) and pre-recorded audio assets in `app/assets/acknowledgements/`.

---

### 9.2 Structured Implementation Roadmap (For Future Phases)

| Category | Recommended Action | Existing Code Reference | Dependencies | Risk Level | Verification Requirements |
|---|---|---|---|:---:|---|
| **Preserve** | Multi-tier LangGraph fallback cascade | [app/graph/nodes.py:750-841](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L750-L841) | `google-genai`, `langchain-openai` | Low | Run `test_phase5.py` and `test_gemini_multilingual.py`. |
| **Preserve** | Low-latency audio cues (<1ms) | [app/worker/acknowledgement.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/acknowledgement.py) | LiveKit AudioFrames in RAM | Low | Run `test_acknowledgement.py`. |
| **Preserve** | Real-time usage & cost telemetry | [app/core/database.py:58-85](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L58-L85) | SQLite WAL mode | Low | Run `test_analytics.py`. |
| **Improve** | Consolidate 9 settings tabs into unified page | [frontend/src/app/settings/page.tsx](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx) | Next.js 14 App Router | Medium | Validate UI rendering in browser across viewports. |
| **Improve** | Worker hot-reload signal | [app/worker/livekit_worker.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py) | `.config_version` file watcher | Medium | Update settings in UI and verify voice turn updates without restart. |
| **Implement** | Backend Capability-Aware Provider Registry | *New module*: `app/core/registry.py` | Pydantic V2 | Low | Unit test registry schema and capability lookups. |
| **Implement** | Dynamic Model Discovery API | *New router*: `app/api/discovery.py` | `httpx`, TTL cache | Medium | Verify dynamic fetch from OpenRouter and OpenAI `/v1/models`. |
| **Implement** | Live Connection Test Endpoint | `app/api/settings.py` (`/test`) | Provider SDKs | Low | Test successful and invalid API keys; assert latency metrics. |
| **Implement** | Embedding Migration & Reindexing Workflow | `app/core/qdrant_client.py`, `app/api/upload.py` | FastEmbed, Qdrant | High | Ingest test PDF, migrate 384d -> 768d, assert search accuracy. |
| **Consolidate**| Eliminate duplicate setting keys across tabs | `frontend/src/app/settings/page.tsx` | UI cleanup | Low | Verify no duplicate rendered input IDs in DOM. |

---

## 10. Audit Sign-Off

This completes the architectural design proposal for the Unified AI Provider Configuration system. All proposals are grounded in actual codebase inspection, preserve verified functionality, and protect existing data integrity.
