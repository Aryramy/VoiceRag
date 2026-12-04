# VoiceRag — Configuration Lifecycle & Execution Pipeline Audit

**Document:** DELIVERABLE 3 — `CONFIGURATION_FLOW.md`  
**Audit Date:** November 18, 2026  
**Auditor Roles:** Senior Software Architect, AI Infrastructure Specialist, Independent QA Auditor  
**Repository Path:** `C:\Users\arehman\Desktop\AI Projects\VoiceRag`  
**Scope:** Complete lifecycle tracing from UI configuration to runtime execution and cost telemetry across all four capabilities (LLM, STT, TTS, Embeddings), credential security audit, and configuration precedence hierarchy.

---

## 1. System Credential Management & Security Audit

### 1.1 Secret Storage & Database Inspection
* **Database Records (`app.db`)**:
  * An exhaustive audit of [app/core/database.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/database.py#L30-L85) confirms that **no API keys, tokens, or secrets are stored in the SQLite database**.
  * The database contains only:
    1. `sessions`: session metadata (`session_id`, `created_at`, `title`).
    2. `chat_history`: conversation logs and citations.
    3. `uploaded_documents`: ingestion state and chunk counts.
    4. `api_usage_records`: service telemetry (token counts, duration, and calculated cost).
* **Disk Persistence (`.env`)**:
  * All secrets reside exclusively in the root `.env` file on disk.
  * Secrets are loaded by `pydantic-settings` via `SettingsConfigDict(env_file=".env")` in [app/config.py:248-252](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L248-L252) and by `dotenv_values()` in [app/api/settings.py:158](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L158).
* **Frontend State**:
  * The frontend ([frontend/src/app/settings/page.tsx:166-167](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L166-L167)) holds configuration values strictly in volatile React component state (`formSettings` and `originalSettings`).
  * Secrets are **never written to browser `localStorage` or `sessionStorage`**.

### 1.2 Encryption at Rest
* **Audit Finding**: **API keys are NOT encrypted at rest**.
* Codebase inspection confirms zero cryptographic imports (no `cryptography`, `Fernet`, `AES`, `hashlib.pbkdf2_hmac`, or Windows DPAPI).
* Keys in `.env` are stored as plaintext strings (e.g., `GEMINI_API_KEY=...`, `OPENROUTER_API_KEY=...`).
* Credential protection relies entirely on underlying OS file system permissions.

### 1.3 Credential Duplication & Cross-Capability Reuse
* In [app/config.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py), primary keys are shared across capabilities via fallback properties:
  * `effective_llm_api_key` ([config.py:191-195](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L191-L195)): `GEMINI_API_KEY` (if Gemini provider) -> `OPENROUTER_API_KEY` -> `LLM_API_KEY` -> `CHEAPER_INFERENCE_API_KEY`.
  * `effective_stt_api_key` ([config.py:66-68](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L66-L68)): `OPENROUTER_API_KEY` -> `STT_API_KEY` -> `CHEAPER_INFERENCE_API_KEY` (or `GEMINI_API_KEY` when `effective_stt_provider == "gemini"` in `adapters.py:299`).
  * `effective_tts_api_key` ([config.py:90-96](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L90-L96)): `TTS_API_KEY` -> `CHEAPER_INFERENCE_API_KEY` -> `OPENROUTER_API_KEY` (or `GEMINI_API_KEY` in `adapters.py:101`).
  * `effective_embedding_api_key` ([config.py:219-221](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L219-L221)): `OPENROUTER_API_KEY` -> `EMBEDDING_API_KEY` -> `CHEAPER_INFERENCE_API_KEY`.
* Dedicated override keys (`STT_API_KEY`, `TTS_API_KEY`, `LLM_API_KEY`, `EMBEDDING_API_KEY`) allow specifying capability-specific credentials without modifying primary keys.

### 1.4 Exposure of Secrets in Frontend API Responses
* **Masking Logic** ([app/api/settings.py:131-152](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L131-L152)):
  * `SECRET_KEYS`: `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `CHEAPER_INFERENCE_API_KEY`, `STT_API_KEY`, `TTS_API_KEY`, `LLM_API_KEY`, `EMBEDDING_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_API_KEY`, `api_key`.
  * `mask_secret(val)`: If length <= 8, returns `"********"`. Otherwise, displays prefix (`min(6, len(val)//3)` chars), `"..."`, and suffix (last 4 chars) (e.g. `sk-or-...5a9b`).
  * `GET /api/settings` ([settings.py:275-329](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L275-L329)): Serializes only masked values (`value=masked, masked_value=masked`). **Raw secrets are never emitted in API responses.**
  * `POST /api/settings` ([settings.py:346-355](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L346-L355)): If the frontend submits a masked value (matching `\*+` or containing `...`), `is_masked_or_sentinel()` discards the update, preventing accidental destruction of secrets.

### 1.5 Tenant Isolation
* **Single-Tenant**: VoiceRag operates as a single-tenant system. All configuration is stored globally in one root `.env` file and singleton `app.config.settings`.

### 1.6 Hot Reload vs Server Restart Lifecycle
* **FastAPI Backend**: Modifying settings via `POST /api/settings` **takes effect immediately** in memory ([settings.py:364-371](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L364-L371)) by mutating `os.environ` and `setattr(settings, key, val)`. Subsequent `/api/chat` calls use the new values immediately.
* **LiveKit Agent Worker**: **Does NOT take effect immediately**. The worker runs as a separate OS process (`livekit_worker.py dev`), having loaded `.env` once at startup. In-memory updates in FastAPI do not cross the process boundary. Voice turns continue using old settings until the worker process is restarted.

### 1.7 Credential Validation Mechanisms
* `GET /api/settings/diagnostic` ([settings.py:384-416](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L384-L416)): Tests presence/boolean truthiness of required environment variables.
* LiveKit JWT Test ([frontend/src/app/settings/page.tsx:231-257](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L231-L257)): Validates LiveKit credentials by requesting a signed token from `/api/token`.
* No proactive external API ping is performed upon saving AI provider keys (validation occurs dynamically on the first inference turn with fallback error handling).

---

## 2. Configuration Precedence Rules

When a configuration value is resolved at runtime, the precedence order is:

```mermaid
graph TD
    P1["1. Explicit Turn / Request Override<br/>(RunnableConfig['configurable']['api_key'] in LangGraph)"]
    P2["2. In-Memory Process Mutations<br/>(os.environ[key] & settings attributes updated via POST /api/settings)"]
    P3["3. Operating System Environment Variables<br/>(System os.getenv(key))"]
    P4["4. Root .env File<br/>(SettingsConfigDict(env_file='.env') via pydantic-settings)"]
    P5["5. Pydantic Model Defaults<br/>(Class attribute defaults in app/config.py)"]

    P1 -->|If absent| P2
    P2 -->|If absent| P3
    P3 -->|If absent| P4
    P4 -->|If absent| P5
```

---

## 3. Detailed End-to-End Capability Execution Flows

### 3.1 LLM Configuration & Execution Flow

```mermaid
sequenceDiagram
    autonumber
    actor User as User Turn (Voice / Chat)
    participant UI as Settings Page UI
    participant API as /api/settings
    participant Conf as app.config.settings
    participant Graph as LangGraph Nodes (app/graph/nodes.py)
    participant Gemini as Google GenAI SDK (3.1 Flash-Lite)
    participant Fallback as ChatOpenAI (OpenRouter / CheaperInference)
    participant DB as SQLite api_usage_records

    UI->>API: POST /api/settings { LLM_PROVIDER, GEMINI_CHAT_MODEL }
    API->>Conf: Update settings attributes & write .env atomically
    User->>Graph: Submit Query (raw_query)
    Graph->>Conf: Resolve effective_llm_provider & effective_chat_model
    
    note over Graph,Gemini: Step 1: Query Translation / Entity Extraction
    Graph->>Gemini: aio.models.generate_content(Extract search entities)
    Gemini-->>Graph: Return English search intent
    
    note over Graph,Gemini: Step 2: Grounded Answer Synthesis
    alt Gemini Active & Key Present
        Graph->>Gemini: aio.models.generate_content(contents, system_instruction)
        Gemini-->>Graph: Model Text Response + usage_metadata
    else Fallback to OpenRouter / CheaperInference
        Graph->>Fallback: ainvoke(messages)
        Fallback-->>Graph: AIMessage + token_usage
    end
    
    Graph->>DB: record_api_usage(tokens, audio_tokens, cost_usd)
    Graph-->>User: Return synthesized response & citations
```

#### Detailed Execution Steps:
1. **Frontend Settings UI**: User navigates to Settings -> "AI Provider & Models" tab ([frontend/src/app/settings/page.tsx:607-764](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L607-L764)), selects `LLM_PROVIDER` (`gemini`, `openrouter`, `openai`, `cheaper_inference`), and enters model IDs.
2. **Persistence**: `POST /api/settings` writes updates atomically to `.env` via `write_env_safely()` and updates FastAPI in-memory attributes.
3. **Runtime Model Resolution**:
   - `effective_llm_provider` ([app/config.py:184-189](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L184-L189)): Returns `"gemini"` if `GEMINI_API_KEY` exists; else `"openrouter"` or `"openai"`.
   - `effective_chat_model` ([app/config.py:203-209](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L203-L209)): Returns `GEMINI_CHAT_MODEL`, `LLM_CHAT_MODEL`, or `OPENROUTER_CHAT_MODEL`.
4. **Execution in LangGraph Nodes**:
   - `translate_query_node` ([app/graph/nodes.py:338-504](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L338-L504)): Translates non-English queries to English search intent using Gemini Flash or `ChatOpenAI`.
   - `retrieve_node` ([app/graph/nodes.py:506-526](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L506-L526)): Queries Qdrant for context.
   - `generate_answer_node` ([app/graph/nodes.py:528-867](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L528-L867)): Enforces language mirroring (English, Hinglish in Latin script, or Arabic script) and synthesizes grounded answers.
5. **Usage & Cost Tracking**: `extract_gemini_usage()` or `extract_openai_usage()` extracts token metrics; `calculate_cost()` calculates USD cost; `record_api_usage()` persists telemetry to `api_usage_records`.

---

### 3.2 Speech-to-Text (STT) Configuration & Execution Flow

```mermaid
sequenceDiagram
    autonumber
    actor Speaker as User Voice Track
    participant WebRTC as LiveKit WebRTC Session
    participant VAD as Silero VAD (app/worker/livekit_worker.py)
    participant STT as GeminiSTT / OpenAI STT (app/worker/adapters.py)
    participant Wrapper as RomanizingSTTWrapper
    participant Ack as AcknowledgementManager (app/worker/acknowledgement.py)
    participant Worker as livekit_worker handle_user_query

    Speaker->>WebRTC: Stream Audio Frames (Opus / WebRTC)
    WebRTC->>VAD: Analyze voice activity and endpointing
    WebRTC->>STT: Stream audio chunks
    STT-->>Wrapper: Emit raw transcript
    Wrapper->>Wrapper: Romanize Hindi/Urdu to Latin; preserve Arabic
    Wrapper-->>Worker: Emit UserInputTranscribedEvent (is_final=True)
    Worker->>Ack: trigger_acknowledgement(lang) in < 1ms
    Ack-->>WebRTC: Stream pre-cached PCM audio cue directly to output track
    Worker->>Worker: Launch LangGraph query execution in background
```

#### Detailed Execution Steps:
1. **Frontend Settings UI**: User navigates to Settings -> "Speech-to-Text (STT)" tab ([frontend/src/app/settings/page.tsx:805-914](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L805-L914)), selects `STT_PROVIDER` (`gemini` vs `openai`), and specifies model IDs.
2. **LiveKit WebRTC Transport**: User mic frames stream over WebRTC to `livekit-server.exe` and into `app/worker/livekit_worker.py`.
3. **STT Adapter**: `create_stt_adapter()` ([app/worker/adapters.py:283-318](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L283-L318)) instantiates either `GeminiSTT` (`gemini-3.5-transcribe-live`) with automatic language detection or `livekit.plugins.openai.STT` (`whisper-1`) with Silero VAD.
4. **Romanization Wrapper**: `RomanizingSTTWrapper` ([livekit_worker.py:51-77](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L51-L77)) ensures Hindi/Urdu transcripts are formatted into standard Latin script to prevent pronunciation errors, while authentic Arabic script is preserved.
5. **Zero-Latency Acknowledgement**: Upon speech completion, `AcknowledgementManager` ([app/worker/acknowledgement.py:128-175](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/acknowledgement.py#L128-L175)) immediately streams a RAM-cached audio cue (e.g., "One moment", "Ek second", or "لحظة واحدة") in <1ms to eliminate dead air while RAG runs.

---

### 3.3 Text-to-Speech (TTS) Configuration & Execution Flow

```mermaid
sequenceDiagram
    autonumber
    participant Worker as livekit_worker
    participant Filter as strip_citations_for_tts (app/worker/audio_pipeline.py)
    participant Conf as app.config.get_tts_voice
    participant TTS as GeminiTTSAdapter / OpenAI TTS (app/worker/adapters.py)
    participant Ack as AcknowledgementManager
    participant WebRTC as LiveKit WebRTC Audio Sink
    participant DB as SQLite api_usage_records

    Worker->>Filter: Clean raw response (strip [chunk_id], clean phonetics)
    Worker->>Conf: get_tts_voice(detected_lang) -> Kore / Puck / Leda
    Worker->>TTS: update_voice(chosen_voice)
    Worker->>Ack: stop_acknowledgement(reason="real_tts_ready")
    Worker->>TTS: synthesize(spoken_text)
    TTS->>WebRTC: Stream synthesized PCM frames
    Worker->>DB: record_api_usage(service_type="tts", character_count, cost_usd)
```

#### Detailed Execution Steps:
1. **Frontend Settings UI**: User configures Settings -> "Text-to-Speech (TTS)" and "Voice & Languages" tabs ([frontend/src/app/settings/page.tsx:916-1132](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L916-L1132)).
2. **Text Preprocessing**: `strip_citations_for_tts()` ([app/worker/audio_pipeline.py:5-33](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/audio_pipeline.py#L5-L33)) strips bracketed citation tags (e.g., `[chunk_1]`) and applies phonetic replacements for Roman Hindi/Urdu.
3. **Dynamic Voice Resolution**: `settings.get_tts_voice(lang)` ([app/config.py:157-182](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L157-L182)) dynamically selects prebuilt personas: English (`Kore`), Hindi (`Puck`), Arabic (`Leda`).
4. **Synthesis Adapters**:
   - **Native Gemini TTS**: `GeminiTTSAdapter` ([app/worker/adapters.py:78-281](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L78-L281)) calls Google GenAI Interactions API with concurrent multi-sentence generation.
   - **OpenAI / CheaperInference Fallback**: `openai.TTS` with monkey-patched `streaming_supported=False` buffers complete audio before emitting PCM frames.
5. **Playback & Telemetry**: `ack_manager.stop_acknowledgement()` stops the cue; synthesized audio plays via WebRTC; character count and cost are saved to `api_usage_records`.

---

### 3.4 Embedding & Vector Storage Configuration Flow

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Admin / User
    participant Upload as /api/upload & ingest.py
    participant Splitter as RecursiveCharacterTextSplitter (Markdown)
    participant FastEmbed as FastEmbed (BAAI/bge-small-en-v1.5 + BM25)
    participant Qdrant as Embedded Qdrant (./qdrant_storage / enterprise_kb)
    participant Search as search_qdrant (app/core/qdrant_client.py)
    participant Rerank as Cross-Encoder (BAAI/bge-reranker-base)
    participant LangGraph as LangGraph retrieve_node

    Admin->>Upload: Upload Document (.pdf / .md / .txt)
    Upload->>Splitter: Split into Markdown chunks (chunk_size=2000, overlap=300)
    Upload->>FastEmbed: Generate 384d Dense + BM25 Sparse Vectors
    Upload->>Qdrant: Upsert hybrid points into enterprise_kb
    
    note over LangGraph,Search: Runtime Query Turn Retrieval
    LangGraph->>Search: search_qdrant(query, top_k=8)
    Search->>FastEmbed: aembed_query(query) [Dense 384d + BM25]
    Search->>Qdrant: query_points(prefetch=[dense, sparse], fusion=RRF)
    Qdrant-->>Search: Return top 40 candidate chunks
    Search->>Rerank: Score candidates with BGE Cross-Encoder
    Search->>Search: Sigmoid normalization & filter >= FALLBACK_SCORE_THRESHOLD (0.30)
    Search-->>LangGraph: Return validated chunks & max_score
```

#### Detailed Execution Steps:
1. **Document Ingestion**:
   - `POST /api/upload` ([app/api/upload.py:71-89](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/upload.py#L71-L89)) accepts files.
   - PDF files are converted to Markdown preserving table layouts via `pymupdf4llm.to_markdown()`.
   - Text is split into chunks of 2,000 characters (300 overlap) using Markdown-aware splitting.
2. **Vector Generation**:
   - Local FastEmbed model `BAAI/bge-small-en-v1.5` ([app/core/qdrant_client.py:98-113](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L98-L113)) generates 384-dimensional dense vectors offline.
   - Local BM25 model `Qdrant/bm25` generates sparse lexical tokens offline.
   - Points are upserted into Qdrant collection `enterprise_kb`.
3. **Runtime Hybrid Retrieval**:
   - `retrieve_node` ([app/graph/nodes.py:506-526](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L506-L526)) calls `search_qdrant()`.
   - Dual prefetch combines dense cosine search with sparse lexical matching via Reciprocal Rank Fusion (`FusionQuery(fusion=Fusion.RRF)`).
   - Top 40 candidates are re-scored by local Cross-Encoder (`BAAI/bge-reranker-base`).
   - If `max_score < FALLBACK_SCORE_THRESHOLD` (0.30), context is marked irrelevant, triggering polite grounded refusal.
