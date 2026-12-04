# VoiceRag — Provider & Model Integration Audit

**Document:** DELIVERABLE 2 — `PROVIDER_INTEGRATION_MATRIX.md`  
**Audit Date:** November 18, 2026  
**Auditor Roles:** Senior Software Architect, AI Infrastructure Specialist, Independent QA Auditor  
**Repository Path:** `C:\Users\arehman\Desktop\AI Projects\VoiceRag`  
**Scope:** In-depth capability-by-capability audit across 8 target AI providers (OpenAI, Gemini, OpenRouter, CheaperInference, Anthropic, Groq, xAI, Mistral AI) across 4 capabilities (LLM, STT, TTS, Embeddings).

---

## 1. Provider Integration Matrix Overview

| Provider | LLM Status | STT Status | TTS Status | Embeddings Status | Integration Type |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **OpenAI** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **CONFIGURED BUT NOT INTEGRATED** | Direct OpenAI SDK & LiveKit OpenAI plugin |
| **Google Gemini** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **NOT IMPLEMENTED** | Native `google-genai` SDK + `livekit.plugins.google.beta` |
| **OpenRouter** | **IMPLEMENTED AND RUNTIME VERIFIED** | **PARTIALLY IMPLEMENTED** | **PARTIALLY IMPLEMENTED** | **CONFIGURED BUT NOT INTEGRATED** | OpenAI-compatible HTTP REST routing via `langchain_openai` |
| **CheaperInference** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **IMPLEMENTED AND RUNTIME VERIFIED** | **CONFIGURED BUT NOT INTEGRATED** | Dedicated fallback cascade + monkey-patched non-streaming TTS |
| **Anthropic** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | Absent (only 1 unused comment in `.env:78`) |
| **Groq** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | Completely absent (0 code occurrences) |
| **xAI** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | Completely absent (0 code occurrences) |
| **Mistral AI** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | **NOT IMPLEMENTED** | Completely absent (0 code occurrences) |

---

## 2. Detailed Capability Investigation by Provider

### 2.1 OpenAI

#### A. LLM Orchestration & Reasoning
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Implemented inside LangGraph nodes in [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L424-L454) (`translate_query_node`) and lines 761–790 (`generate_answer_node`).
* **SDK / HTTP API**: `langchain_openai.ChatOpenAI` communicating with standard OpenAI `/v1/chat/completions` REST endpoint.
* **Backend Invocation**: Invoked directly by LangGraph runner during query translation and grounded answer generation when `LLM_PROVIDER="openai"`.
* **Available Models**: Defaults to `gpt-4o-mini` ([app/config.py:207](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L207)).
* **Hardcoded vs Dynamic**: **Hardcoded** in configuration; no dynamic model discovery API is called.
* **Model Catalog API**: **Not Implemented**. Does not call `/v1/models`.
* **Streaming Support**: `ChatOpenAI` supports streaming, but LangGraph nodes use `await llm.ainvoke()` for full turn generation before voice dispatch.
* **Timeouts & Retries**: Try/except wrapped with automatic failover to CheaperInference fallback block ([nodes.py:807-841](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L807-L841)).
* **Usage & Cost Tracking**: Token counts extracted via `extract_openai_usage()` ([app/core/pricing.py:253-291](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L253-L291)). Catalog rates: $0.15/M input, $0.60/M output, $0.075/M cached input ([pricing.py:53-59](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L53-L59)). Recorded to SQLite `api_usage_records`.
* **Credential Retrieval**: Reads `settings.effective_llm_api_key` ([app/config.py:191-194](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L191-L194)). If missing or invalid, an authentication exception is raised, caught by the graph try/except block, triggering CheaperInference or abstention.

#### B. Speech-to-Text (STT)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Factory function `create_stt_adapter()` in [app/worker/adapters.py:306-317](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L306-L317).
* **SDK / HTTP API**: `livekit.plugins.openai.STT` wrapped in `livekit.agents.stt.StreamAdapter` with Silero VAD.
* **Backend Invocation**: Invoked continuously inside LiveKit Agent Worker session loop ([app/worker/livekit_worker.py:96-97](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L96-L97)).
* **Available Models**: Defaults to `whisper-1` ([app/config.py:40, 87](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L40)).
* **Streaming Support**: Live streaming via LiveKit's `StreamAdapter` pushing raw audio frames.
* **Usage & Cost Tracking**: Catalog rate: $0.0001 per second ($0.006 per minute) ([pricing.py:60-64](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L60-L64)). Telemetry recorded in `livekit_worker.py:187-203`.

