# System Architecture & Component Interaction Specification

**Document Type**: Architectural Specification & Data Flow Blueprint  
**System Name**: VoiceRag  
**Version**: 1.0.0 (As-Built Baseline)  
**Author**: Senior Software Architect  
**Verification Date**: November 15, 2026  

---

## 1. High-Level Architectural Topology

VoiceRag is structured as a decoupled, multi-process distributed architecture designed to run without container virtualization (Zero-Docker constraint). It coordinates four primary runtimes:

1. **Client Tier**: Next.js 14 Web Application (React, WebRTC client, audio renderer, Markdown chat, dynamic file uploader).
2. **Media Gateway Tier**: Standalone LiveKit Server (WebRTC SFU routing Opus audio streams over port 7880).
3. **Application & Orchestration Tier**: FastAPI REST Gateway (port 8000) and LiveKit Agent Worker running a compiled LangGraph cyclic state machine.
4. **Data & Storage Tier**: Local Embedded Qdrant Vector Engine (`./qdrant_storage`), local SQLite Database (`./app.db` with WAL mode), and local FastEmbed ONNX Embedding Model.

```mermaid
flowchart TB
    subgraph ClientTier ["Client Tier (Browser)"]
        UI["Next.js 14 Web UI (Port 3000)"]
        Mic["Microphone Audio Stream (Opus)"]
        Speaker["Speaker Audio Playback"]
        ChatUI["Chat & Citation Interface"]
        UploadUI["Document Drag-and-Drop"]
    end

    subgraph MediaTier ["Media & Transport Gateway"]
        LK["LiveKit Server (Port 7880 Standalone Binary)"]
    end

    subgraph AppTier ["Application & Voice Intelligence Tier"]
        FastAPI["FastAPI REST Backend (Port 8000)"]
        Worker["LiveKit Agent Worker (Python)"]
        Silero["Silero Neural VAD (Barge-In)"]
        AckMgr["Acknowledgement Manager (RAM Cache)"]
        LangGraph["LangGraph State Machine (Rewrite -> Retrieve -> Generate)"]
    end

    subgraph DataTier ["Local Embedded Storage Tier"]
        SQLite[("SQLite app.db (WAL Mode)")]
        Qdrant[("Embedded Qdrant (./qdrant_storage)")]
        FastEmbed["FastEmbed BGE-small-en ONNX (384-dim)"]
    end

    subgraph CloudTier ["Frontier AI Cloud Tier"]
        GeminiLLM["Google Gemini 3.1 Flash-Lite (LLM)"]
        GeminiSTT["Google Gemini 3.5 Transcribe Live (STT)"]
        GeminiTTS["Google Gemini 3.8 Flash-Lite (TTS)"]
        FallbackLLM["OpenRouter / OpenAI Fallback"]
    end

    %% Client Interactions
    Mic -->|WebRTC Opus Stream| LK
    LK -->|WebRTC Opus Stream| Speaker
    ChatUI <-->|HTTP REST / SSE| FastAPI
    UploadUI -->|Multipart Upload| FastAPI
    UI -.->|Token Request| LK

    %% Media Server & Worker IPC
    LK <-->|RTC Session IPC| Worker
    Worker --> Silero
    Worker --> AckMgr

    %% Worker & Backend Interactions
    Worker <-->|Internal Search Proxy| FastAPI
    Worker -->|State Invocations| LangGraph
    FastAPI -->|State Invocations| LangGraph
    FastAPI <--> SQLite
    Worker <--> SQLite

    %% Data Tier Access
    FastAPI <--> Qdrant
    Worker <--> Qdrant
    FastAPI --> FastEmbed
    Worker --> FastEmbed

    %% Cloud Invocations
    Worker <-->|Streaming Audio| GeminiSTT
    Worker <-->|Interactions API| GeminiTTS
    LangGraph <-->|Content Generation| GeminiLLM
    LangGraph -.->|Fallback Routing| FallbackLLM
```

---

## 2. Component Responsibilities & Boundaries

### 2.1 Next.js 14 Frontend Application
- **Presentation**: Renders modern responsive interface with views for Voice Only, Chat Only, or Unified Workspace.
- **WebRTC Client**: Uses `livekit-client` and `@livekit/components-react` to establish real-time audio sessions.
- **Audio Visualization**: Renders high-frequency spectrum bars reacting to active audio tracks.
- **Citation Rendering**: Parses `[chunk_id]` tags, maps them to numerical markers (`[1]`, `[2]`), and manages an interactive drawer that auto-scrolls to cited text chunks.
- **Session Navigation**: Persists active session IDs in `localStorage` and lists past conversation sessions.
- **API Proxy**: Next.js App Router routes (`/api/token`, `/api/chat`, `/api/upload`) proxy requests to backend services, avoiding browser CORS complications.

