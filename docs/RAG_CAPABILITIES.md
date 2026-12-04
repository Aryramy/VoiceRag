# RAG Platform Capability & Feature Inventory

**Document Type**: Technical Capability & Feature Audit Report  
**System Name**: VoiceRag (Production Agentic Voice & Multimodal RAG Assistant)  
**Audit Date**: November 15, 2026  
**Auditor Role**: Senior Software Architect, Technical Product Analyst & QA Engineer  
**Verification Status**: Grounded via Static Analysis & Live Localhost Runtime Verification  

---

## 1. Executive Capability Summary

The VoiceRag platform is a low-latency, full-duplex, multimodal Retrieval-Augmented Generation (RAG) assistant designed for enterprise knowledge access. It combines real-time WebRTC conversational voice streaming, conversational text chat, dynamic document ingestion, local vector storage, and deterministic multi-turn state-graph orchestration.

| Dimension | Current Production Capability | Runtime Verification Status |
| :--- | :--- | :--- |
| **Interaction Modalities** | Dual-modal: Full-Duplex WebRTC Voice + REST/WebSocket Chat UI | ✅ Verified in test suites & live runtime |
| **Ingestion Pipeline** | PDF (`pypdf`), Plain Text (`.txt`), Markdown (`.md`) | ✅ Verified via `/api/upload` & background tasks |
| **Vector Storage** | Local embedded Qdrant (`./qdrant_storage`), zero Docker | ✅ Verified with Cosine distance indexing |
| **Embedding Engine** | Local offline `BAAI/bge-small-en-v1.5` via ONNX FastEmbed (384-dim) | ✅ Verified offline runtime (<25ms query embedding) |
| **RAG Orchestrator** | 3-step LangGraph State Machine (Rewrite → Retrieve → Generate) | ✅ Verified with SQLite thread checkpointing |
| **Multilingual Support** | Automatic language detection & mirroring for English, Hindi/Hinglish, Arabic | ✅ Verified across queries and prompt directives |
| **Voice Processing** | WebRTC Opus stream, Silero VAD barge-in, pre-recorded audio cues | ✅ Verified with <1ms acknowledgement dispatch |
| **Citation System** | Granular chunk citation tags `[chunk_id]` in chat & UI accordion; silent TTS stripping | ✅ Verified in both text UI and audio synthesis |

---

## 2. Detailed Feature Inventory by Category