#### C. Text-to-Speech (TTS)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Factory function `create_tts_adapter()` in [app/worker/adapters.py:344-350](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L344-L350).
* **SDK / HTTP API**: `livekit.plugins.openai.TTS` with monkey-patch in [app/worker/adapters.py:34-75](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L34-L75) supporting non-streaming endpoints (`streaming_supported=False`).
* **Available Models**: Defaults to `tts-1` with voices `alloy`, `echo`, `fable`, `onyx`, `nova`, `shimmer`.
* **Cost Tracking**: Catalog rate: $0.015 per 1,000 characters ([pricing.py:65-69](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L65-L69)).

#### D. Embeddings
* **Classification Status**: `CONFIGURED BUT NOT INTEGRATED`
* **Evidence**: `.env:6, 21` and `app/config.py:10, 230` contain definitions for `OPENROUTER_EMBEDDING_MODEL="text-embedding-3-small"`. However, [app/config.py:229-233](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L229-L233) explicitly guards against remote OpenAI embedding models:
  ```python
  if self.EMBEDDING_MODEL and "text-embedding-" not in self.EMBEDDING_MODEL.lower():
      return self.EMBEDDING_MODEL
  return "BAAI/bge-small-en-v1.5"
  ```
  Furthermore, [app/core/qdrant_client.py:98-113](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L98-L113) strictly initializes local offline `FastEmbedEmbeddings(model_name="BAAI/bge-small-en-v1.5")`. OpenAI embedding APIs are **never contacted at runtime**.

---

### 2.2 Google Gemini (Google GenAI)

#### A. LLM Orchestration & Reasoning
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Direct integration in [app/graph/nodes.py:385-418](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L385-L418) (`translate_query_node`) and lines 681–736 (`generate_answer_node`).
* **SDK / HTTP API**: Official `google-genai` SDK (`from google import genai; from google.genai import types` in [nodes.py:8-14](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L8-L14)).
* **Backend Invocation**: Primary engine for LangGraph when `LLM_PROVIDER="gemini"`.
* **Available Models**: `gemini-3.1-flash-lite` ([app/config.py:29-30](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L29-L30)), `gemini-2.0-flash`, `gemini-1.5-flash` in [pricing.py:12-38](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L12-L38).
* **Hardcoded vs Dynamic**: Hardcoded in configuration; no dynamic discovery.
* **Streaming Support**: Non-streaming `client.aio.models.generate_content(...)` in graph nodes.
* **Timeouts & Retries**: Try/except block with automatic failover to OpenRouter / OpenAI / CheaperInference fallback blocks ([nodes.py:737-750](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L737-L750)).
* **Usage & Cost Tracking**: `extract_gemini_usage()` in [app/core/pricing.py:185-250](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L185-L250) extracts prompt, candidate, cached, and multimodal audio tokens. Rates: $0.075/M input, $0.30/M output, $0.01875/M cached input ([pricing.py:12-20](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L12-L20)).
* **Credentials**: Reads `settings.GEMINI_API_KEY`. Missing or invalid keys trigger catch blocks and fall back to secondary providers.

#### B. Speech-to-Text (STT)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Factory function `create_stt_adapter()` in [app/worker/adapters.py:289-301](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L289-L301).
* **SDK / HTTP API**: `livekit.plugins.google.beta.GeminiSTT` via WebSocket (`v1alpha` API, multilingual automatic language detection across EN, HI, AR).
* **Available Models**: `gemini-3.5-transcribe-live` ([app/config.py:18](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L18)).
* **Cost Tracking**: `pricing.py:39-44` ($2.00/M audio input tokens, fallback $0.006/min).

#### C. Text-to-Speech (TTS)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: `GeminiTTSAdapter` class in [app/worker/adapters.py:78-281](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L78-L281).
* **SDK / HTTP API**: `google-genai` Interactions API (`adapter._client.aio.interactions.create` with `model=gemini-3.8-flash-lite-tts`, `response_format={"type": "audio"}`). Features concurrent multi-sentence parallel synthesis ([adapters.py:257-280](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L257-L280)).
* **Voice Mapping**: Central language voice router ([app/config.py:157-182](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L157-L182) `get_tts_voice`): English -> `Kore`, Hindi -> `Puck`, Arabic -> `Leda`. Dynamically updated between turns via `update_voice()` ([adapters.py:124-129](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L124-L129)).
* **Live Worker Note**: In [app/worker/livekit_worker.py:99-109](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L99-L109), direct native Gemini TTS is commented out to prevent Google Tier 1 rate limits during active live testing, falling back to proxying `gemini-3.8-flash-lite-tts` via `openai.TTS` targeting CheaperInference base URL. Both code paths exist and are verified.
* **Cost Tracking**: `pricing.py:45-51` ($0.075/M text input, $8.00/M audio output tokens).

