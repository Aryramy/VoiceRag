# Technology Stack Specification & Bill of Materials

**Document Type**: Technical Architecture & Stack Audit  
**System Name**: VoiceRag  
**Verification Date**: November 15, 2026  
**Auditor**: Senior Software Architect  
**Validation Standard**: Inspected against installed virtual environment, `package.json`, and active runtime imports.  

---

## 1. Master Technology Stack Table

| Category | Technology | Version | Purpose in Platform | Actual Implementation | Execution Model | License / Provider |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Frontend Framework** | **Next.js** | `14.2.0` | React web application framework (App Router) | Serves web UI on port 3000, handles API proxy routes | Local Node.js process | MIT (Open Source) |
| **Frontend UI Library** | **React / React-DOM** | `18.2.0` | Reactive component tree rendering | Manages UI state, drag-drop, visualizers, and tabs | Browser client-side | MIT (Open Source) |
| **WebRTC Client** | **LiveKit Client SDK** | `livekit-client 2.5.0` | Browser WebRTC peer connection | Streams mic audio (Opus) to LiveKit server and receives agent audio | Browser client-side | Apache 2.0 |
| **WebRTC React Hooks** | **LiveKit Components React**| `2.6.0` | Audio rendering and spectrum visualization | Powers `RoomAudioRenderer` and `BarVisualizer` | Browser client-side | Apache 2.0 |
| **Token Generator (UI)** | **LiveKit Server SDK** | `2.6.0` | Next.js server-side JWT join token generation | Mints WebRTC room join tokens in `/api/token/route.ts` | Local Node.js process | Apache 2.0 |
| **Styling & Icons** | **Tailwind CSS + Lucide** | Tailwind `3.4.0`, Lucide `0.350.0` | Utility CSS & modern SVG UI icons | Radial dark gradient UI styling and icon sets | Static assets in build | MIT (Open Source) |
| **File Drag & Drop** | **react-dropzone** | `14.2.3` | User-space drag-and-drop file upload | Client file picker restricted to `.pdf`, `.txt`, `.md` | Browser client-side | MIT (Open Source) |
| **Backend API Framework**| **FastAPI** | `0.162.2` (spec `>=0.110.0`) | High-performance asynchronous REST gateway | Serves `/health`, `/upload`, `/chat`, `/sessions`, `/internal-search` on port 8000 | Local Python process | MIT (Open Source) |
| **ASGI Web Server** | **Uvicorn** | `0.54.0` | Asynchronous server gateway interface | Runs FastAPI server with reload support | Local Python process | BSD (Open Source) |
| **Data Validation** | **Pydantic / Pydantic-Settings** | `2.14.3` / `2.16.2` | Schema enforcement and environment loading | Validates HTTP payloads and parses `.env` configurations | In-process Python | MIT (Open Source) |
| **RAG Orchestrator** | **LangGraph** | `1.2.20` | Stateful cyclic multi-agent graph execution | Manages state machine: query rewrite → retrieve → generate | In-process Python | MIT (Open Source) |
| **Graph Checkpointer** | **langgraph-checkpoint-sqlite** | `3.1.3` (plus in-memory `MemorySaver`) | State machine session thread persistence | Preserves LangGraph execution state per session ID | In-process SQLite | MIT (Open Source) |
| **LLM Core Abstraction**| **langchain-core** | `1.7.6` | Prompt templates, message objects, runnables | `HumanMessage`, `AIMessage`, `SystemMessage` representation | In-process Python | MIT (Open Source) |
| **OpenAI/OpenRouter Driver** | **langchain-openai** | `1.7.4` | LangChain wrapper for OpenAI-compatible LLM endpoints | Calls OpenRouter/OpenAI fallback inference APIs | In-process Python | MIT (Open Source) |
| **Primary LLM / STT / TTS** | **google-genai** | `3.1.0` | Native Google Gemini API client SDK | Powers Gemini 3.1 Flash-Lite, STT 3.5 Transcribe Live, and TTS 3.8 Flash-Lite | External Cloud API | Apache 2.0 (Google) |
| **Vector Database Engine** | **Qdrant (Embedded)** | `qdrant-client 1.20.0` | High-dimensional vector indexing and search | Embedded on-disk storage (`./qdrant_storage`), Cosine metric | Local disk / User-space | Apache 2.0 |
| **Local Embedding Engine**| **FastEmbed (ONNX)** | `0.9.1` via `onnxruntime 1.31.1` | Local offline dense vector embedding computation | Runs `BAAI/bge-small-en-v1.5` (384 dimensions) on local CPU | Local CPU offline | Apache 2.0 (Qdrant) |
| **Embedding Model** | **BAAI/bge-small-en-v1.5** | ONNX quantized checkpoint on disk | 384-dimensional text embedding model | Cached in `./models/fastembed_cache/bge-small-en-v1.5/` | Local file cache | Apache 2.0 (BAAI) |
| **WebRTC Media Server** | **LiveKit Server** | `v1.13.11` (Standalone Win64 binary) | Low-latency WebRTC audio routing & SFU | Native binary in `./bin/livekit-server.exe` listening on port 7880 | Standalone executable | Apache 2.0 (LiveKit) |
| **Voice Agent Framework**| **livekit-agents** | `1.8.11` | Python agent worker connecting to LiveKit room | Manages room sessions, participant hooks, turn audio buffers | Local Python process | Apache 2.0 |
| **Voice Activity Detection** | **livekit-plugins-silero** | `1.8.11` (Silero VAD) | Neural edge voice activity detection | Detects speech start, endpointing, and user barge-in | Local CPU inference | MIT (Silero Team) |
| **Google LiveKit Plugin**| **livekit-plugins-google**| `1.8.11` | LiveKit Google Cloud / Gemini voice integration | Integrates Gemini STT stream adapter | In-process Python | Apache 2.0 |
| **OpenAI LiveKit Plugin**| **livekit-plugins-openai**| `1.8.11` | LiveKit OpenAI integration | Fallback STT/TTS adapter drivers | In-process Python | Apache 2.0 |
| **Relational Database** | **SQLite 3 via aiosqlite** | `aiosqlite 0.22.1` / SQLite `3.45+` | Relational metadata, session logs & chat history | Database at `./app.db` with Write-Ahead Logging (`WAL`) enabled | Local disk file | Public Domain |
| **PDF Extraction Engine**| **pypdf** | `7.0.0` | Native PDF document text parsing | Extracts text streams from uploaded PDF pages | In-process Python | BSD-3-Clause |
| **Multipart Parsing** | **python-multipart** | `0.0.33` | Form data and file upload parsing in FastAPI | Handles multipart form file stream transfers | In-process Python | Apache 2.0 |
| **Async HTTP Client** | **httpx** | `0.28.1` | Asynchronous HTTP client with connection pooling | Powers inter-process internal search proxying | In-process Python | BSD-3-Clause |
| **Testing Infrastructure**| **pytest** | `9.2.0` | Unit, integration, and pre-flight regression suite | Automated tests in `./tests/` directory | Local CLI runner | MIT (Open Source) |

