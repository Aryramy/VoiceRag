import asyncio
import aiosqlite
import atexit
import contextvars
import logging
import os
import sqlite3
import time
import json
import uuid
import weakref
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Tuple, Optional, Set

_TELEMETRY_CTX: contextvars.ContextVar[Dict[str, Any]] = contextvars.ContextVar(
    "voicerag_telemetry_ctx", default={}
)


def set_telemetry_context(**kwargs: Any) -> contextvars.Token:
    cur = dict(_TELEMETRY_CTX.get() or {})
    cur.update({k: v for k, v in kwargs.items() if v is not None})
    return _TELEMETRY_CTX.set(cur)


def get_telemetry_context() -> Dict[str, Any]:
    return dict(_TELEMETRY_CTX.get() or {})


def reset_telemetry_context(token: contextvars.Token) -> None:
    _TELEMETRY_CTX.reset(token)

logger = logging.getLogger("database")
logging.getLogger("aiosqlite").setLevel(logging.WARNING)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _resolve_app_db_path() -> str:
    explicit = (os.environ.get("VOICERAG_APP_DB_PATH") or "").strip()
    if explicit:
        return os.path.abspath(explicit)
    data_dir = (os.environ.get("VOICERAG_DATA_DIR") or "").strip()
    if data_dir:
        return os.path.abspath(os.path.join(data_dir, "data", "app.db"))
    return os.path.abspath(os.path.join(_PROJECT_ROOT, "app.db"))


DB_PATH = _resolve_app_db_path()

# Strong references for fire-and-forget telemetry tasks so GC never cancels active writes
_BACKGROUND_TELEMETRY_TASKS: Set[asyncio.Task] = set()

# Per-event-loop persistent SQLite connection + mutex lock to prevent per-turn connect overhead
# while remaining safe across concurrent asyncio tasks and separate test event loops.
_loop_connections: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Tuple[aiosqlite.Connection, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)
_loop_init_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = (
    weakref.WeakKeyDictionary()
)
_open_aiosqlite_conns: "weakref.WeakSet[aiosqlite.Connection]" = weakref.WeakSet()


@atexit.register
def _cleanup_aiosqlite_connections() -> None:
    """Stop any lingering aiosqlite worker threads (e.g. from short-lived asyncio.run calls)."""
    for conn in list(_open_aiosqlite_conns):
        try:
            if getattr(conn, "_running", False) or getattr(conn, "_connection", None) is not None:
                conn.stop()
        except Exception:
            pass


