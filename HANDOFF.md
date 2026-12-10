# Project Handoff & Context

## 1. Architecture Snapshot
- **Stack:** FastAPI + LangGraph + LiveKit Agents (Python 3.12 in `.venv`), Qdrant (embedded local storage), SQLite + Alembic (`app.db`), and Next.js 14 (`frontend/`).
- **Core Directories:** `backend/`, `app/`, `frontend/`, `alembic/`, `tests/`, `scripts/`, `packaging/` (`voicerag_user_installer.iss`).
- **Entry Points:** `start_dev.py`, `Start-VoiceRag.bat` / `Stop-VoiceRag.bat`, `run_server.py`, `launcher.py`, and `bin/livekit-server.exe` (port 7880).
- **Run & Test Locally:** Activate `.venv` (`.\.venv\Scripts\activate`), run `python start_dev.py` (or `pytest` for `tests/`). Use `npm.cmd` in `frontend/` for Node commands.

## 2. Hard Constraints (Do Not Break)
- **Zero Docker:** Qdrant runs in embedded user-space local file storage (`./qdrant_storage`); LiveKit runs via standalone `.\bin\livekit-server.exe --dev`.
- **Isolated Environments:** Python runs strictly in `.venv`; frontend uses `npm.cmd` in PowerShell (to avoid `npm.ps1` execution policy blocks).
- **Strict Grounding Guard:** Queries with max vector similarity below `0.45` must return the strict fallback string instead of hallucinating.
- **Citation Stripping:** Spoken TTS responses must never vocalize markdown or bracketed citation markers (e.g., `[chunk_xxx]`).

## 3. Recent Fixes (Rolling Last 5)
- `[Unverified]` `9ae8a1c` — Added RBAC auth/admin, concise RAG, user deletion, and modality-aware telemetry analytics.
- `[Unverified]` `40bbe66` — Added unified AI configuration, local LLM/offline RAG, semantic routing, and admin workspace.
- `[Unverified]` `5fbdea1` — Updated `.env.example` with Gemini configuration templates.
- `[Unverified]` `ac0e38a` — Streamed voice acknowledgement directly to `output.audio` to prevent turn-commit cutoff.
- `[Unverified]` `3d2340a` — Added immediate zero-latency pre-recorded acknowledgement audio masking.

## 4. Dead Ends / Failed Approaches (Do Not Retry)
- None recorded yet.

## 5. Current Focus / Next Pending Task
- Persistent project memory and handoff system initialized; awaiting next user task.