---

## 2. Model Bill of Materials (BOM)

### Primary Configured Models

1. **Reasoning & Chat LLM**:
   - **Model Identifier**: `gemini-3.1-flash-lite` (via Google GenAI API)
   - **Role**: Query rewriting, prompt grounding, answer generation, script transliteration
   - **Parameter Size / Class**: High-efficiency multimodal frontier model
   - **Temperature**: $0.0$ (Query rewrite & transliteration), $0.1$ (Answer generation)
   - **Hosting**: Google Cloud Managed API

2. **Speech-to-Text (STT)**:
   - **Model Identifier**: `gemini-3.5-transcribe-live` (via LiveKit Google plugin)
   - **Role**: Real-time streaming transcription of participant audio
   - **Language Support**: Automatic multi-language detection (English, Hindi, Arabic)
   - **Hosting**: Google Cloud Managed Audio Stream

3. **Text-to-Speech (TTS)**:
   - **Model Identifier**: `gemini-3.8-flash-lite-tts` (via Google GenAI Interactions API)
   - **Role**: Low-latency conversational audio synthesis
   - **Configured Voice Personas**:
     - English: `Kore`
     - Hindi / Hinglish: `Puck`
     - Arabic: `Leda`
   - **Hosting**: Google Cloud Managed Audio Stream

4. **Embedding Model**:
   - **Model Identifier**: `BAAI/bge-small-en-v1.5`
   - **Architecture**: 384-dimensional dense transformer embedding
   - **Runtime**: ONNX Runtime CPU (`model_optimized.onnx`) via FastEmbed
   - **Hosting**: **100% Local Offline** (`./models/fastembed_cache/bge-small-en-v1.5/`)
   - **Network Dependency**: **Zero** (no cloud API calls, zero external bandwidth)

---

## 3. Fallback Providers & Cascade Configuration

The platform contains a built-in provider fallback matrix configured in [app/config.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/config.py):