### Category A: Knowledge Management & Ingestion

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **Document Uploads** | **Implemented & Verified** | Implemented via `POST /api/upload` in [app/api/upload.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/api/upload.py#L97-L115) and frontend [DocumentUploader.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/DocumentUploader.tsx). Handles file multipart streams asynchronously. |
| **Supported File Formats** | **Implemented & Verified** | Supported: `.pdf`, `.txt`, `.md`. Explicit format validation in `upload.py#L99-L101`. Unsupported formats (e.g., `.exe`, `.png`) return HTTP 400. |
| **Unsupported Formats (Word, Excel, HTML)** | **Not Implemented** | No parsers for `.docx`, `.xlsx`, `.csv`, `.html`, or `.pptx` exist in `requirements.txt` or `app/api/upload.py`. |
| **Multiple Document Management** | **Implemented & Verified** | Multiple files co-exist in vector storage. Vectors carry `source_file` and `chunk_index` in their payload. |
| **Knowledge Base Listing** | **Implemented & Verified** | `GET /api/documents` retrieves all recorded documents, chunk counts, statuses, and timestamps from SQLite table `uploaded_documents`. |
| **Document Deletion & Vector Purge** | **Implemented & Verified** | `DELETE /api/documents/{filename}` removes metadata from SQLite and deletes matching points from Qdrant via `FieldCondition(key="source_file", match=MatchValue(value=filename))` ([app/api/upload.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/api/upload.py#L122-L143)). |
| **Document Ingestion Status** | **Implemented & Verified** | Document status transitions: `processing` → `indexed` or `failed_*` stored in SQLite and displayed with real-time badges in UI [Sidebar.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/Sidebar.tsx#L100-L150). |
| **Document Metadata** | **Implemented & Verified** | Tracks `filename`, `chunk_count`, `status`, `uploaded_at`, `chunk_index`, and `source_file`. |

---

### Category B: Document Processing & Extraction

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **PDF Text Extraction** | **Implemented & Verified** | Native page-by-page text extraction using `pypdf.PdfReader` ([app/api/upload.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/api/upload.py#L48-L53)). |
| **Markdown / TXT Parsing** | **Implemented & Verified** | UTF-8 direct text reading with encoding error tolerance (`errors="ignore"`). |
| **OCR (Optical Character Recognition)**| **Not Implemented** | Scanned PDFs containing pure images cannot be extracted; no OCR library (such as Tesseract, EasyOCR, or Cloud Vision) is integrated. |
| **Table Extraction & Structure Modeling** | **Partially Implemented** | Tables in markdown files are preserved as text lines. Complex tabular layouts inside PDFs are flattened into linear text by `pypdf` without structural cell recognition. |
| **Text Chunking Strategy** | **Implemented & Verified** | Intelligent dual-mode chunker in [app/api/upload.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/api/upload.py#L15-L43):<br>1. Section-header splitting (`\n(?=##\s+)`) to maintain topical coherence.<br>2. Word-level sliding window fallback (350 words window, 50 words overlap). |
| **Deduplication** | **Partially Implemented** | Ingestion replaces points on document re-upload; Qdrant point IDs are UUIDs. Point deduplication exists during vector dimension migration routines ([app/core/qdrant_client.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/qdrant_client.py#L49-L64)). |
| **Data Cleaning** | **Implemented & Verified** | Empty lines and whitespace stripped. Pre-TTS pipeline cleans citation tags and applies language-specific phonetic smoothing rules ([app/worker/audio_pipeline.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/audio_pipeline.py)). |

---

### Category C: RAG, Retrieval & Vector Search

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **Embedding Generation** | **Implemented & Verified** | Offline local embeddings via FastEmbed ONNX runtime using model `BAAI/bge-small-en-v1.5` (384 dimensions). Prewarmed on startup ([app/core/qdrant_client.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/qdrant_client.py#L146-L162)). |
| **Vector Search Engine** | **Implemented & Verified** | Local embedded Qdrant (`qdrant-client>=1.8.0`, local file path `./qdrant_storage`) using Cosine similarity metric. |
| **Semantic Retrieval** | **Implemented & Verified** | Top-K retrieval (default $k=3$) with score evaluation against threshold. |
| **Strict Similarity Threshold Guard** | **Implemented & Verified** | Calibrated threshold (`FALLBACK_SCORE_THRESHOLD = 0.55`). If maximum similarity is below $0.55$, retrieval marks `is_context_relevant = False`, suppressing hallucinations ([app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py#L206-L222)). |
| **Keyword Search / BM25** | **Not Implemented** | Pure vector dense retrieval only. No sparse BM25 index or hybrid fusion algorithm is active. |
| **Post-Retrieval Reranking** | **Not Implemented** | Retrieved chunks are ordered by Qdrant cosine similarity. Cross-encoder rerankers (e.g. Cohere, BGE-Reranker) are not implemented in the live pipeline. |
| **Multi-Process Concurrency Proxy** | **Implemented & Verified** | Embedded Qdrant locks disk files to one OS process. When secondary worker cannot acquire disk lock, it automatically proxies retrieval through `POST http://127.0.0.1:8000/api/internal-search` via persistent HTTP keep-alive connection pool ([app/core/qdrant_client.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/core/qdrant_client.py#L280-L302)). |
| **Source Attribution** | **Implemented & Verified** | Granular per-chunk payload tracking: `chunk_id`, `source_file`, `chunk_index`, and `text`. Propagated to LLM and returned in API responses. |

---

### Category D: AI & Language Model Orchestration

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **LLM Provider Architecture** | **Implemented & Verified** | Primary provider: **Google Gemini** (`gemini-3.1-flash-lite`) via `google-genai` SDK. Secondary fallback: **OpenRouter** / **OpenAI** (`meta-llama/llama-3.1-8b-instruct` or `gpt-4o-mini`). Tertiary fallback: **CheaperInference** (`deepseek-v4-flash-0731`). Dynamic provider selection in [app/config.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/config.py). |
| **Query Rewriting Node** | **Implemented & Verified** | Transforms conversational and colloquial queries (including Hindi, Urdu, and Arabic) into English semantic search queries tailored for vector retrieval against the knowledge base ([app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py#L138-L205)). |
| **Grounded Answer Node** | **Implemented & Verified** | Synthesizes concise answers constrained to retrieved documents. Formatted with inline `[chunk_id]` tags ([app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py#L223-L407)). |
| **Hallucination Mitigation & Abstention** | **Implemented & Verified** | Strict system prompt rules instruct model to refuse when information is absent. Tested with out-of-domain questions (e.g. "Who won the FIFA World Cup in 1998?"), yielding polite abstention without hallucination. |
| **Conversation Memory** | **Implemented & Verified** | Two-tier memory: (1) In-memory `MemorySaver` thread checkpointing in LangGraph; (2) Persistent SQLite chat history table in `app.db` holding multi-turn dialogues across sessions. |
| **Multilingual Intent & Dialect Handling**| **Implemented & Verified** | Dynamic language detection regex and dictionary heuristics for English, Hindi/Urdu/Hinglish, and Modern Standard / Gulf / Qatari Arabic. Translates retrieved English context and mirrors response in detected language. |
| **Script Romanization** | **Implemented & Verified** | High-speed LLM pass transliterates Hindi/Urdu in Devanagari or Nastaliq script into Latin Roman Hinglish to ensure standard TTS engines pronounce it smoothly ([app/graph/nodes.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/graph/nodes.py#L86-L136)). Arabic script is strictly preserved. |

---

### Category E: Voice AI & WebRTC Pipeline

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **Full-Duplex WebRTC Streaming** | **Implemented & Verified** | Real-time audio streaming powered by LiveKit native Windows binary (`livekit-server.exe` v1.13.11) on port 7880, Opus audio encoding. |
| **Voice Activity Detection (VAD)** | **Implemented & Verified** | Local neural VAD using `livekit-plugins-silero` (Silero VAD) running in Python worker for speech start/stop boundary detection. |
| **Real-Time Edge Barge-In** | **Implemented & Verified** | Enabled via `TurnHandlingOptions(interruption={"enabled": True, "mode": "vad"})` in [app/worker/livekit_worker.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/livekit_worker.py#L102-L110). User speech immediately interrupts running TTS audio. |
| **Speech-to-Text (STT)** | **Implemented & Verified** | Primary: Google Gemini 3.5 Transcribe Live (`gemini-3.5-transcribe-live`) with automatic multilingual language detection. Fallback: OpenAI-compatible Whisper (`whisper-1` / `gpt-4o-mini-transcribe`). |
| **Text-to-Speech (TTS)** | **Implemented & Verified** | Primary: Google Gemini 3.8 Flash-Lite TTS (`gemini-3.8-flash-lite-tts`) via `google-genai` Interactions API. Fallback: OpenAI / ElevenLabs compatible TTS. |
| **Dynamic Multilingual Voice Mapping** | **Implemented & Verified** | Dynamic voice switching based on detected language:<br>- English (`en`): `Kore`<br>- Hindi/Hinglish (`hi`): `Puck`<br>- Arabic (`ar`): `Leda`<br>Implemented in [app/config.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/config.py#L146-L170) and [app/worker/adapters.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/adapters.py#L76-L81). |
| **Pre-Recorded Zero-Latency Acknowledgement** | **Implemented & Verified** | `AcknowledgementManager` caches 11 pre-recorded WAV clips in RAM (English: "One moment", Hindi: "Ek second", Arabic: "لحظة واحدة", and soft harmonic chimes). Dispatches to audio track in <1ms upon speech commitment while RAG reasoning runs concurrently, eliminating perceived waiting latency ([app/worker/acknowledgement.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/acknowledgement.py)). |
| **Silent Citation Stripping for TTS** | **Implemented & Verified** | Regex filter `strip_citations_for_tts()` strips all `[chunk_id]` tags and applies Hindi phonetic cleanup before passing text to TTS ([app/worker/audio_pipeline.py](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/app/worker/audio_pipeline.py)). |

---

### Category F: User Interface & Experience

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **Multimodal Dashboard** | **Implemented & Verified** | Next.js 14 App Router interface with responsive 3-way view switcher: **Workspace** (Voice + Chat), **Voice Only**, or **Chat Only** ([frontend/src/app/page.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/app/page.tsx)). |
| **Real-Time Spectrum Visualizer** | **Implemented & Verified** | Animated WebRTC audio bar visualizer (`BarVisualizer` via `@livekit/components-react`) responding to microphone and agent audio streams ([frontend/src/components/VoiceVisualizer.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/VoiceVisualizer.tsx)). |
| **Interactive Inline Citations** | **Implemented & Verified** | Markdown numbers `[1]`, `[2]` in chat bubbles clickable by the user. Clicking a badge auto-expands the source drawer and scrolls directly to the highlighted source chunk ([frontend/src/components/ChatBox.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/ChatBox.tsx#L22-L86)). |
| **Source Citation Drawer** | **Implemented & Verified** | Collapsible accordion viewer displaying source document name, chunk ID, and exact snippet text ([frontend/src/components/CitationViewer.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/CitationViewer.tsx)). |
| **Multi-Session Management** | **Implemented & Verified** | Create new chat sessions, view session list, switch between active sessions stored in SQLite and synced to browser `localStorage` ([frontend/src/components/Sidebar.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/Sidebar.tsx)). |
| **Drag & Drop File Uploader** | **Implemented & Verified** | Drag-and-drop zone powered by `react-dropzone` with file extension filtering, upload progress spinners, and status alerts ([frontend/src/components/DocumentUploader.tsx](file:///c:/Users/arehman/Desktop/AI Projects/VoiceRag/frontend/src/components/DocumentUploader.tsx)). |
| **Document Management Drawer** | **Implemented & Verified** | Lists indexed files, chunk counts, upload dates, and allows one-click document deletion with instant vector store synchronization. |

---

### Category G: Web Crawling & External Sources

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **URL Ingestion** | **Not Implemented** | No HTTP crawler, scraping engine, or URL ingestion endpoint exists. |
| **Website Crawling & Sitemap Discovery** | **Not Implemented** | No crawler framework (e.g., Scrapy, Playwright, BeautifulSoup, Firecrawl) is configured or installed. |
| **Scheduled Data Synchronization** | **Not Implemented** | Ingestion is entirely on-demand triggered by manual file upload or manual batch script execution. |
| **External Cloud Connectors (S3, Drive)**| **Not Implemented** | No integrations for Google Drive, SharePoint, Notion, or AWS S3. |

---

### Category H: Security, Authentication & Deployment

| Capability | Status | Implementation Details & Evidence |
| :--- | :--- | :--- |
| **User Authentication / RBAC** | **Not Implemented** | No login screen, JWT auth for users, session cookies, or user permission models. Endpoints are currently open for local use. |
| **Multi-Tenancy** | **Not Implemented** | Single global Qdrant collection (`enterprise_kb`) and single SQLite database (`app.db`). Documents uploaded by any session are accessible by all sessions. |
| **LiveKit JWT Token Signing** | **Implemented & Verified** | LiveKit connection tokens are cryptographically generated on backend (`/api/get-join-token`) and Next.js route (`/api/token`) using HMAC-SHA256 (`devkey`/`secret`). |
| **Environment Configuration** | **Implemented & Verified** | Strict configuration via Pydantic Settings (`app/config.py`) loading `.env` variables with graceful fallbacks. |
| **Persistent Storage Safety** | **Implemented & Verified** | SQLite configured in Write-Ahead Logging (`WAL`) mode with persistent per-event-loop connection caching and mutex locking to prevent database locked errors during concurrent turns. |

