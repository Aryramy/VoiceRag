# VoiceRag — Provider Capability Matrix

**Document Version**: 1.0.0  
**Status**: Ready for Owner Review  
**Date**: November 18, 2026  
**Target Path**: `docs/architecture/unified-configuration/PROVIDER_CAPABILITY_MATRIX.md`

---

## 1. Five-Level Provider Capability State Model

Every capability entry in the VoiceRag Unified Configuration system is governed by five discrete, verifiable states:

1. `provider_supported` (`bool`): The provider entity is recognized by the system registry and metadata catalog.
2. `adapter_supported` (`bool`): Concrete code exists in `app/` or `app/worker/` to format requests and parse responses for this capability.
3. `model_supported` (`bool`): The specific model ID is either explicitly cataloged in default definitions or dynamically validated via discovery.
4. `is_configured` (`bool`): All required configuration parameters (API key, base URL, organization ID) are populated via database or environment variables.
5. `runtime_tested` (`bool`): A live, non-mutating ping test has succeeded against the remote endpoint within the configured cache TTL (default: 300 seconds).

---

## 2. Master Capability Matrix (Phase 1 Providers)

| Provider | Capability | `provider_supported` | `adapter_supported` | `model_supported` | `is_configured` | `runtime_tested` | Evidence Label |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Google Gemini** | LLM | **Yes** | **Yes** (`ChatGoogleGenerativeAI`) | **Yes** (`gemini-2.5-flash`, `gemini-1.5-pro`) | **Yes** (`GEMINI_API_KEY`) | **Yes** (Evaluations & Chat) | `VERIFIED AT RUNTIME` |
| | STT | **No** | **No** (Direct STT adapter absent) | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | TTS | **Yes** | **Yes** (`GeminiTTSAdapter` in `adapters.py`) | **Yes** (`gemini-3.8-flash-lite-tts`) | **Yes** (`GEMINI_API_KEY`) | **No** (Commented out in worker) | `VERIFIED IN SOURCE` |
| | Embeddings | **Yes** | **Partial** (`GoogleGenerativeAIEmbeddings`) | **Yes** (`text-embedding-004`) | **Yes** (`GEMINI_API_KEY`) | **No** (Overridden by FastEmbed) | `VERIFIED IN SOURCE` |
| **OpenAI** | LLM | **Yes** | **Yes** (`ChatOpenAI`) | **Yes** (`gpt-4o`, `gpt-4o-mini`) | **No** (`OPENAI_API_KEY` ignored) | **No** (Zero direct API calls) | `VERIFIED BY TEST` |
| | STT | **Yes** | **Yes** (`openai.STT`) | **Yes** (`whisper-1`) | **No** (Proxied to CheaperInference) | **No** (No direct OpenAI test) | `VERIFIED IN SOURCE` |
| | TTS | **Yes** | **Yes** (`openai.TTS`) | **Yes** (`tts-1`, `tts-1-hd`) | **No** (Proxied to CheaperInference) | **No** (No direct OpenAI test) | `VERIFIED IN SOURCE` |
| | Embeddings | **Yes** | **Partial** (`OpenAIEmbeddings`) | **Yes** (`text-embedding-3-small`) | **No** (Hardcoded to FastEmbed) | **No** (Zero direct API calls) | `VERIFIED IN SOURCE` |
| **OpenRouter** | LLM | **Yes** | **Yes** (`ChatOpenAI` wrapper) | **Yes** (DeepSeek, Llama, Qwen) | **Yes** (`OPENROUTER_API_KEY`) | **Yes** (Evaluator & Chat) | `VERIFIED AT RUNTIME` |
| | STT | **No** | **No** (Upstream pass-through only) | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | TTS | **No** | **No** (Upstream pass-through only) | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | Embeddings | **No** | **No** | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| **CheaperInference** | LLM | **Yes** | **Yes** (`ChatOpenAI` fallback) | **Yes** (`deepseek-v4-flash-0731`) | **Yes** (`CHEAPER_INFERENCE_API_KEY`) | **Yes** (Fallback in graph) | `VERIFIED AT RUNTIME` |
| | STT | **Yes** | **Yes** (`openai.STT` wrapper) | **Yes** (`whisper-1`) | **Yes** (`STT_API_KEY`) | **Yes** (Active live worker) | `VERIFIED AT RUNTIME` |
| | TTS | **Yes** | **Yes** (Monkey-patched `openai.TTS`) | **Yes** (`gemini-3.8-flash-lite-tts`) | **Yes** (`TTS_API_KEY`) | **Yes** (Active live worker) | `VERIFIED AT RUNTIME` |
| | Embeddings | **No** | **No** | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| **FastEmbed** | LLM | **No** | **No** | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | STT | **No** | **No** | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | TTS | **No** | **No** | **No** | **No** | **No** | `VERIFIED IN SOURCE` |
| | Embeddings | **Yes** | **Yes** (`FastEmbedEmbeddings` in Qdrant) | **Yes** (`BAAI/bge-small-en-v1.5`) | **Yes** (Local ONNX, no key needed) | **Yes** (Active retrieval store) | `VERIFIED AT RUNTIME` |