| Capability | Primary Route | Secondary Fallback | Tertiary Fallback | Trigger Condition |
| :--- | :--- | :--- | :--- | :--- |
| **Chat / Reasoning** | Google Gemini (`gemini-3.1-flash-lite`) | OpenRouter (`meta-llama/llama-3.1-8b-instruct`) | CheaperInference (`deepseek-v4-flash-0731`) | Absence of Gemini key, network error, or rate limit |
| **Query Rewriting** | Google Gemini Flash | OpenRouter Llama 3.1 8B | CheaperInference DeepSeek Flash | Primary call exception |
| **STT (Speech-to-Text)**| Google Gemini 3.5 Transcribe Live | OpenAI / OpenRouter Whisper (`whisper-1`) | CheaperInference Whisper | `STT_PROVIDER != "gemini"` or missing Gemini key |
| **TTS (Text-to-Speech)**| Google Gemini 3.8 Flash-Lite TTS | OpenAI TTS (`tts-1`, voice `alloy`) | ElevenLabs Multilingual (`eleven-multilingual-v2`) | `TTS_PROVIDER != "gemini"` or missing Gemini key |
| **Embeddings** | Local FastEmbed BGE (384-dim) | Invariant (runs locally) | Invariant (runs locally) | Completely local, no network dependency |

---

## 4. Installed Packages vs. Actively Used Dependencies

To ensure architectural clarity, the table below highlights packages present in the environment versus their actual application usage:

| Package | Status in App | Evidence / Code References |
| :--- | :--- | :--- |
| `fastapi`, `uvicorn`, `pydantic` | **Actively Used** | [app/main.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/main.py), [app/config.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/config.py) |
| `langgraph`, `langchain-core` | **Actively Used** | [app/graph/workflow.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/workflow.py), [app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py) |
| `qdrant-client` | **Actively Used** | [app/core/qdrant_client.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/qdrant_client.py) (embedded mode) |
| `fastembed`, `onnxruntime` | **Actively Used** | [app/core/qdrant_client.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/qdrant_client.py#L146) (local BGE-small embeddings) |
| `livekit-agents`, `livekit-api` | **Actively Used** | [app/worker/livekit_worker.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/livekit_worker.py), [app/main.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/main.py#L6) |
| `livekit-plugins-silero` | **Actively Used** | [app/worker/livekit_worker.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/livekit_worker.py#L91) (Silero VAD) |
| `livekit-plugins-google`, `google-genai` | **Actively Used** | [app/worker/adapters.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/adapters.py), [app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py) |
| `pypdf` | **Actively Used** | [app/api/upload.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/api/upload.py#L5) (PDF parsing) |
| `aiosqlite` | **Actively Used** | [app/core/database.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/database.py) (asynchronous SQLite) |
| `langchain-community` | **Actively Used (Deprecated)** | Loaded in `app/core/qdrant_client.py` for `FastEmbedEmbeddings` wrapper. Emits deprecation warning during tests. |
| `sqlite-vec` | **Installed / Inactive** | Present in `.venv` as a transitive dependency; Qdrant embedded is used directly rather than raw sqlite-vec. |
| `pillow`, `av` | **Transitive Dependency** | Installed as dependencies for image/audio handling in LiveKit and FastEmbed. |

---

## 5. External Services & Paid API Footprint

| Service | Protocol / Port | Required Credentials | Pricing / Commercial Footprint | Data Egress |
| :--- | :--- | :--- | :--- | :--- |
| **Google Gemini API** | HTTPS (REST/gRPC) | `GEMINI_API_KEY` | Paid / Tiered API pricing per 1M tokens / audio minute | Sends user queries & prompt context to Google Cloud |
| **OpenRouter / OpenAI** *(Fallback)* | HTTPS (REST) | `OPENROUTER_API_KEY` | Paid API usage (tokens) | Only engaged if Gemini fails or is unconfigured |
| **CheaperInference** *(Fallback)* | HTTPS (REST) | `CHEAPER_INFERENCE_API_KEY` | Paid API usage (tokens) | Only engaged if upstream providers fail |
| **LiveKit Signaling Server** | TCP `7880` (WebRTC) | `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | **Zero ($0.00)**. Runs local open-source standalone server executable. | Localhost only (`127.0.0.1:7880`) |
| **FastEmbed Vector Embeddings** | None (Local CPU) | **None** | **Zero ($0.00)**. Runs 100% on local machine CPU via ONNX. | **Zero Data Egress**. Stays on disk. |
| **Qdrant Vector Database** | Local disk I/O | **None** | **Zero ($0.00)**. Embedded local file storage. | **Zero Data Egress**. Stays on disk. |
| **SQLite Database** | Local disk I/O | **None** | **Zero ($0.00)**. Embedded file storage (`app.db`). | **Zero Data Egress**. Stays on disk. |