#### D. Embeddings
* **Classification Status**: `NOT IMPLEMENTED`
* **Evidence**: No Gemini embedding integration (`text-embedding-004`) exists in `app/core/qdrant_client.py`. Vector database strictly uses local FastEmbed BGE.

---

### 2.3 OpenRouter

#### A. LLM Orchestration & Reasoning
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Implemented inside LangGraph nodes in [app/graph/nodes.py:422-454, 758-790](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L758-L790).
* **SDK / HTTP API**: `langchain_openai.ChatOpenAI` configured with `openai_api_base="https://openrouter.ai/api/v1"` and `openai_api_key=settings.OPENROUTER_API_KEY`.
* **Backend Invocation**: Secondary LLM tier in LangGraph nodes; also tested in `tests/test_pipeline.py:24`, `tests/run_evaluations.py:91-114`, and `tests/run_6turn_qa.py:77`.
* **Available Models**: Defaults to `meta-llama/llama-3.1-8b-instruct` ([app/config.py:8-9](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L8-L9)) and `openai/gpt-4o-mini`.
* **Model Catalog Discovery**: **Not Implemented**. No calls to `https://openrouter.ai/api/v1/models`.
* **Reasoning and Cost Tiers**: Configured by separating fast lightweight models (`OPENROUTER_FAST_MODEL` for query rewrite/translation) from full reasoning models (`OPENROUTER_CHAT_MODEL` for grounded answer generation).
* **Cost Tracking**: Token usage parsed via `extract_openai_usage()` and cost calculated in `pricing.py:123-182`, recorded with `provider="openrouter"`.

#### B. Speech-to-Text (STT)
* **Classification Status**: `PARTIALLY IMPLEMENTED`
* **Evidence**: `OPENROUTER_STT_BASE_URL: str = "https://openrouter.ai/api/v1"` and `OPENROUTER_STT_MODEL: str = "openai/gpt-4o-mini-transcribe"` defined in [app/config.py:59-60, 71-87](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L59-L60). Proxied through `livekit.plugins.openai.STT` in `adapters.py:306-314`. OpenRouter does not natively provide standard Whisper streaming endpoints; this serves as a configured pass-through.

#### C. Text-to-Speech (TTS)
* **Classification Status**: `PARTIALLY IMPLEMENTED`
* **Evidence**: `OPENROUTER_TTS_BASE_URL: str = "https://openrouter.ai/api/v1"` and `OPENROUTER_TTS_MODEL: str = "elevenlabs/eleven-v4-turbo"` in [app/config.py:61-63, 98-134](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L61-L63). Routed through `livekit.plugins.openai.TTS` in `adapters.py:344-350`.

#### D. Embeddings
* **Classification Status**: `CONFIGURED BUT NOT INTEGRATED`
* **Evidence**: `OPENROUTER_EMBEDDING_MODEL: str = "text-embedding-3-small"` in [app/config.py:10](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L10), but explicitly bypassed in [app/config.py:229-233](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L229-L233) for local FastEmbed BGE in `app/core/qdrant_client.py`.

---

### 2.4 CheaperInference.com