### 2.2 FastAPI Backend Gateway
- **Ingestion Controller**: Handles multipart uploads (`POST /api/upload`) for `.pdf`, `.txt`, and `.md` files. Validates file types and schedules background ingestion tasks.
- **Chat Controller**: Handles `POST /api/chat` requests, saving incoming user messages, triggering the LangGraph pipeline, logging agent answers, and returning structured citations.
- **History & Session Controller**: Serves conversation history (`/api/chat/history/{session_id}`) and session listings (`/api/sessions`).
- **Internal Search Proxy**: Exposes `POST /api/internal-search` to allow the LiveKit worker to search the vector database when the local Qdrant file lock is held by FastAPI.
- **Join Token Minter**: Provides `GET /api/get-join-token` generating cryptographic LiveKit access tokens.

### 2.3 LiveKit Agent Worker & Audio Pipeline
- **Real-Time WebRTC Peer**: Connects as an active participant to LiveKit rooms, receiving streaming audio tracks.
- **VAD & Interruption Detection**: Runs local Silero neural VAD to continuously detect human speech boundaries. Triggers edge barge-in to stop agent vocalization instantly when the user speaks.
- **Zero-Latency Acknowledgement**: Upon user speech completion, immediately dispatches pre-recorded audio cues (e.g., "One moment", "Ek second", "لحظة واحدة") directly to the audio output track within 1 millisecond.
- **Speech-to-Text & Transliteration**: Interfaces with Google Gemini 3.5 Transcribe Live STT; intercepts transcription frames and romanizes Devanagari/Nastaliq script to Latin characters for Hindi/Urdu.
- **Text-to-Speech & Multi-Voice Mapping**: Calls Google Gemini 3.8 Flash-Lite TTS via the Interactions API. Synthesizes responses sentence-by-sentence with dynamic voice persona selection (`Kore` for English, `Puck` for Hindi, `Leda` for Arabic).
- **TTS Filtering**: Strips citation brackets (`[chunk_...]`) and cleans phonetic spellings prior to audio generation.

### 2.4 LangGraph State Machine
- **Cyclic Execution Topology**: Coordinates the deterministic 3-node RAG workflow:
  1. `rewrite_query`: Preprocesses user query into an English semantic search phrase using conversation history.
  2. `retrieve`: Executes cosine vector similarity search in Qdrant; enforces threshold guard ($0.55$).
  3. `generate_answer`: Injects retrieved context, conversation history, and dynamic language directives into frontier LLM.
- **State Definition**: TypedDict schema holding `messages`, `raw_query`, `rewritten_query`, `retrieved_context`, `is_context_relevant`, `final_answer`, `citations`, and `detected_language`.
- **Memory Saver**: In-process graph checkpointing bound to `thread_id` (session ID).

### 2.5 Storage Tier (SQLite & Embedded Qdrant)
- **Relational Storage (`app.db`)**:
  - `sessions`: Stores `session_id`, `created_at`, and `title`.
  - `chat_history`: Stores `id`, `session_id`, `sender`, `content`, `citations_json`, and `timestamp`.
  - `uploaded_documents`: Stores `id`, `filename`, `chunk_count`, `status`, and `uploaded_at`.
  - Configured with `PRAGMA journal_mode=WAL` and `PRAGMA synchronous=NORMAL` for concurrent reading and writing.
- **Vector Storage (`./qdrant_storage`)**:
  - Embedded local Qdrant instance storing 384-dimensional dense vectors with cosine metric.
  - Payloads store text content, source file name, and chunk index.
- **Local Embedding Cache (`./models/fastembed_cache`)**:
  - Cached ONNX runtime model files for `BAAI/bge-small-en-v1.5`.

---

## 3. End-to-End Data Workflows

### 3.1 Document Ingestion & Indexing Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Admin
    participant UI as Next.js Upload UI
    participant API as FastAPI Gateway
    participant Ingest as Background Task
    participant Parser as PDF / Text Extractor
    participant Chunker as Semantic Chunker
    participant FastEmbed as FastEmbed (Local ONNX)
    participant Qdrant as Embedded Qdrant
    participant DB as SQLite (app.db)

    User->>UI: Drag and drop document (.pdf, .txt, .md)
    UI->>API: POST /api/upload (Multipart stream)
    API->>API: Validate file extension
    API->>DB: Record document (status='processing')
    API->>Ingest: Schedule BackgroundTasks(process_document)
    API-->>UI: HTTP 202 Accepted (status='queued')
    
    rect rgb(30, 41, 59)
        note over Ingest, Qdrant: Asynchronous Background Ingestion
        Ingest->>Parser: Extract raw text (PdfReader / UTF-8)
        Parser-->>Ingest: Full document text
        Ingest->>Chunker: chunk_text(raw_text, chunk_size=350, overlap=50)
        Chunker-->>Ingest: List of text chunks
        Ingest->>FastEmbed: aembed_documents(chunks)
        FastEmbed-->>Ingest: Dense vector embeddings (384-dim)
        Ingest->>Qdrant: upsert(points=[vector + payload])
        Ingest->>DB: Update document (status='indexed', chunk_count=N)
    end
    
    UI->>API: GET /api/documents (Polling / Refresh)
    API->>DB: SELECT filename, chunk_count, status
    DB-->>API: Document records
    API-->>UI: Render updated Knowledge Base in Sidebar