---

## 3. Deep-Dive Provider Specifications

### 1. Google Gemini
* **Supported Capabilities**: LLM, TTS, Embeddings (LLM and TTS actively coded).
* **Adapter Implementations**:
  * LLM: `langchain_google_genai.ChatGoogleGenerativeAI` (`app/graph/nodes.py:754`).
  * TTS: `app.worker.adapters.GeminiTTSAdapter` (`app/worker/adapters.py:78-281`).
* **Dynamic Discovery**:
  * Endpoint: Google GenAI Client SDK `client.models.list()`.
  * Filtering: Models with `"generateContent"` capability for LLM; `"speech"` capability for TTS.
* **Health Check & Latency Ping**:
  * Endpoint: `POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent`.
  * Payload: `{"contents": [{"parts": [{"text": "ping"}]}], "generationConfig": {"maxOutputTokens": 1}}`.
* **Streaming Support**:
  * LLM: Native bidirectional server-sent events (`stream=True`). Supported.
  * TTS: Multi-sentence async streaming implemented via `GeminiTTSAdapter`.
* **Rate Limits & Operational Quirks**:
  * **Critical Limitation**: Native `GeminiTTSAdapter` encountered Google Cloud Tier 1 quota exhaustion (RPM/TPM limits) in development (`VERIFIED IN SOURCE: livekit_worker.py:100`).
* **Language Support**:
  * English (`en`): Full native support.
  * Hindi (`hi`): Full native support; handles Devanagari and Roman Hinglish.
  * Arabic (`ar`): Full native support; standard Arabic dialects.
* **Cost Tracking**: Tracked in `app/core/pricing.py` and saved to `api_usage_records`.

---

### 2. OpenAI
* **Supported Capabilities**: LLM, STT, TTS, Embeddings (Client SDKs available; direct execution unverified).
* **Adapter Implementations**:
  * LLM: `langchain_openai.ChatOpenAI`.
  * STT: `livekit.plugins.openai.STT`.
  * TTS: `livekit.plugins.openai.TTS`.
* **Dynamic Discovery**:
  * Endpoint: `GET https://api.openai.com/v1/models` (requires `Authorization: Bearer <OPENAI_API_KEY>`).
* **Health Check & Latency Ping**:
  * LLM: `POST https://api.openai.com/v1/chat/completions` (`{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}`).
  * STT: `POST https://api.openai.com/v1/audio/transcriptions` (0.5s silent WAV).
  * TTS: `POST https://api.openai.com/v1/audio/speech` (`{"model": "tts-1", "input": "test", "voice": "alloy"}`).
* **Streaming Support**:
  * LLM: Native SSE chunk streaming.
  * STT: Chunked audio streaming supported via LiveKit plugin.
  * TTS: Chunked chunk-transfer-encoded MP3/PCM supported.
* **Rate Limits & Operational Quirks**:
  * **Configuration Bug**: `OPENAI_API_KEY` was completely omitted from `app/config.py` `Settings`, causing it to be silently discarded from `.env` due to Pydantic `extra="ignore"` (`VERIFIED IN SOURCE`).
