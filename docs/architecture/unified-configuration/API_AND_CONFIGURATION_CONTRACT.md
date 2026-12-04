# VoiceRag — API and Configuration Contract

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Target Path**: `docs/architecture/unified-configuration/API_AND_CONFIGURATION_CONTRACT.md`

---

## 1. REST Endpoints Specification

### 1.1 `GET /api/settings`
* **Description**: Returns the unified configuration state, provider credentials status (masked), capability assignments, active routing configuration, and worker sync status.
* **Authentication**: Session / API Key where enabled.
* **Response Status**: `200 OK`
* **Response Payload Schema**:
```json
{
  "version": 42,
  "updated_at": "2026-11-18T10:00:00Z",
  "worker_status": {
    "is_connected": true,
    "last_ack_version": 42,
    "last_heartbeat": "2026-11-18T10:02:15Z",
    "turn_status": "idle"
  },
  "credentials": {
    "gemini": { "is_set": true, "masked_key": "AIzaSy...****" },
    "openai": { "is_set": false, "masked_key": null },
    "openrouter": { "is_set": true, "masked_key": "sk-or-...****" },
    "cheaper_inference": { "is_set": true, "masked_key": "cip_...****" }
  },
  "capabilities": {
    "llm": {
      "provider": "gemini",
      "model": "gemini-2.5-flash",
      "fast_model": "gemini-2.5-flash",
      "temperature": 0.1,
      "base_url": null,
      "routing_mode": "direct",
      "fallback_provider": "cheaper_inference",
      "fallback_model": "deepseek-v4-flash-0731"
    },
    "stt": {
      "provider": "cheaper_inference",
      "model": "whisper-1",
      "base_url": "https://api.cheaperinference.com/v1",
      "language_handling": "detect",
      "supported_languages": ["en", "hi", "ar"]
    },
    "tts": {
      "provider": "cheaper_inference",
      "model": "gemini-3.8-flash-lite-tts",
      "base_url": "https://api.cheaperinference.com/v1",
      "streaming_supported": false,
      "voices": {
        "en": "Puck",
        "hi": "Puck",
        "ar": "Puck"
      }
    },
    "embeddings": {
      "provider": "fastembed",
      "model": "BAAI/bge-small-en-v1.5",
      "dimension": 384,
      "active_collection": "documents_bge_small_384",
      "is_migrating": false
    }
  },
  "legacy_compat": {
    "llm_provider": "gemini",
    "llm_model": "gemini-2.5-flash",
    "stt_provider": "cheaper_inference",
    "tts_provider": "cheaper_inference"
  }
}
```

---

### 1.2 `POST /api/settings`
* **Description**: Updates application configuration atomically, increments `config_version`, persists to SQLite, and triggers worker synchronization.
* **Request Payload Schema**:
```json
{
  "credentials": {
    "gemini_api_key": "AIzaSyNewKey...",
    "openai_api_key": null
  },
  "capabilities": {
    "llm": {
      "provider": "openrouter",
      "model": "deepseek/deepseek-chat",
      "routing_mode": "fallback",
      "fallback_provider": "cheaper_inference",
      "fallback_model": "deepseek-v4-flash-0731"
    },
    "tts": {
      "provider": "gemini",
      "model": "gemini-3.8-flash-lite-tts",
      "voices": {
        "hi": "Fenrir"
      }
    }
  }
}
```
* **Response Status**: `200 OK`
* **Response Body**: Full updated settings object with incremented `version`.

---

### 1.3 `GET /api/models`
* **Description**: Returns all cataloged and dynamically discovered models grouped by capability and provider.
* **Query Parameters**:
  * `provider` (optional): Filter by `gemini`, `openai`, `openrouter`, `cheaper_inference`.
  * `capability` (optional): Filter by `llm`, `stt`, `tts`, `embedding`.
* **Response Schema**:
```json
{
  "models": [
    {
      "id": "gemini-2.5-flash",
      "name": "Gemini 2.5 Flash",
      "provider": "gemini",
      "capabilities": ["llm"],
      "context_window": 1048576,
      "streaming_supported": true,
      "is_discovered": true,
      "input_cost_per_m": 0.075,
      "output_cost_per_m": 0.30
    },
    {
      "id": "whisper-1",
      "name": "Whisper 1",
      "provider": "cheaper_inference",
      "capabilities": ["stt"],
      "streaming_supported": true,
      "languages": ["en", "hi", "ar"]
    }
  ]
}
```

---

### 1.4 `POST /api/models/test`
* **Description**: Performs an in-flight, non-mutating connection and latency test for a designated capability and model configuration.
* **Request Payload Schema**:
```json
{
  "capability": "tts",
  "provider": "cheaper_inference",
  "model": "gemini-3.8-flash-lite-tts",
  "base_url": "https://api.cheaperinference.com/v1",
  "api_key_override": null,
  "parameters": {
    "voice": "Puck",
    "language": "hi"
  }
}
```
* **Response Schema**:
```json
{
  "success": true,
  "latency_ms": 384,
  "timestamp": "2026-11-18T10:05:00Z",
  "details": "Synthesized 4096 bytes audio successfully in non-streaming mode."
}
```

---

### 1.5 `POST /api/worker/sync`
* **Description**: Worker status reporting and explicit synchronization probe.
* **Worker Payload**:
```json
{
  "worker_id": "livekit_worker_01",
  "pid": 14280,
  "acknowledged_version": 42,
  "turn_status": "idle",
  "active_adapters": {
    "stt": "openai.STT(cheaper_inference)",
    "llm": "ChatOpenAI(gemini-2.5-flash)",
    "tts": "openai.TTS(cheaper_inference/gemini-3.8-flash-lite-tts)"
  },
  "last_reload_status": "success",
  "error_message": null
}
```