```

### 3.2 Conversational Voice Query & Speech Synthesis Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as User (Microphone)
    participant LK as LiveKit Media Server
    participant Worker as LiveKit Agent Worker
    participant Silero as Silero Neural VAD
    participant Ack as Acknowledgement Manager
    participant STT as Gemini STT (3.5 Transcribe Live)
    participant Graph as LangGraph Engine
    participant Qdrant as Embedded Qdrant
    participant LLM as Gemini 3.1 Flash-Lite
    participant Clean as Pre-TTS Pipeline
    participant TTS as Gemini 3.8 Flash-Lite TTS
    participant DB as SQLite (app.db)

    User->>LK: Speaks query (Opus audio packets over WebRTC)
    LK->>Worker: Audio stream frames
    Worker->>Silero: Frame speech probability
    Silero-->>Worker: Speech confirmed
    Worker->>STT: Stream audio frames
    STT-->>Worker: UserInputTranscribedEvent (final transcript)
    
    par Immediate Conversational Acknowledgement (<1ms)
        Worker->>Ack: trigger_acknowledgement(lang=detected_lang)
        Ack->>LK: Push pre-recorded audio frames (e.g. "One moment")
        LK->>User: User hears instant acknowledgement (zero perceived lag)
    and Parallel RAG Orchestration
        Worker->>DB: save_chat_message(sender='user', text)
        Worker->>Graph: ainvoke(initial_state)
        
        rect rgb(20, 30, 45)
            note over Graph, LLM: LangGraph State Machine Execution
            Graph->>LLM: Node 1: Rewrite Query (Normalize + Context)
            LLM-->>Graph: Concise English search phrase
            Graph->>Qdrant: Node 2: Dense Vector Search (Top-3, Min Score=0.55)
            Qdrant-->>Graph: Retrieved chunks + max similarity score
            Graph->>LLM: Node 3: Grounded Answer Synthesis with [chunk_id]
            LLM-->>Graph: Grounded Answer with Citations + Language Tag
        end
        
        Graph-->>Worker: final_answer + citations + detected_language
        Worker->>DB: save_chat_message(sender='agent', answer, citations_json)
    end

    Worker->>Ack: stop_acknowledgement(reason='real_tts_ready')
    Worker->>Clean: strip_citations_for_tts(answer, lang)
    Clean-->>Worker: Spoken text without citation brackets
    Worker->>TTS: synthesize(spoken_text, voice=mapped_voice)
    TTS-->>Worker: Synthesized audio PCM frames
    Worker->>LK: Publish audio track to room
    LK->>User: Real-time agent vocal response
```

### 3.3 Text Chat & Citation Traversal Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as User (Keyboard)
    participant UI as Next.js ChatBox
    participant API as FastAPI Gateway (/api/chat)
    participant Graph as LangGraph Pipeline
    participant Qdrant as Qdrant Vector Store
    participant LLM as Frontier LLM
    participant DB as SQLite (app.db)

    User->>UI: Enters message & submits
    UI->>API: POST /api/chat {session_id, message}
    API->>DB: save_chat_message(sender='user', content)
    API->>Graph: ainvoke(raw_query, configurable={thread_id})
    Graph->>Qdrant: search_qdrant(rewritten_query)
    Qdrant-->>Graph: Relevant chunks
    Graph->>LLM: Generate grounded answer with [chunk_id]
    LLM-->>Graph: Grounded text + inline tags
    Graph-->>API: final_answer + citations payload
    API->>DB: save_chat_message(sender='agent', answer, citations)
    API-->>UI: ChatResponse {answer, citations}
    
    UI->>UI: Replace [chunk_id] with interactive pill badges [1], [2]
    User->>UI: Clicks citation badge [1]
    UI->>UI: Expands citation drawer & smoothly auto-scrolls to cited chunk
```

---

## 4. Multi-Process Concurrency & File Lock Architecture

Because embedded Qdrant operates directly against local SQLite/storage files (`./qdrant_storage`), only a single operating system process can acquire an exclusive read-write lock on the storage files at any given time.

To maintain continuous platform availability when both the **FastAPI Backend Gateway** and the **LiveKit Voice Agent Worker** run concurrently:

1. **FastAPI Initialization**: On startup, FastAPI opens the local Qdrant directory and holds the native handle for document indexing and direct API searches.
2. **Worker Graceful Lock Fallback**: When the LiveKit Worker attempts to open `./qdrant_storage`, the lock attempt raises a lock conflict. The worker catches this exception and flags local direct access as unavailable.
3. **Internal Search Proxy Route**:
   - In `app/core/qdrant_client.py#L280-L302`, the worker automatically redirects all vector retrieval requests to `POST http://127.0.0.1:8000/api/internal-search`.
   - The worker maintains a persistent `httpx.AsyncClient` keep-alive pool bound to its event loop, ensuring inter-process retrieval requests complete in under 15 milliseconds without opening new TCP sockets per turn.