def init_db_sync():
    """Synchronously initializes local user-space SQLite tables and enables WAL mode."""
    db_parent = os.path.dirname(DB_PATH)
    if db_parent:
        os.makedirs(db_parent, exist_ok=True)
    with sqlite3.connect(DB_PATH, timeout=30.0) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                title TEXT,
                user_id TEXT
            )
        """)
        s_cols = [row[1] for row in db.execute("PRAGMA table_info(sessions)").fetchall()]
        if "user_id" not in s_cols:
            db.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_created ON sessions (user_id, created_at DESC)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                sender TEXT,
                content TEXT,
                citations_json TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_chat_history_session_id ON chat_history (session_id, id)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS uploaded_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT,
                chunk_count INTEGER,
                status TEXT,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_approved INTEGER DEFAULT 1,
                visibility TEXT NOT NULL DEFAULT 'quarantined',
                visibility_sync_status TEXT NOT NULL DEFAULT 'synced',
                doc_family_id TEXT,
                display_name TEXT,
                doc_version INTEGER NOT NULL DEFAULT 1,
                version_status TEXT NOT NULL DEFAULT 'active',
                file_sha256 TEXT,
                format_type TEXT DEFAULT 'txt',
                stored_path TEXT,
                strict_local_only INTEGER NOT NULL DEFAULT 0,
                delta_reused_chunks INTEGER DEFAULT 0,
                delta_embedded_chunks INTEGER DEFAULT 0,
                delta_deleted_chunks INTEGER DEFAULT 0,
                effective_date TEXT,
                updated_at TEXT,
                error_detail TEXT,
                toc_json TEXT DEFAULT '[]'
            )
        """)

        # If table was created previously with inline `filename TEXT UNIQUE`, rebuild without UNIQUE(filename)
        # so historical superseded versions sharing the same original_filename can coexist cleanly.
        tbl_row = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='uploaded_documents'"
        ).fetchone()
        tbl_sql = (tbl_row[0] if tbl_row and tbl_row[0] else "").lower()
        has_filename_unique = "unique" in tbl_sql
        if not has_filename_unique:
            for idx_row in db.execute("PRAGMA index_list(uploaded_documents)").fetchall():
                if int(idx_row[2] or 0) == 1 and str(idx_row[1] or "").startswith("sqlite_autoindex_uploaded_documents"):
                    has_filename_unique = True
                    break

        if has_filename_unique:
            existing_cols = [row[1] for row in db.execute("PRAGMA table_info(uploaded_documents)").fetchall()]
            db.execute("DROP TABLE IF EXISTS uploaded_documents_migrated")
            db.execute("""
                CREATE TABLE uploaded_documents_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT,
                    chunk_count INTEGER,
                    status TEXT,
                    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_approved INTEGER DEFAULT 1,
                    visibility TEXT NOT NULL DEFAULT 'quarantined',
                    visibility_sync_status TEXT NOT NULL DEFAULT 'synced',
                    doc_family_id TEXT,
                    display_name TEXT,
                    doc_version INTEGER NOT NULL DEFAULT 1,
                    version_status TEXT NOT NULL DEFAULT 'active',
                    file_sha256 TEXT,
                    format_type TEXT DEFAULT 'txt',
                    stored_path TEXT,
                    strict_local_only INTEGER NOT NULL DEFAULT 0,
                    delta_reused_chunks INTEGER DEFAULT 0,
                    delta_embedded_chunks INTEGER DEFAULT 0,
                    delta_deleted_chunks INTEGER DEFAULT 0,
                    effective_date TEXT,
                    updated_at TEXT,
                    error_detail TEXT,
                    toc_json TEXT DEFAULT '[]'
                )
            """)
            copy_cols = [c for c in existing_cols if c in {
                "id", "filename", "chunk_count", "status", "uploaded_at", "is_approved",
                "visibility", "visibility_sync_status", "doc_family_id", "display_name",
                "doc_version", "version_status", "file_sha256", "format_type", "stored_path",
                "strict_local_only", "delta_reused_chunks", "delta_embedded_chunks",
                "delta_deleted_chunks", "effective_date", "updated_at", "error_detail", "toc_json",
            }]
            if copy_cols:
                cols_csv = ", ".join(copy_cols)
                db.execute(
                    f"INSERT INTO uploaded_documents_migrated ({cols_csv}) SELECT {cols_csv} FROM uploaded_documents"
                )
            db.execute("DROP TABLE uploaded_documents")
            db.execute("ALTER TABLE uploaded_documents_migrated RENAME TO uploaded_documents")

        # Idempotent column migrations
        cursor = db.execute("PRAGMA table_info(uploaded_documents)")
        cols = {row[1] for row in cursor.fetchall()}
        if "is_approved" not in cols:
            db.execute("ALTER TABLE uploaded_documents ADD COLUMN is_approved INTEGER DEFAULT 1")
            db.execute("UPDATE uploaded_documents SET is_approved = 1 WHERE is_approved IS NULL")
        if "visibility" not in cols:
            db.execute("ALTER TABLE uploaded_documents ADD COLUMN visibility TEXT NOT NULL DEFAULT 'quarantined'")
            db.execute("UPDATE uploaded_documents SET visibility = 'quarantined' WHERE visibility IS NULL OR visibility = ''")
        if "visibility_sync_status" not in cols:
            db.execute("ALTER TABLE uploaded_documents ADD COLUMN visibility_sync_status TEXT NOT NULL DEFAULT 'needs_classification'")
            db.execute("UPDATE uploaded_documents SET visibility_sync_status = 'needs_classification' WHERE visibility = 'quarantined'")

        versioning_cols = [
            ("doc_family_id", "TEXT"),
            ("display_name", "TEXT"),
            ("doc_version", "INTEGER NOT NULL DEFAULT 1"),
            ("version_status", "TEXT NOT NULL DEFAULT 'active'"),
            ("file_sha256", "TEXT"),
            ("format_type", "TEXT DEFAULT 'txt'"),
            ("stored_path", "TEXT"),
            ("strict_local_only", "INTEGER NOT NULL DEFAULT 0"),
            ("delta_reused_chunks", "INTEGER DEFAULT 0"),
            ("delta_embedded_chunks", "INTEGER DEFAULT 0"),
            ("delta_deleted_chunks", "INTEGER DEFAULT 0"),
            ("effective_date", "TEXT"),
            ("updated_at", "TEXT"),
            ("error_detail", "TEXT"),
            ("toc_json", "TEXT DEFAULT '[]'"),
        ]
        for v_col, v_def in versioning_cols:
            if v_col not in cols:
                db.execute(f"ALTER TABLE uploaded_documents ADD COLUMN {v_col} {v_def}")

        # Idempotent backfill for legacy / migrated rows missing family/version metadata
        rows_to_backfill = db.execute(
            """
            SELECT id, filename, status, uploaded_at, doc_family_id, display_name,
                   doc_version, version_status, format_type, effective_date, updated_at
            FROM uploaded_documents
            WHERE doc_family_id IS NULL OR doc_family_id = ''
               OR display_name IS NULL OR display_name = ''
               OR format_type IS NULL OR format_type = ''
               OR (format_type = 'txt' AND LOWER(filename) LIKE '%.pdf')
               OR version_status IS NULL OR version_status = ''
               OR updated_at IS NULL OR updated_at = ''
            """
        ).fetchall()
        ext_fmt_map = {
            ".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".csv": "csv",
            ".pptx": "pptx", ".md": "md", ".txt": "txt", ".json": "json",
            ".yaml": "yaml", ".yml": "yaml", ".png": "image", ".jpg": "image",
            ".jpeg": "image", ".webp": "image",
        }
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        now_date = now_iso[:10]
        for r in rows_to_backfill:
            rid, fname, st_val, up_at, fam, dname, dver, vstat, fmt_t, eff_d, upd_a = r
            fname_str = str(fname or f"doc_{rid}")
            new_fam = fam or str(uuid.uuid5(uuid.NAMESPACE_URL, f"voicerag:family:{rid}:{fname_str}"))
            new_dname = dname or fname_str
            new_dver = int(dver) if dver is not None and int(dver) >= 1 else 1
            st_low = str(st_val or "").strip().lower()
            if vstat:
                new_vstat = vstat
            elif st_low == "needs_ocr":
                new_vstat = "needs_ocr"
            elif st_low.startswith("failed"):
                new_vstat = "failed"
            elif st_low == "processing":
                new_vstat = "staging"
            else:
                new_vstat = "active"
            ext = Path(fname_str).suffix.lower()
            new_fmt = ext_fmt_map.get(ext, fmt_t or "txt")
            up_str = str(up_at or "").strip()
            new_eff = eff_d or (up_str[:10] if len(up_str) >= 10 else now_date)
            new_upd = upd_a or (up_str.replace(" ", "T") + "Z" if len(up_str) == 19 and " " in up_str else (up_str or now_iso))
            db.execute(
                """
                UPDATE uploaded_documents
                SET doc_family_id = ?,
                    display_name = ?,
                    doc_version = ?,
                    version_status = ?,
                    format_type = ?,
                    effective_date = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_fam, new_dname, new_dver, new_vstat, new_fmt, new_eff, new_upd, rid),
            )

        # Deduplicate accidental duplicate active rows inside the same doc_family_id before creating unique index
        dup_fams = db.execute(
            """
            SELECT doc_family_id
            FROM uploaded_documents
            WHERE version_status = 'active' AND doc_family_id IS NOT NULL
            GROUP BY doc_family_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        for (dup_fam,) in dup_fams:
            keep_row = db.execute(
                "SELECT id FROM uploaded_documents WHERE doc_family_id = ? AND version_status = 'active' ORDER BY doc_version DESC, id DESC LIMIT 1",
                (dup_fam,),
            ).fetchone()
            if keep_row:
                db.execute(
                    "UPDATE uploaded_documents SET version_status = 'superseded' WHERE doc_family_id = ? AND version_status = 'active' AND id != ?",
                    (dup_fam, keep_row[0]),
                )

        db.execute("DROP INDEX IF EXISTS idx_uploaded_docs_vis_app")
        db.execute("CREATE INDEX IF NOT EXISTS idx_uploaded_docs_vis_app ON uploaded_documents (visibility, is_approved, version_status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_uploaded_docs_family_ver ON uploaded_documents (doc_family_id, doc_version DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_uploaded_docs_filename_status ON uploaded_documents (filename, version_status)")
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_uploaded_docs_active_family ON uploaded_documents (doc_family_id) WHERE version_status = 'active'"
        )
        db.execute("""
            CREATE TABLE IF NOT EXISTS api_usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT,
                conversation_id TEXT,
                session_id TEXT DEFAULT NULL,
                service_type TEXT NOT NULL,
                channel TEXT DEFAULT NULL,
                capability TEXT DEFAULT NULL,
                operation TEXT DEFAULT NULL,
                provider TEXT NOT NULL,
                model_id TEXT NOT NULL,
                timestamp TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cached_tokens INTEGER DEFAULT 0,
                thinking_tokens INTEGER DEFAULT 0,
                audio_input_tokens INTEGER DEFAULT 0,
                audio_output_tokens INTEGER DEFAULT 0,
                audio_duration_seconds REAL DEFAULT 0.0,
                character_count INTEGER DEFAULT 0,
                billable_units REAL DEFAULT 0.0,
                unit_type TEXT DEFAULT 'tokens',
                cost_usd REAL DEFAULT 0.0,
                pricing_version TEXT DEFAULT '2026-04-v2',
                pricing_status TEXT DEFAULT 'estimated',
                usage_source TEXT DEFAULT 'estimated',
                is_estimated INTEGER DEFAULT 0,
                latency_ms REAL DEFAULT 0.0,
                status TEXT DEFAULT 'success',
                error_message TEXT DEFAULT NULL,
                metadata_json TEXT DEFAULT '{}',
                user_id TEXT DEFAULT NULL
            )
        """)
        u_cols = {row[1] for row in db.execute("PRAGMA table_info(api_usage_records)").fetchall()}
        new_usage_cols = [
            ("user_id", "TEXT DEFAULT NULL"),
            ("session_id", "TEXT DEFAULT NULL"),
            ("channel", "TEXT DEFAULT NULL"),
            ("capability", "TEXT DEFAULT NULL"),
            ("operation", "TEXT DEFAULT NULL"),
            ("thinking_tokens", "INTEGER DEFAULT 0"),
            ("billable_units", "REAL DEFAULT 0.0"),
            ("unit_type", "TEXT DEFAULT 'tokens'"),
            ("pricing_status", "TEXT DEFAULT 'estimated'"),
            ("usage_source", "TEXT DEFAULT 'estimated'"),
            ("latency_ms", "REAL DEFAULT 0.0"),
        ]
        added_cols = set()
        for col_name, col_def in new_usage_cols:
            if col_name not in u_cols:
                db.execute(f"ALTER TABLE api_usage_records ADD COLUMN {col_name} {col_def}")
                added_cols.add(col_name)

        # Keep SQLite indexes active: normalize legacy space-separated timestamps to UTC ISO-8601 Z
        db.execute(
            """
            UPDATE api_usage_records
            SET timestamp = REPLACE(timestamp, ' ', 'T') || 'Z'
            WHERE timestamp IS NOT NULL
              AND LENGTH(timestamp) = 19
              AND timestamp LIKE '____-__-__ __:__:__'
            """
        )

        # Idempotent normalization of legacy provider aliases
        try:
            db.execute("UPDATE api_usage_records SET provider = 'gemini' WHERE provider IN ('google-gemini', 'google_gemini', 'google', 'gemini-live')")
            db.execute("UPDATE api_usage_records SET provider = 'cheaperinference' WHERE provider IN ('cheaper_inference', 'cheaper-inference')")
            db.execute("UPDATE api_usage_records SET provider = 'local' WHERE provider IN ('ollama', 'fastembed', 'silero')")
        except sqlite3.OperationalError:
            pass

        # Honest legacy backfill for pre-migration rows (only when capability is NULL or columns just added)
        if added_cols or db.execute("SELECT 1 FROM api_usage_records WHERE capability IS NULL LIMIT 1").fetchone():
            db.execute(
                """
                UPDATE api_usage_records
                SET
                    session_id = COALESCE(session_id, conversation_id),
                    capability = COALESCE(capability, CASE WHEN service_type = 'live' THEN 'live_model' ELSE service_type END),
                    channel = COALESCE(channel, CASE
                        WHEN service_type IN ('stt', 'tts') THEN 'voice_modular'
                        WHEN service_type IN ('live', 'live_model') THEN 'voice_live'
                        WHEN service_type IN ('embedding', 'rerank') THEN 'ingestion'
                        ELSE 'text'
                    END),
                    operation = COALESCE(operation, CASE
                        WHEN service_type = 'stt' THEN 'stt_transcribe'
                        WHEN service_type = 'tts' THEN 'tts_synthesize'
                        WHEN service_type IN ('live', 'live_model') THEN 'live_audio_turn'
                        WHEN service_type = 'embedding' THEN 'kb_embed_query'
                        WHEN service_type = 'rerank' THEN 'rerank'
                        ELSE 'rag_synthesis'
                    END),
                    unit_type = CASE
                        WHEN service_type = 'stt' AND COALESCE(audio_duration_seconds, 0) > 0 AND COALESCE(audio_input_tokens, 0) = 0 THEN 'audio_seconds'
                        WHEN service_type = 'tts' AND COALESCE(character_count, 0) > 0 AND COALESCE(audio_output_tokens, 0) = 0 THEN 'characters'
                        ELSE 'tokens'
                    END,
                    billable_units = CASE
                        WHEN service_type = 'stt' AND COALESCE(audio_duration_seconds, 0) > 0 AND COALESCE(audio_input_tokens, 0) = 0 THEN audio_duration_seconds
                        WHEN service_type = 'tts' AND COALESCE(character_count, 0) > 0 AND COALESCE(audio_output_tokens, 0) = 0 THEN character_count
                        ELSE COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0) + COALESCE(thinking_tokens, 0) + COALESCE(audio_input_tokens, 0) + COALESCE(audio_output_tokens, 0)
                    END,
                    usage_source = CASE WHEN COALESCE(is_estimated, 0) = 1 THEN 'estimated' ELSE 'provider_exact' END,
                    pricing_status = CASE
                        WHEN LOWER(provider) = 'local' OR LOWER(model_id) LIKE '%qwen3%' OR LOWER(model_id) LIKE '%bge-%' THEN 'local_free'
                        WHEN COALESCE(cost_usd, 0.0) = 0.0 AND status = 'success' THEN 'unpriced'
                        WHEN COALESCE(is_estimated, 0) = 1 THEN 'estimated'
                        ELSE 'exact'
                    END
                WHERE capability IS NULL
                """
            )

        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_ts ON api_usage_records (timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_cap_ts ON api_usage_records (capability, timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_user_ts ON api_usage_records (user_id, timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_channel_ts ON api_usage_records (channel, timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_convo_ts ON api_usage_records (conversation_id, timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_provider_service ON api_usage_records (provider, service_type)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_request_id ON api_usage_records (request_id)")

        db.execute("DROP VIEW IF EXISTS v_session_usage_summary")
        db.execute("""
            CREATE VIEW v_session_usage_summary AS
            SELECT 
                conversation_id,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(SUM(cost_usd), 6) as total_cost_usd,
                ROUND(SUM(CASE WHEN COALESCE(capability, service_type) = 'stt' THEN cost_usd ELSE 0.0 END), 6) as stt_cost_usd,
                ROUND(SUM(CASE WHEN COALESCE(capability, service_type) = 'llm' THEN cost_usd ELSE 0.0 END), 6) as llm_cost_usd,
                ROUND(SUM(CASE WHEN COALESCE(capability, service_type) = 'live_model' THEN cost_usd ELSE 0.0 END), 6) as live_model_cost_usd,
                ROUND(SUM(CASE WHEN COALESCE(capability, service_type) = 'tts' THEN cost_usd ELSE 0.0 END), 6) as tts_cost_usd,
                SUM(input_tokens) as total_input_tokens,
                SUM(output_tokens) as total_output_tokens,
                SUM(COALESCE(thinking_tokens, 0)) as total_thinking_tokens,
                SUM(audio_input_tokens) as total_audio_input_tokens,
                SUM(audio_output_tokens) as total_audio_output_tokens,
                ROUND(SUM(audio_duration_seconds), 2) as total_audio_duration_seconds,
                MIN(timestamp) as first_activity,
                MAX(timestamp) as last_activity
            FROM api_usage_records
            GROUP BY conversation_id
        """)

        db.execute("DROP VIEW IF EXISTS v_provider_breakdown")
        db.execute("""
            CREATE VIEW v_provider_breakdown AS
            SELECT 
                provider,
                COALESCE(capability, service_type) as capability,
                service_type,
                model_id,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(SUM(cost_usd), 6) as total_cost_usd,
                SUM(input_tokens) as total_input_tokens,
                SUM(output_tokens) as total_output_tokens,
                SUM(COALESCE(thinking_tokens, 0)) as total_thinking_tokens,
                SUM(audio_input_tokens + audio_output_tokens) as total_audio_tokens,
                ROUND(SUM(audio_duration_seconds), 2) as total_audio_duration_seconds
            FROM api_usage_records
            GROUP BY provider, COALESCE(capability, service_type), service_type, model_id
        """)
        db.commit()


# Ensure schema exists immediately on module load
init_db_sync()


async def init_db():
    """Initializes local user-space SQLite tables and warms the persistent async connection."""
    init_db_sync()
    await get_db_connection()


async def get_db_connection() -> Tuple[aiosqlite.Connection, asyncio.Lock]:
    """Returns a persistent WAL-mode aiosqlite connection and lock bound to the active loop."""
    loop = asyncio.get_running_loop()
    entry = _loop_connections.get(loop)
    if entry is not None:
        conn, lock = entry
        if getattr(conn, "_running", False) and getattr(conn, "_connection", None) is not None:
            return conn, lock

    init_lock = _loop_init_locks.get(loop)
    if init_lock is None:
        init_lock = asyncio.Lock()
        _loop_init_locks[loop] = init_lock

    async with init_lock:
        entry = _loop_connections.get(loop)
        if entry is not None:
            conn, lock = entry
            if getattr(conn, "_running", False) and getattr(conn, "_connection", None) is not None:
                return conn, lock

        t0 = time.perf_counter()
        db_parent = os.path.dirname(DB_PATH)
        if db_parent:
            os.makedirs(db_parent, exist_ok=True)
        conn_obj = aiosqlite.connect(DB_PATH, timeout=30.0)
        # Mark background worker thread as daemon so short-lived asyncio.run() loops
        # (e.g., in tests or CLI scripts) never hang Python's threading shutdown.
        if hasattr(conn_obj, "_thread") and not conn_obj._thread.is_alive():
            conn_obj._thread.daemon = True
        conn = await conn_obj
        _open_aiosqlite_conns.add(conn)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=10000")
        await conn.commit()
        lock = asyncio.Lock()
        _loop_connections[loop] = (conn, lock)
        logger.info(
            f"[PERF][db_init] Persistent WAL aiosqlite connection opened in {(time.perf_counter() - t0)*1000:.2f}ms"
        )
        return conn, lock


async def close_db_connection() -> None:
    """Closes the persistent aiosqlite connection for the current event loop, if open."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    entry = _loop_connections.pop(loop, None)
    if entry is not None:
        conn, _ = entry
        try:
            await conn.close()
        except Exception:
            pass


async def get_session_owner(session_id: str) -> Tuple[bool, Optional[str]]:
    """Returns (exists, user_id) for the given session_id."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            "SELECT user_id FROM sessions WHERE session_id = ?",
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return False, None
            return True, row["user_id"]


async def ensure_owned_session(session_id: str, user_id: str, title: Optional[str] = None) -> None:
    """Create session if absent, or verify existing session belongs to user_id."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            "SELECT user_id FROM sessions WHERE session_id = ?",
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is not None:
            if row["user_id"] != user_id:
                raise PermissionError("Session does not belong to the current user.")
            return
        await db.execute(
            "INSERT INTO sessions (session_id, title, user_id) VALUES (?, ?, ?)",
            (session_id, title or f"Session {session_id[:8]}", user_id),
        )
        await db.commit()


async def save_chat_message(
    session_id: str,
    sender: str,
    content: str,
    citations_json: str = "[]",
    user_id: Optional[str] = None,
):
    t0 = time.perf_counter()
    for attempt in range(5):
        try:
            db, lock = await get_db_connection()
            async with lock:
                async with db.execute(
                    "SELECT user_id FROM sessions WHERE session_id = ?",
                    (session_id,),
                ) as cursor:
                    existing = await cursor.fetchone()

                if existing is not None:
                    if user_id is not None and existing["user_id"] != user_id:
                        raise PermissionError("Session does not belong to the current user.")
                else:
                    await db.execute(
                        "INSERT INTO sessions (session_id, title, user_id) VALUES (?, ?, ?)",
                        (session_id, f"Session {session_id[:8]}", user_id),
                    )
                await db.execute(
                    "INSERT INTO chat_history (session_id, sender, content, citations_json) VALUES (?, ?, ?, ?)",
                    (session_id, sender, content, citations_json),
                )
                await db.commit()
            break
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                await asyncio.sleep(0.1 * (2 ** attempt))
                continue
            raise
    logger.info(f"[PERF][db_write] save_chat_message(sender={sender}) took {(time.perf_counter() - t0)*1000:.2f}ms")


async def get_chat_history(
    session_id: str,
    limit: int = 50,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    t0 = time.perf_counter()
    db, lock = await get_db_connection()
    async with lock:
        if user_id is not None:
            async with db.execute(
                """
                SELECT ch.sender, ch.content, ch.citations_json, ch.timestamp
                FROM chat_history ch
                INNER JOIN sessions s ON s.session_id = ch.session_id
                WHERE ch.session_id = ? AND s.user_id = ?
                ORDER BY ch.id ASC
                LIMIT ?
                """,
                (session_id, user_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
        else:
            async with db.execute(
                "SELECT sender, content, citations_json, timestamp FROM chat_history WHERE session_id = ? ORDER BY id ASC LIMIT ?",
                (session_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
    logger.info(f"[PERF][db_read] get_chat_history(rows={len(rows)}) took {(time.perf_counter() - t0)*1000:.2f}ms")
    return [dict(row) for row in rows]


_DOC_SELECT_COLS = (
    "id, filename, chunk_count, status, uploaded_at, is_approved, visibility, visibility_sync_status, "
    "doc_family_id, display_name, doc_version, version_status, file_sha256, format_type, stored_path, "
    "strict_local_only, delta_reused_chunks, delta_embedded_chunks, delta_deleted_chunks, "
    "effective_date, updated_at, error_detail, COALESCE(toc_json, '[]') AS toc_json"
)


def _infer_doc_format_type(filename: str) -> str:
    ext = Path((filename or "").strip()).suffix.lower()
    return {
        ".pdf": "pdf",
        ".docx": "docx",
        ".xlsx": "xlsx",
        ".csv": "csv",
        ".pptx": "pptx",
        ".md": "md",
        ".txt": "txt",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".png": "image",
        ".jpg": "image",
        ".jpeg": "image",
        ".webp": "image",
    }.get(ext, "txt")


async def _resolve_family_target(db: aiosqlite.Connection, identifier: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Resolve an id, doc_family_id, or filename to (doc_family_id, preferred_row)."""
    ident = str(identifier or "").strip()
    if not ident:
        return None, None
    row = None
    if ident.isdigit():
        async with db.execute(f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE id = ?", (int(ident),)) as cursor:
            row = await cursor.fetchone()
    if row is None:
        async with db.execute(
            f"""
            SELECT {_DOC_SELECT_COLS}
            FROM uploaded_documents
            WHERE doc_family_id = ?
            ORDER BY CASE version_status WHEN 'active' THEN 0 WHEN 'indexing' THEN 1 WHEN 'staging' THEN 1 ELSE 2 END,
                     doc_version DESC, id DESC
            LIMIT 1
            """,
            (ident,),
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        async with db.execute(
            f"""
            SELECT {_DOC_SELECT_COLS}
            FROM uploaded_documents
            WHERE filename = ?
            ORDER BY CASE version_status WHEN 'active' THEN 0 WHEN 'indexing' THEN 1 WHEN 'staging' THEN 1 ELSE 2 END,
                     doc_version DESC, id DESC
            LIMIT 1
            """,
            (ident,),
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        return None, None
    d = dict(row)
    return d.get("doc_family_id"), d


async def get_next_version_number(doc_family_id: str) -> int:
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            "SELECT COALESCE(MAX(doc_version), 0) FROM uploaded_documents WHERE doc_family_id = ?",
            (doc_family_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return int((row[0] if row else 0) or 0) + 1


async def insert_staging_document_version(
    *,
    doc_family_id: str,
    filename: str,
    display_name: Optional[str],
    doc_version: int,
    file_sha256: str,
    format_type: str,
    stored_path: str,
    visibility: str = "admin_only",
    is_approved: int = 0,
    version_status: str = "indexing",
    status: str = "indexing",
    strict_local_only: int = 0,
    effective_date: Optional[str] = None,
) -> int:
    """Insert a new version row in 'indexing'/'staging' status (unapproved until chunks commit)."""
    vis = visibility if visibility in ("public", "admin_only", "quarantined") else "admin_only"
    vstat = version_status if version_status in ("indexing", "staging") else "indexing"
    now_iso = _utc_iso_now()
    eff_date = effective_date or now_iso[:10]
    for attempt in range(5):
        try:
            db, lock = await get_db_connection()
            async with lock:
                try:
                    cursor = await db.execute(
                        """
                        INSERT INTO uploaded_documents (
                            filename, chunk_count, status, is_approved, visibility, visibility_sync_status,
                            doc_family_id, display_name, doc_version, version_status, file_sha256,
                            format_type, stored_path, strict_local_only,
                            delta_reused_chunks, delta_embedded_chunks, delta_deleted_chunks,
                            effective_date, updated_at, error_detail
                        ) VALUES (?, 0, ?, ?, ?, 'synced', ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, NULL)
                        """,
                        (
                            filename,
                            status,
                            int(is_approved),
                            vis,
                            doc_family_id,
                            display_name or filename,
                            int(doc_version),
                            vstat,
                            file_sha256,
                            format_type,
                            stored_path,
                            1 if strict_local_only else 0,
                            eff_date,
                            now_iso,
                        ),
                    )
                    await db.commit()
                    return int(cursor.lastrowid)
                except BaseException:
                    try:
                        await db.rollback()
                    except Exception:
                        pass
                    raise
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                await asyncio.sleep(0.1 * (2 ** attempt))
                continue
            raise
    raise RuntimeError("Unreachable")


async def commit_version_cutover(
    *,
    row_id: int,
    doc_family_id: str,
    chunk_count: int,
    delta_reused_chunks: int,
    delta_embedded_chunks: int,
    delta_deleted_chunks: int,
    stored_path: str,
    file_sha256: str,
    visibility: str,
    is_approved: int,
    strict_local_only: int,
    display_name: str,
    effective_date: Optional[str] = None,
    toc_json: str = "[]",
) -> Dict[str, Any]:
    """Atomically supersede prior active row(s) BEFORE activating new row inside BEGIN IMMEDIATE."""
    now_iso = _utc_iso_now()
    eff_date = effective_date or now_iso[:10]
    vis = visibility if visibility in ("public", "admin_only", "quarantined") else "admin_only"
    for attempt in range(5):
        try:
            db, lock = await get_db_connection()
            async with lock:
                await db.execute("BEGIN IMMEDIATE")
                try:
                    # 1. Supersede any existing active rows in this family FIRST so partial unique index never collides
                    await db.execute(
                        """
                        UPDATE uploaded_documents
                        SET version_status = 'superseded',
                            updated_at = ?
                        WHERE doc_family_id = ? AND version_status = 'active' AND id != ?
                        """,
                        (now_iso, doc_family_id, int(row_id)),
                    )
                    # 2. Activate new row and sync family metadata
                    await db.execute(
                        """
                        UPDATE uploaded_documents
                        SET version_status = 'active',
                            status = 'indexed',
                            chunk_count = ?,
                            delta_reused_chunks = ?,
                            delta_embedded_chunks = ?,
                            delta_deleted_chunks = ?,
                            stored_path = ?,
                            file_sha256 = ?,
                            visibility = ?,
                            is_approved = ?,
                            strict_local_only = ?,
                            display_name = ?,
                            effective_date = ?,
                            updated_at = ?,
                            visibility_sync_status = 'synced',
                            error_detail = NULL,
                            toc_json = ?
                        WHERE id = ?
                        """,
                        (
                            int(chunk_count),
                            int(delta_reused_chunks),
                            int(delta_embedded_chunks),
                            int(delta_deleted_chunks),
                            stored_path,
                            file_sha256,
                            vis,
                            int(is_approved),
                            1 if strict_local_only else 0,
                            display_name,
                            eff_date,
                            now_iso,
                            toc_json if toc_json else "[]",
                            int(row_id),
                        ),
                    )
                    await db.commit()
                except BaseException:
                    try:
                        await db.rollback()
                    except Exception:
                        pass
                    raise

                async with db.execute(f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE id = ?", (int(row_id),)) as cur:
                    row = await cur.fetchone()
                    return dict(row) if row else {}
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                await asyncio.sleep(0.1 * (2 ** attempt))
                continue
            raise
    return {}


async def mark_version_failed(
    row_id: int,
    *,
    status_label: str = "failed",
    version_status: str = "failed",
    error_detail: Optional[str] = None,
) -> None:
    """Mark a staging/non-active version attempt failed or needs_ocr without touching active v(N-1)."""
    db, lock = await get_db_connection()
    now_iso = _utc_iso_now()
    vstat = version_status if version_status in ("failed", "needs_ocr") else "failed"
    async with lock:
        await db.execute(
            """
            UPDATE uploaded_documents
            SET status = ?,
                version_status = CASE WHEN version_status = 'active' THEN 'active' ELSE ? END,
                is_approved = CASE WHEN version_status = 'active' THEN is_approved ELSE 0 END,
                error_detail = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (status_label, vstat, error_detail, now_iso, int(row_id)),
        )
        await db.commit()


async def record_document(
    filename: str,
    chunk_count: int,
    status: str = "indexed",
    is_approved: Optional[int] = None,
    visibility: Optional[str] = None,
    visibility_sync_status: Optional[str] = None,
    *,
    doc_family_id: Optional[str] = None,
    display_name: Optional[str] = None,
    doc_version: Optional[int] = None,
    version_status: Optional[str] = None,
    file_sha256: Optional[str] = None,
    format_type: Optional[str] = None,
    stored_path: Optional[str] = None,
    strict_local_only: Optional[int] = None,
    delta_reused_chunks: Optional[int] = None,
    delta_embedded_chunks: Optional[int] = None,
    delta_deleted_chunks: Optional[int] = None,
    effective_date: Optional[str] = None,
    error_detail: Optional[str] = None,
    toc_json: Optional[str] = None,
):
    """Upsert active document metadata without resetting existing approval or visibility."""
    db, lock = await get_db_connection()
    insert_approved = 1 if is_approved is None else int(is_approved)
    insert_vis = visibility if visibility in ("public", "admin_only", "quarantined") else "admin_only"
    insert_sync = visibility_sync_status or "synced"
    now_iso = _utc_iso_now()
    eff_date = effective_date or now_iso[:10]
    fmt = format_type or _infer_doc_format_type(filename)
    st_low = str(status or "").strip().lower()
    computed_vstat = version_status or (
        "needs_ocr" if st_low == "needs_ocr"
        else ("failed" if st_low.startswith("failed") else ("staging" if st_low == "processing" else "active"))
    )

    async with lock:
        existing = None
        if doc_family_id:
            async with db.execute(
                f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE doc_family_id = ? ORDER BY CASE version_status WHEN 'active' THEN 0 ELSE 1 END, doc_version DESC, id DESC LIMIT 1",
                (doc_family_id,),
            ) as cur:
                existing = await cur.fetchone()
        if existing is None:
            async with db.execute(
                f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE filename = ? ORDER BY CASE version_status WHEN 'active' THEN 0 ELSE 1 END, doc_version DESC, id DESC LIMIT 1",
                (filename,),
            ) as cur:
                existing = await cur.fetchone()

        if existing is not None:
            ex_dict = dict(existing)
            target_id = int(ex_dict["id"])
            new_app = int(is_approved) if is_approved is not None else int(ex_dict.get("is_approved", 1) or 0)
            new_vis = visibility if visibility in ("public", "admin_only", "quarantined") else ex_dict.get("visibility", "admin_only")
            new_sync = visibility_sync_status if visibility_sync_status is not None else ex_dict.get("visibility_sync_status", "synced")
            new_local = int(strict_local_only) if strict_local_only is not None else int(ex_dict.get("strict_local_only", 0) or 0)
            new_vstat = version_status or (
                "active" if ex_dict.get("version_status") == "active" and not st_low.startswith("failed") and st_low != "needs_ocr"
                else computed_vstat
            )
            await db.execute(
                """
                UPDATE uploaded_documents
                SET chunk_count = ?,
                    status = ?,
                    is_approved = ?,
                    visibility = ?,
                    visibility_sync_status = ?,
                    display_name = COALESCE(?, display_name),
                    doc_version = COALESCE(?, doc_version),
                    version_status = ?,
                    file_sha256 = COALESCE(?, file_sha256),
                    format_type = COALESCE(?, format_type),
                    stored_path = COALESCE(?, stored_path),
                    strict_local_only = ?,
                    delta_reused_chunks = COALESCE(?, delta_reused_chunks),
                    delta_embedded_chunks = COALESCE(?, delta_embedded_chunks),
                    delta_deleted_chunks = COALESCE(?, delta_deleted_chunks),
                    effective_date = COALESCE(?, effective_date),
                    updated_at = ?,
                    error_detail = ?,
                    toc_json = COALESCE(?, toc_json)
                WHERE id = ?
                """,
                (
                    int(chunk_count),
                    status,
                    new_app,
                    new_vis,
                    new_sync,
                    display_name,
                    doc_version,
                    new_vstat,
                    file_sha256,
                    fmt if format_type else None,
                    stored_path,
                    new_local,
                    delta_reused_chunks,
                    delta_embedded_chunks,
                    delta_deleted_chunks,
                    effective_date,
                    now_iso,
                    error_detail,
                    toc_json,
                    target_id,
                ),
            )
        else:
            fam_id = doc_family_id or str(uuid.uuid4())
            await db.execute(
                """
                INSERT INTO uploaded_documents (
                    filename, chunk_count, status, is_approved, visibility, visibility_sync_status,
                    doc_family_id, display_name, doc_version, version_status, file_sha256,
                    format_type, stored_path, strict_local_only,
                    delta_reused_chunks, delta_embedded_chunks, delta_deleted_chunks,
                    effective_date, updated_at, error_detail, toc_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    int(chunk_count),
                    status,
                    insert_approved,
                    insert_vis,
                    insert_sync,
                    fam_id,
                    display_name or filename,
                    int(doc_version or 1),
                    computed_vstat,
                    file_sha256,
                    fmt,
                    stored_path,
                    int(strict_local_only or 0),
                    int(delta_reused_chunks or 0),
                    int(delta_embedded_chunks or 0),
                    int(delta_deleted_chunks or 0),
                    eff_date,
                    now_iso,
                    error_detail,
                    toc_json if toc_json else "[]",
                ),
            )
        await db.commit()


async def delete_document(identifier: str) -> Optional[Dict[str, Any]]:
    """Delete an entire document family (all historical versions) by id, doc_family_id, or filename."""
    db, lock = await get_db_connection()
    async with lock:
        fam_id, row = await _resolve_family_target(db, identifier)
        if fam_id:
            await db.execute("DELETE FROM uploaded_documents WHERE doc_family_id = ?", (fam_id,))
        else:
            await db.execute("DELETE FROM uploaded_documents WHERE filename = ?", (os.path.basename(str(identifier)),))
        await db.commit()
        return row


async def set_document_approval(identifier: str, is_approved: bool) -> bool:
    """Updates approval status across all rows in the resolved document family."""
    db, lock = await get_db_connection()
    val = 1 if is_approved else 0
    async with lock:
        fam_id, _ = await _resolve_family_target(db, identifier)
        if fam_id:
            cursor = await db.execute(
                "UPDATE uploaded_documents SET is_approved = ? WHERE doc_family_id = ?",
                (val, fam_id),
            )
        elif str(identifier).isdigit():
            cursor = await db.execute(
                "UPDATE uploaded_documents SET is_approved = ? WHERE id = ?",
                (val, int(identifier)),
            )
        else:
            cursor = await db.execute(
                "UPDATE uploaded_documents SET is_approved = ? WHERE filename = ?",
                (val, str(identifier)),
            )
        await db.commit()
        return cursor.rowcount > 0


async def set_document_visibility(
    identifier: str,
    visibility: str,
    sync_status: str = "synced",
) -> Optional[Dict[str, Any]]:
    """Update authoritative document visibility and sync status across the resolved document family."""
    if visibility not in ("public", "admin_only", "quarantined"):
        raise ValueError("Invalid visibility value.")
    db, lock = await get_db_connection()
    async with lock:
        fam_id, _ = await _resolve_family_target(db, identifier)
        if fam_id:
            await db.execute(
                "UPDATE uploaded_documents SET visibility = ?, visibility_sync_status = ? WHERE doc_family_id = ?",
                (visibility, sync_status, fam_id),
            )
        elif str(identifier).isdigit():
            await db.execute(
                "UPDATE uploaded_documents SET visibility = ?, visibility_sync_status = ? WHERE id = ?",
                (visibility, sync_status, int(identifier)),
            )
        else:
            await db.execute(
                "UPDATE uploaded_documents SET visibility = ?, visibility_sync_status = ? WHERE filename = ?",
                (visibility, sync_status, str(identifier)),
            )
        await db.commit()
        _, updated = await _resolve_family_target(db, fam_id or identifier)
        return updated


async def set_document_strict_local_only(identifier: str, strict_local_only: bool) -> Optional[Dict[str, Any]]:
    db, lock = await get_db_connection()
    val = 1 if strict_local_only else 0
    async with lock:
        fam_id, _ = await _resolve_family_target(db, identifier)
        if not fam_id:
            return None
        await db.execute(
            "UPDATE uploaded_documents SET strict_local_only = ? WHERE doc_family_id = ?",
            (val, fam_id),
        )
        await db.commit()
        _, updated = await _resolve_family_target(db, fam_id)
        return updated


async def set_document_visibility_sync_status(identifier: str, sync_status: str) -> bool:
    db, lock = await get_db_connection()
    async with lock:
        fam_id, _ = await _resolve_family_target(db, identifier)
        if fam_id:
            cursor = await db.execute(
                "UPDATE uploaded_documents SET visibility_sync_status = ? WHERE doc_family_id = ?",
                (sync_status, fam_id),
            )
        elif str(identifier).isdigit():
            cursor = await db.execute(
                "UPDATE uploaded_documents SET visibility_sync_status = ? WHERE id = ?",
                (sync_status, int(identifier)),
            )
        else:
            cursor = await db.execute(
                "UPDATE uploaded_documents SET visibility_sync_status = ? WHERE filename = ?",
                (sync_status, str(identifier)),
            )
        await db.commit()
        return cursor.rowcount > 0


async def get_document(identifier: str) -> Optional[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        _, row = await _resolve_family_target(db, identifier)
        return row


async def get_document_version(doc_family_id: str, doc_version: int) -> Optional[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE doc_family_id = ? AND doc_version = ? ORDER BY id DESC LIMIT 1",
            (doc_family_id, int(doc_version)),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def list_document_versions(doc_family_id: str) -> List[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"SELECT {_DOC_SELECT_COLS} FROM uploaded_documents WHERE doc_family_id = ? ORDER BY doc_version DESC, id DESC",
            (doc_family_id,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_documents_auth_map(identifiers: List[str]) -> Dict[str, Dict[str, Any]]:
    """Batch-fetch authoritative active-version approval, visibility, and strict_local_only metadata."""
    clean = sorted({str(f).strip() for f in identifiers if f and str(f).strip()})
    if not clean:
        return {}
    placeholders = ",".join("?" for _ in clean)
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"""
            SELECT filename, doc_family_id, doc_version, display_name, effective_date, updated_at,
                   is_approved, visibility, visibility_sync_status, strict_local_only, version_status
            FROM uploaded_documents
            WHERE version_status = 'active'
              AND (filename IN ({placeholders}) OR doc_family_id IN ({placeholders}))
            """,
            tuple(clean) + tuple(clean),
        ) as cursor:
            rows = await cursor.fetchall()
            out: Dict[str, Dict[str, Any]] = {}
            for row in rows:
                d = dict(row)
                if d.get("filename"):
                    out[str(d["filename"])] = d
                if d.get("doc_family_id"):
                    out[str(d["doc_family_id"])] = d
            return out


async def get_documents_toc_map(
    identifiers: List[str],
    *,
    allowed_visibilities: Tuple[str, ...] = ("public",),
    is_local_llm: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """Fetch compact section outlines (toc_json) strictly scoped to active, approved, RBAC-allowed docs."""
    clean = sorted({str(f).strip() for f in identifiers if f and str(f).strip()})
    eff_vis = [v for v in (allowed_visibilities or ("public",)) if v in ("public", "admin_only")]
    if not clean or not eff_vis:
        return {}
    id_ph = ",".join("?" for _ in clean)
    vis_ph = ",".join("?" for _ in eff_vis)
    local_clause = "" if is_local_llm else " AND COALESCE(strict_local_only, 0) = 0"
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"""
            SELECT doc_family_id, filename, COALESCE(toc_json, '[]') AS toc_json
            FROM uploaded_documents
            WHERE version_status = 'active'
              AND is_approved = 1
              AND visibility IN ({vis_ph})
              {local_clause}
              AND (doc_family_id IN ({id_ph}) OR filename IN ({id_ph}))
            """,
            tuple(eff_vis) + tuple(clean) + tuple(clean),
        ) as cursor:
            rows = await cursor.fetchall()
            out: Dict[str, List[Dict[str, Any]]] = {}
            for row in rows:
                raw_toc = row["toc_json"] or "[]"
                try:
                    parsed = json.loads(raw_toc) if isinstance(raw_toc, str) else list(raw_toc)
                except Exception:
                    parsed = []
                if not isinstance(parsed, list):
                    parsed = []
                if row["doc_family_id"]:
                    out[str(row["doc_family_id"])] = parsed
                if row["filename"]:
                    out[str(row["filename"])] = parsed
            return out


async def list_documents(
    approved_only: bool = False,
    allowed_visibilities: Optional[Tuple[str, ...]] = None,
    include_history: bool = False,
) -> List[Dict[str, Any]]:
    db, lock = await get_db_connection()
    clauses = []
    params: List[Any] = []
    if approved_only:
        clauses.append("is_approved = 1")
        clauses.append("version_status = 'active'")
    if allowed_visibilities is not None:
        clean_vis = [v for v in allowed_visibilities if v in ("public", "admin_only")]
        if not clean_vis:
            return []
        placeholders = ",".join("?" for _ in clean_vis)
        clauses.append(f"visibility IN ({placeholders})")
        params.extend(clean_vis)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = (
        f"SELECT {_DOC_SELECT_COLS} "
        f"FROM uploaded_documents {where_sql} "
        "ORDER BY CASE version_status WHEN 'active' THEN 0 WHEN 'indexing' THEN 1 WHEN 'staging' THEN 1 WHEN 'needs_ocr' THEN 2 WHEN 'failed' THEN 3 ELSE 4 END, doc_version DESC, id DESC"
    )
    async with lock:
        async with db.execute(query, tuple(params)) as cursor:
            raw_rows = [dict(row) for row in await cursor.fetchall()]

    if include_history:
        return raw_rows

    # Collapse per doc_family_id into one authoritative current record + latest attempt summary
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    for r in raw_rows:
        fam = str(r.get("doc_family_id") or r.get("filename") or r.get("id"))
        if fam not in grouped:
            grouped[fam] = []
            order.append(fam)
        grouped[fam].append(r)

    result: List[Dict[str, Any]] = []
    for fam in order:
        fam_rows = grouped[fam]
        active = next((x for x in fam_rows if x.get("version_status") == "active"), None)
        head = active or fam_rows[0]
        latest = max(fam_rows, key=lambda x: (int(x.get("doc_version") or 0), int(x.get("id") or 0)))
        head_copy = dict(head)
        head_copy["version_count"] = len(fam_rows)
        head_copy["latest_version"] = int(latest.get("doc_version") or head_copy.get("doc_version") or 1)
        head_copy["latest_status"] = latest.get("status")
        head_copy["latest_version_status"] = latest.get("version_status")
        head_copy["latest_error_detail"] = latest.get("error_detail")
        result.append(head_copy)

    result.sort(key=lambda x: int(x.get("id") or 0), reverse=True)
    return result


async def get_migration_quarantine_report() -> Dict[str, Any]:
    """Return classification & sync summary for legacy quarantined or unsynced documents."""
    docs = await list_documents(approved_only=False)
    quarantined = [d for d in docs if d.get("visibility") == "quarantined"]
    reconcile_needed = [d for d in docs if d.get("visibility_sync_status") != "synced"]
    return {
        "total_documents": len(docs),
        "quarantined_count": len(quarantined),
        "reconcile_needed_count": len(reconcile_needed),
        "quarantined_documents": quarantined,
        "reconcile_needed_documents": reconcile_needed,
    }


async def list_sessions(user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        if user_id is not None:
            query = "SELECT session_id, created_at, title FROM sessions WHERE user_id = ? ORDER BY created_at DESC"
            params: Tuple[Any, ...] = (user_id,)
        else:
            query = "SELECT session_id, created_at, title FROM sessions ORDER BY created_at DESC"
            params = ()
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def rename_session(session_id: str, title: str, user_id: Optional[str] = None) -> bool:
    """Renames an existing session, scoped to user_id when supplied."""
    db, lock = await get_db_connection()
    async with lock:
        if user_id is not None:
            cursor = await db.execute(
                "UPDATE sessions SET title = ? WHERE session_id = ? AND user_id = ?",
                (title.strip(), session_id, user_id),
            )
        else:
            cursor = await db.execute(
                "UPDATE sessions SET title = ? WHERE session_id = ?",
                (title.strip(), session_id),
            )
        await db.commit()
        return cursor.rowcount > 0


async def delete_session(session_id: str, user_id: Optional[str] = None) -> bool:
    """Deletes a session and its associated chat history, scoped to user_id when supplied."""
    db, lock = await get_db_connection()
    async with lock:
        if user_id is not None:
            await db.execute(
                "DELETE FROM chat_history WHERE session_id IN (SELECT session_id FROM sessions WHERE session_id = ? AND user_id = ?)",
                (session_id, user_id),
            )
            cursor = await db.execute(
                "DELETE FROM sessions WHERE session_id = ? AND user_id = ?",
                (session_id, user_id),
            )
        else:
            await db.execute("DELETE FROM chat_history WHERE session_id = ?", (session_id,))
            cursor = await db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        await db.commit()
        return cursor.rowcount > 0


async def delete_user_conversations(user_id: str) -> int:
    """Atomically delete all user-owned chat history, sessions, and LangGraph checkpoints while preserving usage metrics."""
    if not user_id:
        return 0
    session_ids: List[str] = []
    deleted_count = 0
    db, lock = await get_db_connection()
    async with lock:
        try:
            async with db.execute(
                "SELECT session_id FROM sessions WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                rows = await cursor.fetchall()
                session_ids = [str(row["session_id"]) for row in rows if row["session_id"]]

            await db.execute(
                "DELETE FROM chat_history WHERE session_id IN (SELECT session_id FROM sessions WHERE user_id = ?)",
                (user_id,),
            )
            cursor = await db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            await db.commit()
            deleted_count = int(cursor.rowcount or 0)
        except Exception:
            await db.rollback()
            raise

    if session_ids:
        try:
            from app.graph.workflow import delete_graph_checkpoints

            thread_ids = [f"{user_id}::{sid}" for sid in session_ids] + session_ids
            await delete_graph_checkpoints(thread_ids)
        except Exception as exc:
            logger.warning(f"Failed deleting graph checkpoints for user {user_id}: {exc}")

    return deleted_count


# ==========================================
# API USAGE & COST PERSISTENCE AND ANALYTICS
# ==========================================

def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _range_cutoff_iso(range_filter: Optional[str]) -> Optional[str]:
    now = datetime.now(timezone.utc)
    if range_filter == "today":
        return now.strftime("%Y-%m-%dT00:00:00Z")
    if range_filter == "24h":
        return (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if range_filter == "7d":
        return (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if range_filter == "30d":
        return (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _build_analytics_where(
    range_filter: Optional[str] = None,
    capability: Optional[str] = None,
    channel: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Tuple[str, List[Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    cutoff = _range_cutoff_iso(range_filter)
    if cutoff:
        clauses.append("timestamp >= ?")
        params.append(cutoff)
    if capability and capability.strip().lower() not in ("", "all"):
        cap_val = capability.strip().lower()
        clauses.append("COALESCE(capability, service_type) = ?")
        params.append(cap_val)
    if channel and channel.strip().lower() not in ("", "all"):
        clauses.append("channel = ?")
        params.append(channel.strip().lower())
    if user_id and user_id.strip().lower() not in ("", "all"):
        uid_val = user_id.strip()
        if uid_val == "__unattributed__":
            clauses.append("(user_id IS NULL OR user_id = '')")
        else:
            clauses.append("user_id = ?")
            params.append(uid_val)
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


async def record_api_usage(
    request_id: str,
    conversation_id: str,
    service_type: str,
    provider: str,
    model_id: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    audio_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    audio_duration_seconds: float = 0.0,
    character_count: int = 0,
    cost_usd: float = 0.0,
    pricing_version: str = "2026-04-v2",
    is_estimated: bool = False,
    status: str = "success",
    error_message: Optional[str] = None,
    metadata_json: Optional[Any] = None,
    user_id: Optional[str] = None,
    *,
    session_id: Optional[str] = None,
    channel: Optional[str] = None,
    capability: Optional[str] = None,
    operation: Optional[str] = None,
    thinking_tokens: int = 0,
    billable_units: Optional[float] = None,
    unit_type: Optional[str] = None,
    pricing_status: Optional[str] = None,
    usage_source: Optional[str] = None,
    latency_ms: float = 0.0,
    timestamp_iso: Optional[str] = None,
) -> int:
    """Records a single provider request/response telemetry item into api_usage_records."""
    try:
        from app.core.pricing import normalize_provider_name

        t0 = time.perf_counter()
        norm_provider = normalize_provider_name(provider)
        eff_capability = (capability or service_type or "llm").strip().lower()
        eff_session_id = session_id or conversation_id or None
        eff_convo_id = conversation_id or session_id or ""
        eff_channel = (channel or "").strip().lower() or (
            "voice_live"
            if eff_capability == "live_model"
            else "voice_modular"
            if eff_capability in ("stt", "tts")
            else "ingestion"
            if eff_capability in ("embedding", "rerank")
            else "text"
        )
        eff_operation = (operation or "").strip().lower() or (
            "stt_transcribe"
            if eff_capability == "stt"
            else "tts_synthesize"
            if eff_capability == "tts"
            else "live_audio_turn"
            if eff_capability == "live_model"
            else "kb_embed_query"
            if eff_capability == "embedding"
            else "rerank"
            if eff_capability == "rerank"
            else "rag_synthesis"
        )
        eff_usage_source = usage_source or ("estimated" if is_estimated else "provider_exact")
        eff_pricing_status = pricing_status or (
            "local_free"
            if norm_provider == "local"
            else "unpriced"
            if (float(cost_usd or 0.0) == 0.0 and status == "success" and norm_provider != "local")
            else ("estimated" if is_estimated else "exact")
        )
        eff_unit_type = unit_type or (
            "audio_seconds"
            if eff_capability == "stt" and audio_duration_seconds > 0 and audio_input_tokens == 0
            else "characters"
            if eff_capability == "tts" and character_count > 0 and audio_output_tokens == 0
            else "tokens"
        )
        if billable_units is None:
            if eff_unit_type == "audio_seconds":
                eff_billable_units = float(audio_duration_seconds or 0.0)
            elif eff_unit_type == "characters":
                eff_billable_units = float(character_count or 0)
            else:
                eff_billable_units = float(
                    int(input_tokens or 0)
                    + int(output_tokens or 0)
                    + int(thinking_tokens or 0)
                    + int(audio_input_tokens or 0)
                    + int(audio_output_tokens or 0)
                )
        else:
            eff_billable_units = float(billable_units)

        eff_ts = timestamp_iso or _utc_iso_now()
        meta_str = metadata_json if metadata_json is not None else "{}"
        if not isinstance(meta_str, str):
            try:
                meta_str = json.dumps(meta_str)
            except Exception:
                meta_str = "{}"

        record_id = 0
        for attempt in range(5):
            try:
                db, lock = await get_db_connection()
                async with lock:
                    try:
                        # Only auto-create sessions for real user conversations (not ingestion/system telemetry)
                        if eff_convo_id and eff_channel not in ("ingestion", "system"):
                            await db.execute(
                                "INSERT OR IGNORE INTO sessions (session_id, title, user_id) VALUES (?, ?, ?)",
                                (eff_convo_id, f"Session {eff_convo_id[:8]}", user_id),
                            )
                        cursor = await db.execute(
                            """
                            INSERT INTO api_usage_records (
                                request_id, conversation_id, session_id, service_type, channel, capability, operation,
                                provider, model_id, timestamp,
                                input_tokens, output_tokens, cached_tokens, thinking_tokens,
                                audio_input_tokens, audio_output_tokens, audio_duration_seconds, character_count,
                                billable_units, unit_type, cost_usd, pricing_version, pricing_status, usage_source,
                                is_estimated, latency_ms, status, error_message, metadata_json, user_id
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                request_id, eff_convo_id, eff_session_id, service_type, eff_channel, eff_capability, eff_operation,
                                norm_provider, model_id, eff_ts,
                                int(input_tokens or 0), int(output_tokens or 0), int(cached_tokens or 0), int(thinking_tokens or 0),
                                int(audio_input_tokens or 0), int(audio_output_tokens or 0), float(audio_duration_seconds or 0.0), int(character_count or 0),
                                eff_billable_units, eff_unit_type, float(cost_usd or 0.0), pricing_version, eff_pricing_status, eff_usage_source,
                                1 if is_estimated else 0, round(float(latency_ms or 0.0), 2), status, error_message, meta_str, user_id,
                            ),
                        )
                        await db.commit()
                        record_id = cursor.lastrowid or 0
                    except BaseException:
                        try:
                            await db.rollback()
                        except Exception:
                            pass
                        raise
                break
            except sqlite3.OperationalError as db_err:
                if "locked" in str(db_err).lower() and attempt < 4:
                    await asyncio.sleep(0.1 * (2 ** attempt))
                    continue
                raise
        logger.info(
            f"[PERF][telemetry_write] Recorded {eff_capability}/{eff_operation} ({norm_provider}/{model_id}, {eff_pricing_status}): "
            f"cost=${float(cost_usd or 0.0):.6f} took {(time.perf_counter() - t0)*1000:.2f}ms"
        )
        if user_id:
            try:
                from app.core.quotas import invalidate_quota_cache
                invalidate_quota_cache(user_id)
            except Exception:
                pass
        return record_id
    except Exception as e:
        logger.error(f"Failed to record API usage telemetry: {e}", exc_info=True)
        return 0


async def record_usage_event(
    *,
    request_id: str,
    session_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
    user_id: Optional[str] = None,
    channel: str,
    capability: str,
    operation: str,
    provider: str,
    model_id: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    cached_text_tokens: Optional[int] = None,
    cached_audio_tokens: Optional[int] = None,
    thinking_tokens: int = 0,
    audio_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    audio_duration_seconds: float = 0.0,
    character_count: int = 0,
    requests_count: int = 1,
    provider_cost_usd: Optional[float] = None,
    usage_source: str = "provider_exact",
    latency_ms: float = 0.0,
    status: str = "success",
    error_message: Optional[str] = None,
    metadata_json: Optional[Any] = None,
) -> int:
    """Computes modality-aware cost via centralized pricing engine and writes telemetry row."""
    from app.core.pricing import ACTIVE_PRICING_VERSION, calculate_cost_detailed, normalize_provider_name

    norm_prov = normalize_provider_name(provider)
    eff_cap = (capability or "llm").strip().lower()
    legacy_service_type = "llm" if eff_cap == "live_model" else eff_cap

    if status == "success" or status == "dropped":
        pricing_res = calculate_cost_detailed(
            model_id=model_id,
            service_type=eff_cap,
            provider=norm_prov,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            cached_text_tokens=cached_text_tokens,
            cached_audio_tokens=cached_audio_tokens,
            thinking_tokens=thinking_tokens,
            audio_input_tokens=audio_input_tokens,
            audio_output_tokens=audio_output_tokens,
            audio_duration_seconds=audio_duration_seconds,
            character_count=character_count,
            requests_count=requests_count,
            provider_cost_usd=provider_cost_usd,
            usage_source=usage_source,
            pricing_version=ACTIVE_PRICING_VERSION,
        )
    else:
        pricing_res = {
            "cost_usd": 0.0,
            "is_estimated": False,
            "pricing_status": "local_free" if norm_prov == "local" else "exact",
            "billable_units": float(max(1, int(requests_count or 1))),
            "unit_type": "requests",
        }

    return await record_api_usage(
        request_id=request_id,
        conversation_id=conversation_id or session_id or "",
        session_id=session_id or conversation_id,
        service_type=legacy_service_type,
        channel=channel,
        capability=eff_cap,
        operation=operation,
        provider=norm_prov,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        thinking_tokens=thinking_tokens,
        audio_input_tokens=audio_input_tokens,
        audio_output_tokens=audio_output_tokens,
        audio_duration_seconds=audio_duration_seconds,
        character_count=character_count,
        billable_units=pricing_res["billable_units"],
        unit_type=pricing_res["unit_type"],
        cost_usd=pricing_res["cost_usd"],
        pricing_version=ACTIVE_PRICING_VERSION,
        pricing_status=pricing_res["pricing_status"],
        usage_source=usage_source,
        is_estimated=pricing_res["is_estimated"],
        latency_ms=latency_ms,
        status=status,
        error_message=error_message,
        metadata_json=metadata_json,
        user_id=user_id,
    )


def _on_telemetry_task_done(task: asyncio.Task) -> None:
    _BACKGROUND_TELEMETRY_TASKS.discard(task)
    if task.cancelled():
        return
    try:
        exc = task.exception()
        if exc is not None:
            logger.warning(f"[Telemetry] Background usage task failed: {exc}")
    except Exception as cb_err:
        logger.warning(f"[Telemetry] Done callback inspection failed: {cb_err}")


def record_usage_background(**kwargs: Any) -> Optional[asyncio.Task]:
    """Schedules record_usage_event without blocking caller, holding a strong task reference."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("[Telemetry] No active event loop for background telemetry write.")
        return None
    task = loop.create_task(record_usage_event(**kwargs))
    _BACKGROUND_TELEMETRY_TASKS.add(task)
    task.add_done_callback(_on_telemetry_task_done)
    return task


async def get_analytics_overview(
    range_filter: Optional[str] = None,
    capability: Optional[str] = None,
    channel: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Computes global usage & cost metrics across all modalities, providers, operations, and users."""
    where_clause, params = _build_analytics_where(range_filter, capability, channel, user_id)

    db, lock = await get_db_connection()
    async with lock:
        # 1. Totals & modality spend
        async with db.execute(
            f"""
            SELECT 
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as total_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'stt' THEN cost_usd ELSE 0.0 END), 0.0), 6) as stt_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'llm' THEN cost_usd ELSE 0.0 END), 0.0), 6) as llm_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'live_model' THEN cost_usd ELSE 0.0 END), 0.0), 6) as live_model_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'tts' THEN cost_usd ELSE 0.0 END), 0.0), 6) as tts_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'embedding' THEN cost_usd ELSE 0.0 END), 0.0), 6) as embedding_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'rerank' THEN cost_usd ELSE 0.0 END), 0.0), 6) as rerank_cost_usd,
                COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                COALESCE(SUM(output_tokens), 0) as total_output_tokens,
                COALESCE(SUM(cached_tokens), 0) as total_cached_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as total_thinking_tokens,
                COALESCE(SUM(audio_input_tokens), 0) as total_audio_input_tokens,
                COALESCE(SUM(audio_output_tokens), 0) as total_audio_output_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as total_audio_duration_seconds,
                COALESCE(SUM(character_count), 0) as total_characters,
                SUM(CASE WHEN pricing_status = 'unpriced' THEN 1 ELSE 0 END) as unpriced_request_count,
                SUM(CASE WHEN pricing_status = 'local_free' THEN 1 ELSE 0 END) as local_free_requests,
                COALESCE(SUM(CASE WHEN pricing_status = 'local_free' THEN (input_tokens + output_tokens + COALESCE(thinking_tokens, 0)) ELSE 0 END), 0) as local_free_tokens,
                COUNT(DISTINCT NULLIF(COALESCE(session_id, conversation_id), '')) as total_conversations
            FROM api_usage_records
            {where_clause}
            """,
            params,
        ) as cursor:
            summary = dict(await cursor.fetchone() or {})

        tot_cost = float(summary.get("total_cost_usd", 0.0) or 0.0)

        # 2. Unpriced cloud models list
        unpriced_where = (
            (where_clause + " AND pricing_status = 'unpriced'")
            if where_clause
            else "WHERE pricing_status = 'unpriced'"
        )
        async with db.execute(
            f"""
            SELECT DISTINCT provider || '/' || model_id as model_key
            FROM api_usage_records
            {unpriced_where}
            ORDER BY model_key ASC
            """,
            params,
        ) as cursor:
            unpriced_models = [r[0] for r in await cursor.fetchall() if r and r[0]]

        # 3. Model & Capability breakdown
        async with db.execute(
            f"""
            SELECT 
                COALESCE(capability, service_type) as capability,
                service_type,
                provider,
                model_id,
                COALESCE(pricing_status, 'estimated') as pricing_status,
                COALESCE(unit_type, 'tokens') as unit_type,
                COALESCE(SUM(input_tokens), 0) as input_tokens,
                COALESCE(SUM(output_tokens), 0) as output_tokens,
                COALESCE(SUM(cached_tokens), 0) as cached_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as thinking_tokens,
                COALESCE(SUM(audio_input_tokens), 0) as audio_input_tokens,
                COALESCE(SUM(audio_output_tokens), 0) as audio_output_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as audio_duration_seconds,
                COALESCE(SUM(character_count), 0) as character_count,
                ROUND(COALESCE(SUM(COALESCE(billable_units, 0.0)), 0.0), 2) as billable_units,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as cost_usd,
                COUNT(*) as request_count
            FROM api_usage_records
            {where_clause}
            GROUP BY COALESCE(capability, service_type), service_type, provider, model_id, COALESCE(pricing_status, 'estimated'), COALESCE(unit_type, 'tokens')
            ORDER BY cost_usd DESC, request_count DESC
            """,
            params,
        ) as cursor:
            model_breakdown = []
            for row in await cursor.fetchall():
                d = dict(row)
                c_usd = float(d.get("cost_usd") or 0.0)
                d["pct_of_total_spend"] = round((c_usd / tot_cost) * 100.0, 2) if tot_cost > 0 else 0.0
                model_breakdown.append(d)

        # 4. Operation / Feature breakdown
        async with db.execute(
            f"""
            SELECT 
                COALESCE(operation, service_type) as operation,
                COALESCE(capability, service_type) as capability,
                COALESCE(channel, 'text') as channel,
                COUNT(*) as request_count,
                COALESCE(SUM(input_tokens), 0) as input_tokens,
                COALESCE(SUM(output_tokens), 0) as output_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as thinking_tokens,
                COALESCE(SUM(audio_input_tokens + audio_output_tokens), 0) as audio_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as audio_duration_seconds,
                COALESCE(SUM(character_count), 0) as character_count,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as cost_usd
            FROM api_usage_records
            {where_clause}
            GROUP BY COALESCE(operation, service_type), COALESCE(capability, service_type), COALESCE(channel, 'text')
            ORDER BY cost_usd DESC, request_count DESC
            """,
            params,
        ) as cursor:
            operation_breakdown = [dict(r) for r in await cursor.fetchall()]

        # 5. User spend breakdown
        async with db.execute(
            f"""
            SELECT 
                COALESCE(NULLIF(user_id, ''), '__unattributed__') as user_id,
                COUNT(*) as request_count,
                COALESCE(SUM(input_tokens + output_tokens + COALESCE(thinking_tokens, 0) + audio_input_tokens + audio_output_tokens), 0) as total_tokens,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as cost_usd
            FROM api_usage_records
            {where_clause}
            GROUP BY COALESCE(NULLIF(user_id, ''), '__unattributed__')
            ORDER BY cost_usd DESC, request_count DESC
            """,
            params,
        ) as cursor:
            user_breakdown = [dict(r) for r in await cursor.fetchall()]

        # 6. Daily time-series (uses timestamp index cleanly)
        if where_clause:
            ts_where = where_clause
            ts_params = params
        else:
            ts_where = "WHERE timestamp >= ?"
            ts_params = [_range_cutoff_iso("30d")]
        async with db.execute(
            f"""
            SELECT 
                substr(timestamp, 1, 10) as date,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as cost_usd,
                COALESCE(SUM(input_tokens + output_tokens), 0) as total_tokens,
                COALESCE(SUM(audio_input_tokens + audio_output_tokens), 0) as audio_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as thinking_tokens,
                COUNT(*) as request_count
            FROM api_usage_records
            {ts_where}
            GROUP BY substr(timestamp, 1, 10)
            ORDER BY date ASC
            """,
            ts_params,
        ) as cursor:
            daily_timeseries = [dict(r) for r in await cursor.fetchall()]

    tot_convo = summary.get("total_conversations", 0) or 0
    tot_audio_sec = float(summary.get("total_audio_duration_seconds", 0.0) or 0.0)
    tot_audio_min = tot_audio_sec / 60.0 if tot_audio_sec > 0 else 0.0

    cost_per_convo = round(tot_cost / tot_convo, 6) if tot_convo > 0 else 0.0
    cost_per_minute = round(tot_cost / tot_audio_min, 6) if tot_audio_min > 0 else 0.0

    return {
        "total_cost_usd": tot_cost,
        "stt_cost_usd": float(summary.get("stt_cost_usd", 0.0) or 0.0),
        "llm_cost_usd": float(summary.get("llm_cost_usd", 0.0) or 0.0),
        "live_model_cost_usd": float(summary.get("live_model_cost_usd", 0.0) or 0.0),
        "tts_cost_usd": float(summary.get("tts_cost_usd", 0.0) or 0.0),
        "embedding_cost_usd": float(summary.get("embedding_cost_usd", 0.0) or 0.0),
        "rerank_cost_usd": float(summary.get("rerank_cost_usd", 0.0) or 0.0),
        "cost_per_conversation": cost_per_convo,
        "cost_per_minute": cost_per_minute,
        "total_conversations": tot_convo,
        "total_requests": int(summary.get("total_requests", 0) or 0),
        "failed_requests": int(summary.get("failed_requests", 0) or 0),
        "unpriced_request_count": int(summary.get("unpriced_request_count", 0) or 0),
        "unpriced_models": unpriced_models,
        "local_free_requests": int(summary.get("local_free_requests", 0) or 0),
        "local_free_tokens": int(summary.get("local_free_tokens", 0) or 0),
        "total_input_tokens": int(summary.get("total_input_tokens", 0) or 0),
        "total_output_tokens": int(summary.get("total_output_tokens", 0) or 0),
        "total_cached_tokens": int(summary.get("total_cached_tokens", 0) or 0),
        "total_thinking_tokens": int(summary.get("total_thinking_tokens", 0) or 0),
        "total_audio_input_tokens": int(summary.get("total_audio_input_tokens", 0) or 0),
        "total_audio_output_tokens": int(summary.get("total_audio_output_tokens", 0) or 0),
        "total_audio_duration_seconds": tot_audio_sec,
        "total_characters": int(summary.get("total_characters", 0) or 0),
        "model_breakdown": model_breakdown,
        "operation_breakdown": operation_breakdown,
        "user_breakdown": user_breakdown,
        "daily_timeseries": daily_timeseries,
        "range_filter": range_filter or "all",
    }


async def get_analytics_conversations(
    limit: int = 50,
    offset: int = 0,
    range_filter: Optional[str] = None,
    capability: Optional[str] = None,
    channel: Optional[str] = None,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieves session-level cost and usage summaries matching active filters."""
    where_clause, params = _build_analytics_where(range_filter, capability, channel, user_id)
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"""
            SELECT 
                COALESCE(session_id, conversation_id) as conversation_id,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as total_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'stt' THEN cost_usd ELSE 0.0 END), 0.0), 6) as stt_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'llm' THEN cost_usd ELSE 0.0 END), 0.0), 6) as llm_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'live_model' THEN cost_usd ELSE 0.0 END), 0.0), 6) as live_model_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN COALESCE(capability, service_type) = 'tts' THEN cost_usd ELSE 0.0 END), 0.0), 6) as tts_cost_usd,
                COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                COALESCE(SUM(output_tokens), 0) as total_output_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as total_thinking_tokens,
                COALESCE(SUM(audio_input_tokens), 0) as total_audio_input_tokens,
                COALESCE(SUM(audio_output_tokens), 0) as total_audio_output_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as total_audio_duration_seconds,
                MIN(timestamp) as first_activity,
                MAX(timestamp) as last_activity
            FROM api_usage_records
            {where_clause}
            GROUP BY COALESCE(session_id, conversation_id)
            ORDER BY last_activity DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_conversation_usage(conversation_id: str) -> List[Dict[str, Any]]:
    """Retrieves the full chronological list of provider API calls for a conversation."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            """
            SELECT 
                id, request_id, conversation_id, session_id, service_type, capability, channel, operation,
                provider, model_id, timestamp, input_tokens, output_tokens, cached_tokens, thinking_tokens,
                audio_input_tokens, audio_output_tokens, audio_duration_seconds,
                character_count, billable_units, unit_type, cost_usd, pricing_version, pricing_status,
                usage_source, is_estimated, latency_ms, status, error_message, metadata_json, user_id
            FROM api_usage_records
            WHERE conversation_id = ? OR session_id = ?
            ORDER BY id ASC
            """,
            (conversation_id, conversation_id),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_provider_breakdown(
    range_filter: Optional[str] = None,
    capability: Optional[str] = None,
    channel: Optional[str] = None,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieves aggregated metrics by provider, capability, and model."""
    where_clause, params = _build_analytics_where(range_filter, capability, channel, user_id)
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            f"""
            SELECT 
                provider,
                COALESCE(capability, service_type) as capability,
                service_type,
                model_id,
                COALESCE(pricing_status, 'estimated') as pricing_status,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as total_cost_usd,
                COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                COALESCE(SUM(output_tokens), 0) as total_output_tokens,
                COALESCE(SUM(COALESCE(thinking_tokens, 0)), 0) as total_thinking_tokens,
                COALESCE(SUM(audio_input_tokens + audio_output_tokens), 0) as total_audio_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as total_audio_duration_seconds
            FROM api_usage_records
            {where_clause}
            GROUP BY provider, COALESCE(capability, service_type), service_type, model_id, COALESCE(pricing_status, 'estimated')
            ORDER BY total_cost_usd DESC, total_requests DESC
            """,
            params,
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_usage_events(
    range_filter: Optional[str] = None,
    capability: Optional[str] = None,
    channel: Optional[str] = None,
    user_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """Returns paginated granular usage events for the admin ledger and CSV export."""
    where_clause, params = _build_analytics_where(range_filter, capability, channel, user_id)
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(f"SELECT COUNT(*) FROM api_usage_records {where_clause}", params) as cur:
            row = await cur.fetchone()
            total = int(row[0] or 0) if row else 0
        async with db.execute(
            f"""
            SELECT 
                id, timestamp, request_id, COALESCE(session_id, conversation_id) as session_id,
                user_id, channel, COALESCE(capability, service_type) as capability,
                COALESCE(operation, service_type) as operation,
                provider, model_id, input_tokens, output_tokens, cached_tokens,
                COALESCE(thinking_tokens, 0) as thinking_tokens,
                audio_input_tokens, audio_output_tokens,
                ROUND(COALESCE(audio_duration_seconds, 0.0), 2) as audio_duration_seconds,
                character_count, COALESCE(billable_units, 0.0) as billable_units,
                COALESCE(unit_type, 'tokens') as unit_type,
                ROUND(COALESCE(cost_usd, 0.0), 8) as cost_usd,
                COALESCE(pricing_status, 'estimated') as pricing_status,
                COALESCE(usage_source, 'estimated') as usage_source,
                ROUND(COALESCE(latency_ms, 0.0), 2) as latency_ms,
                status, error_message
            FROM api_usage_records
            {where_clause}
            ORDER BY timestamp DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ) as cur:
            items = [dict(r) for r in await cur.fetchall()]
    return {"total": total, "limit": limit, "offset": offset, "items": items}