* **Language Support**:
  * English (`en`): Excellent.
  * Hindi (`hi`): Supported for LLM and Whisper STT; TTS pronunciation of Roman Hinglish can sound anglicized.
  * Arabic (`ar`): High accuracy in Whisper STT and modern LLM models.

---

### 3. OpenRouter
* **Supported Capabilities**: LLM (STT and TTS are proxy pass-throughs with poor local reliability).
* **Adapter Implementations**:
  * LLM: `langchain_openai.ChatOpenAI(openai_api_base="https://openrouter.ai/api/v1")`.
* **Dynamic Discovery**:
  * Endpoint: `GET https://openrouter.ai/api/v1/models`.
  * Caching: Cached for 3600 seconds in memory to prevent rate limiting.
* **Health Check & Latency Ping**:
  * `POST https://openrouter.ai/api/v1/chat/completions` with 1-token output.
* **Streaming Support**: Native SSE chunk streaming.
* **Operational Quirks**:
  * Documented Windows TLS resets: `.env:13` explicitly notes Windows network TLS socket termination issues against `openrouter.ai`.
* **Language Support**: Depends entirely on underlying hosted model (e.g. DeepSeek, Qwen).

---

### 4. CheaperInference.com
* **Supported Capabilities**: LLM (as secondary fallback), STT (Whisper proxy), TTS (`gemini-3.8-flash-lite-tts` proxy).
* **Adapter Implementations**:
  * LLM: `ChatOpenAI(openai_api_base="https://api.cheaperinference.com/v1")`.
  * STT: `livekit.plugins.openai.STT(base_url="https://api.cheaperinference.com/v1")`.
  * TTS: Monkey-patched `livekit.plugins.openai.TTS` (`app/worker/adapters.py:34-75`).
* **Dynamic Discovery**:
  * Static curated catalog fallback. Endpoint `/v1/models` does not reliably return dynamic audio model metadata.
* **Health Check & Latency Ping**:
  * LLM: Chat completion against `deepseek-v4-flash-0731`.
  * TTS: Audio speech synthesis against `gemini-3.8-flash-lite-tts`.
* **Streaming Support**:
  * LLM: Supported.
  * STT: Batch polling / buffered WebSocket.
  * **TTS**: **NOT SUPPORTED**. The upstream server does not emit SSE chunked audio. Requires VoiceRag's custom non-streaming buffer patch (`streaming_supported=False`), which fetches the complete audio binary before emitting to LiveKit (`VERIFIED IN SOURCE`).
* **Language Support**:
  * English (`en`): Supported.
  * Hindi (`hi`): Supported; provides low-latency synthesis for `gemini-3.8-flash-lite-tts` with persona `Puck`.
  * Arabic (`ar`): Supported.

---

### 5. FastEmbed (Local)
* **Supported Capabilities**: Embeddings only (Dense & Sparse).
* **Adapter Implementations**:
  * `FastEmbedEmbeddings` in `app/core/qdrant_client.py:98-113`.
  * Dense Model: `BAAI/bge-small-en-v1.5` (384 dimensions).
  * Sparse Model: `Qdrant/bm25`.
* **Operational Invariant**:
  * Runs entirely local via ONNX Runtime. Zero API charges, zero network latency, zero credentials required (`VERIFIED AT RUNTIME`).
* **Language Support**:
  * Strong English performance; degrades on pure Arabic or complex Devanagari Hindi text (English-optimized embedding model).

---

## 4. Verification Evidence Standards Summary

All assertions in this matrix are derived directly from code and empirical test data:
* `VERIFIED IN SOURCE`: Code lines inspected in `app/config.py`, `app/worker/adapters.py`, `app/worker/livekit_worker.py`, and `app/core/qdrant_client.py`.
* `VERIFIED BY TEST`: Executed test suite (`tests/test_settings_api.py`) passing with 0 errors.
* `VERIFIED AT RUNTIME`: Production telemetry in `app.db` `api_usage_records` confirming operational call patterns.