---

### 1.6 `POST /api/vector/migrate`
* **Description**: Initiates background Blue-Green re-indexing of documents into a target embedding collection.
* **Request Schema**:
```json
{
  "target_provider": "gemini",
  "target_model": "text-embedding-004",
  "target_dimension": 768
}
```
* **Response**: `{"task_id": "mig_8931b", "status": "started", "document_count": 8}`

---

## 2. Configuration Precedence Engine & Bug Resolution

### Precedence Resolution Hierarchy
For every configuration key $K$:
1. **Request-Level Override**: Passed in WebSocket query string or HTTP header (e.g. `?llm_model=gemini-1.5-pro`).
2. **Database Record**: Value stored in `system_settings` table in `app.db`.
3. **Environment Variable**: Value declared in `.env` / system environment.
4. **Hardcoded Fallback**: Standard safe default in code.

```mermaid
flowchart TD
    Req[1. Request Override] --> CheckReq{Present?}
    CheckReq -- Yes --> UseReq[Use Request Override]
    CheckReq -- No --> DB[2. Database Record]
    DB --> CheckDB{Present in system_settings?}
    CheckDB -- Yes --> UseDB[Use Database Value]
    CheckDB -- No --> Env[3. Environment Variable]
    Env --> CheckEnv{Present in .env?}
    CheckEnv -- Yes --> UseEnv[Use .env Value]
    CheckEnv -- No --> Def[4. Hardcoded Default]
```

### Resolution of Precedence Bug (Contradiction 6.6)
* **Historical Defect (`VERIFIED IN SOURCE: app/config.py:184-189`)**:
  ```python
  @property
  def effective_llm_provider(self) -> str:
      if self.OPENROUTER_API_KEY:
          return "openrouter" # BUG: Overrode explicit LLM_PROVIDER="openai"
      return self.LLM_PROVIDER or "gemini"
  ```
* **Blueprint Resolution**:
  The refactored `effective_llm_provider` strictly honors the explicit setting:
  ```python
  @property
  def effective_llm_provider(self) -> str:
      chosen = self.resolve_setting("LLM_PROVIDER")
      if chosen:
          return chosen.lower()
      if self.GEMINI_API_KEY:
          return "gemini"
      if self.OPENROUTER_API_KEY:
          return "openrouter"
      return "gemini"
  ```

---

## 3. Database Persistence Schema (SQLite `app.db`)

```sql
-- Dynamic configuration key-value storage
CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    category TEXT NOT NULL,          -- 'llm', 'stt', 'tts', 'embedding', 'credential', 'routing'
    is_secret BOOLEAN DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Configuration change audit log
CREATE TABLE IF NOT EXISTS config_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version INTEGER NOT NULL,
    changed_by TEXT DEFAULT 'user',
    payload TEXT NOT NULL,           -- JSON snapshot of changed keys
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Vector collection alias mappings
CREATE TABLE IF NOT EXISTS vector_collections (
    collection_name TEXT PRIMARY KEY,
    model_name TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    document_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## 4. Frontend TypeScript Contracts (`frontend/src/types/registry.ts`)

```typescript
export type CapabilityType = 'llm' | 'stt' | 'tts' | 'embedding';

export type ProviderId = 'gemini' | 'openai' | 'openrouter' | 'cheaper_inference' | 'fastembed';

export type RoutingMode = 'direct' | 'fallback' | 'cost_optimized' | 'latency_optimized';

export interface ModelMetadata {
  id: string;
  name: string;
  provider: ProviderId;
  capabilities: CapabilityType[];
  contextWindow?: number;
  streamingSupported: boolean;
  languages?: string[];
  inputCostPerM?: number;
  outputCostPerM?: number;
  isDiscovered?: boolean;
}

export interface CapabilityConfig {
  provider: ProviderId;
  model: string;
  fastModel?: string;
  baseUrl?: string | null;
  temperature?: number;
  routingMode?: RoutingMode;
  fallbackProvider?: ProviderId;
  fallbackModel?: string;
  streamingSupported?: boolean;
  voices?: Record<string, string>;
  dimension?: number;
}

export interface WorkerSyncStatus {
  isConnected: boolean;
  lastAckVersion: number;
  lastHeartbeat: string;
  turnStatus: 'idle' | 'speaking' | 'processing';
  activeAdapters: Record<string, string>;
  lastReloadStatus: 'success' | 'failed';
  errorMessage?: string | null;
}

export interface UnifiedSettings {
  version: number;
  updatedAt: string;
  workerStatus: WorkerSyncStatus;
  credentials: Record<ProviderId, { isSet: boolean; maskedKey: string | null }>;
  capabilities: {
    llm: CapabilityConfig;
    stt: CapabilityConfig;
    tts: CapabilityConfig;
    embeddings: CapabilityConfig;
  };
}
```

---

## 5. IPC Synchronization Contracts

* **File 1: `.config_version.json`** (Written atomically by FastAPI):
  ```json
  {
    "config_version": 42,
    "timestamp": 1731924000.125,
    "source": "api_settings_update"
  }
  ```
* **File 2: `.worker_status.json`** (Written atomically by LiveKit Worker):
  ```json
  {
    "worker_pid": 14280,
    "acknowledged_version": 42,
    "status": "ready",
    "turn_state": "idle",
    "heartbeat": 1731924015.420
  }
  ```

All contracts maintain complete backwards compatibility with existing clients.