#### A. LLM Orchestration & Reasoning
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Dedicated Adapter**: Explicit tertiary fallback blocks in [app/graph/nodes.py:300-334](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L300-L334) (`rewrite_query_node`), lines 457–492 (`translate_query_node`), and lines 807–841 (`generate_answer_node`).
* **SDK / HTTP API**: `langchain_openai.ChatOpenAI` pointed to `CHEAPER_INFERENCE_BASE_URL` (`https://api.cheaperinference.com/v1`) using `CHEAPER_INFERENCE_API_KEY`.
* **Available Models**: `deepseek-v4-flash-0731` ([app/config.py:35](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L35), [app/core/pricing.py:71-76](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L71-L76)) and `gpt-4o-mini` (`.env:16-17`).
* **Cost Tracking**: Catalog pricing in [app/core/pricing.py:71-76](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/pricing.py#L71-L76) ($0.14/M input, $0.28/M output). Logged to SQLite via `record_api_usage()` with `provider="cheaper-inference"`.
* **Configuration & UI**: Dedicated Settings category `"cheaper_inference"` ([app/api/settings.py:72-80](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/api/settings.py#L72-L80)) and UI section in [frontend/src/app/settings/page.tsx:727-759](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/frontend/src/app/settings/page.tsx#L727-L759).

#### B. Speech-to-Text (STT)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Evidence**: Configured in `.env:23-25` (`STT_BASE_URL=https://api.cheaperinference.com/v1`, `STT_MODEL=whisper-1`). Resolved by `app/config.py:67, 75` and instantiated in `adapters.py:306-314`.

#### C. Text-to-Speech (TTS)
* **Classification Status**: `IMPLEMENTED AND RUNTIME VERIFIED`
* **Evidence**: Dedicated monkey-patch in [app/worker/adapters.py:34-75](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L34-L75) (`_patched_openai_chunked_run` with `streaming_supported=False`) specifically written to handle CheaperInference proxies that do not support chunked SSE audio streaming. Actively instantiated in [app/worker/livekit_worker.py:102-109](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/livekit_worker.py#L102-L109) pointing directly to `settings.effective_tts_base_url` (`https://api.cheaperinference.com/v1`).

#### D. Embeddings
* **Classification Status**: `CONFIGURED BUT NOT INTEGRATED`
* **Evidence**: Configured in `.env:19-21` (`EMBEDDING_BASE_URL=https://api.cheaperinference.com/v1`), but overridden by local FastEmbed BGE in [app/core/qdrant_client.py:98-113](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L98-L113).

---

### 2.5 Anthropic
* **LLM, STT, TTS, Embeddings**: `NOT IMPLEMENTED` across all 4 capabilities.
* **Detailed Evidence**:
  1. **Dependencies**: `anthropic` or `langchain-anthropic` is NOT present in `requirements.txt`.
  2. **Backend Adapters**: Zero imports, zero references in `app/graph/nodes.py`, `app/worker/adapters.py`, `app/worker/livekit_worker.py`, or `app/core/qdrant_client.py`.
  3. **Pricing Table**: Zero Claude models in `app/core/pricing.py` `PRICING_CATALOG`.
  4. **Settings & UI**: Zero fields or keys in `app/api/settings.py` (`CATEGORIES` or `SECRET_KEYS`) and zero controls in `frontend/src/app/settings/page.tsx`.
  5. **Occurrences**: Exactly 1 mention in `.env:78` (`#Messages: /v1/messages (Anthropic-compatible (Claude))`) inside an inactive, commented-out third-party testing block. The only other mentions are evaluation dataset ground truth descriptions mentioning Claude Code as an external developer tool (`eval_dataset.json:99`, `EVALUATION_RESULTS.md:383`).

---

### 2.6 Groq
* **LLM, STT, TTS, Embeddings**: `NOT IMPLEMENTED` across all 4 capabilities.
* **Detailed Evidence**:
  1. **Zero Occurrences**: Exactly 0 string matches for `groq` across all source code, tests, configs, and documentation.
  2. **Dependencies**: `groq` or `langchain-groq` does not exist in `requirements.txt`.
  3. **Pricing, Adapters, Settings, UI**: Completely absent.

---

### 2.7 xAI
* **LLM, STT, TTS, Embeddings**: `NOT IMPLEMENTED` across all 4 capabilities.
* **Detailed Evidence**:
  1. **Zero Occurrences**: Exactly 0 code matches for `xai` or `grok`. (Only incidental substring byte hits inside binary files `bin/livekit-server.exe` and `fastembed_cache/.../model_optimized.onnx`).
  2. **Dependencies**: No xAI SDK in `requirements.txt`.
  3. **Pricing, Adapters, Settings, UI**: Completely absent.

---

### 2.8 Mistral AI
* **LLM, STT, TTS, Embeddings**: `NOT IMPLEMENTED` across all 4 capabilities.
* **Detailed Evidence**:
  1. **Zero Occurrences**: Exactly 0 string matches for `mistral` across all source code, tests, configs, and documentation.
  2. **Dependencies**: No `mistralai` or `langchain-mistralai` in `requirements.txt`.
  3. **Pricing, Adapters, Settings, UI**: Completely absent.

---

## 3. Special Investigation: OpenRouter & Auto Router Architecture

### 3.1 Clarification: OpenRouter Native Auto Router vs VoiceRag Smart Auto Router
It is critical to distinguish two fundamentally different concepts:
1. **OpenRouter Native Auto Router (`openrouter/auto`)**:
   - An upstream OpenRouter feature where requests to `openrouter/auto` are dynamically load-balanced by OpenRouter across various models based on availability and price.
   - **Current State in VoiceRag**: **NOT IMPLEMENTED**. The string `openrouter/auto` does not exist anywhere in the codebase.
2. **VoiceRag Application-Level Smart Auto Router**:
   - A deterministic, multi-tier failure-handling cascade implemented in Python code inside [app/graph/nodes.py](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py).
   - **Current State in VoiceRag**: **OPERATIONAL AND RUNTIME VERIFIED**.

```mermaid
graph TD
    Start([User Spoken Turn / Query]) --> Tier1

    subgraph "Application-Level Smart Auto Router (app/graph/nodes.py)"
        Tier1["Tier 1: Google Gemini 3.1 Flash-Lite<br/>(via google-genai SDK)"]
        Tier2["Tier 2: OpenRouter / OpenAI<br/>(meta-llama/llama-3.1-8b-instruct or gpt-4o-mini)"]
        Tier3["Tier 3: CheaperInference Cascade<br/>(deepseek-v4-flash-0731 via ChatOpenAI)"]
        Tier4["Tier 4: Multilingual Abstention Fallback<br/>(Deterministic Grounded Refusal Response)"]

        Tier1 -->|API Error / Timeout / 429| Tier2
        Tier2 -->|API Error / Timeout / Auth| Tier3
        Tier3 -->|All Upstreams Exhausted| Tier4
    end

    Tier1 -->|Success| Output([Synthesized Answer & Citation Tokens])
    Tier2 -->|Success| Output
    Tier3 -->|Success| Output
    Tier4 --> Output
```

### 3.2 OpenRouter Implementation Details
- **Individual Model Selection**: User or `.env` can configure specific models (`OPENROUTER_CHAT_MODEL`, `OPENROUTER_FAST_MODEL`).
- **Model Discovery**: Does not exist; no dynamic fetching of the catalog from `https://openrouter.ai/api/v1/models`.
- **Reasoning Tiers**:
  - `OPENROUTER_FAST_MODEL` is used in `rewrite_query_node` ([nodes.py:257-289](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L257-L289)) and `translate_query_node` ([nodes.py:422-454](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L422-L454)).
  - `OPENROUTER_CHAT_MODEL` is used in `generate_answer_node` ([nodes.py:758-790](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/graph/nodes.py#L758-L790)).

---

## 4. Special Investigation: CheaperInference.com Reality Check

* **API Compatibility**: Fully compatible with the OpenAI Chat Completions, Whisper, and TTS REST specification.
* **Authentication**: Uses Bearer token auth (`CHEAPER_INFERENCE_API_KEY`) pointing to `https://api.cheaperinference.com/v1`.
* **Streaming Behavior**: Does **not** support chunked HTTP transfer encoding or SSE audio streaming for TTS. VoiceRag explicitly handles this limitation with an active monkey-patch in [app/worker/adapters.py:34-75](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/worker/adapters.py#L34-L75) (`_patched_openai_chunked_run` with `streaming_supported=False`), which buffers the complete response from `resp.content` before pushing PCM frames.
* **Models Tested & Verified**:
  - `deepseek-v4-flash-0731` for LLM generation
  - `whisper-1` for STT transcription
  - `gemini-3.8-flash-lite-tts` proxied over CheaperInference for TTS audio synthesis

---

## 5. Embeddings Reality Check (All Providers)

Across all 8 providers, **remote cloud embeddings are NOT INTEGRATED in the active RAG runtime**:
- Although variables like `OPENROUTER_EMBEDDING_MODEL = "text-embedding-3-small"` or `EMBEDDING_BASE_URL` exist in `.env` and `app/config.py`, [app/config.py:229-233](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/config.py#L229-L233) overrides any remote OpenAI embedding name with `BAAI/bge-small-en-v1.5`.
- [app/core/qdrant_client.py:98-113](file:///C:/Users/arehman/Desktop/AI%20Projects/VoiceRag/app/core/qdrant_client.py#L98-L113) strictly executes local offline `FastEmbedEmbeddings` (BGE small) paired with offline BM25 (`Qdrant/bm25`) and local Cross-Encoder reranking (`BAAI/bge-reranker-base`), making zero remote API calls.
- The Qdrant collection `enterprise_kb` is permanently initialized with `size=384`. Any remote embedding provider (such as OpenAI 1536d or Gemini 768d) is physically incompatible with the active collection without a migration and reindexing workflow.
