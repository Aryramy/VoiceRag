import asyncio
import aiosqlite
import logging
import os
import sqlite3
import time
import json
import weakref
from typing import List, Dict, Any, Tuple, Optional

logger = logging.getLogger("database")
logging.getLogger("aiosqlite").setLevel(logging.WARNING)
DB_PATH = os.path.abspath("./app.db")

# Per-event-loop persistent SQLite connection + mutex lock to prevent per-turn connect overhead
# while remaining safe across concurrent asyncio tasks and separate test event loops.
_loop_connections: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Tuple[aiosqlite.Connection, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)
_loop_init_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = (
    weakref.WeakKeyDictionary()
)


def init_db_sync():
    """Synchronously initializes local user-space SQLite tables and enables WAL mode."""
    with sqlite3.connect(DB_PATH, timeout=30.0) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                title TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                sender TEXT,
                content TEXT,
                citations_json TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(session_id) REFERENCES sessions(session_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS uploaded_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT UNIQUE,
                chunk_count INTEGER,
                status TEXT,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_approved INTEGER DEFAULT 1
            )
        """)
        # Idempotent migration for is_approved column
        cursor = db.execute("PRAGMA table_info(uploaded_documents)")
        cols = [row[1] for row in cursor.fetchall()]
        if "is_approved" not in cols:
            db.execute("ALTER TABLE uploaded_documents ADD COLUMN is_approved INTEGER DEFAULT 1")
            db.execute("UPDATE uploaded_documents SET is_approved = 1 WHERE is_approved IS NULL")
        db.execute("""
            CREATE TABLE IF NOT EXISTS api_usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT,
                conversation_id TEXT,
                service_type TEXT NOT NULL,
                provider TEXT NOT NULL,
                model_id TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cached_tokens INTEGER DEFAULT 0,
                audio_input_tokens INTEGER DEFAULT 0,
                audio_output_tokens INTEGER DEFAULT 0,
                audio_duration_seconds REAL DEFAULT 0.0,
                character_count INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0.0,
                pricing_version TEXT DEFAULT '2026-03-v1',
                is_estimated INTEGER DEFAULT 0,
                status TEXT DEFAULT 'success',
                error_message TEXT DEFAULT NULL,
                metadata_json TEXT DEFAULT '{}'
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_convo_ts ON api_usage_records (conversation_id, timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_ts ON api_usage_records (timestamp)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_provider_service ON api_usage_records (provider, service_type)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_request_id ON api_usage_records (request_id)")
        # Idempotent migration to normalize provider names
        try:
            db.execute("UPDATE api_usage_records SET provider = 'gemini' WHERE provider = 'google-gemini'")
            db.execute("UPDATE api_usage_records SET provider = 'cheaperinference' WHERE provider = 'cheaper_inference'")
        except sqlite3.OperationalError:
            pass

        db.execute("""
            CREATE VIEW IF NOT EXISTS v_session_usage_summary AS
            SELECT 
                conversation_id,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(SUM(cost_usd), 6) as total_cost_usd,
                ROUND(SUM(CASE WHEN service_type = 'stt' THEN cost_usd ELSE 0.0 END), 6) as stt_cost_usd,
                ROUND(SUM(CASE WHEN service_type = 'llm' THEN cost_usd ELSE 0.0 END), 6) as llm_cost_usd,
                ROUND(SUM(CASE WHEN service_type = 'tts' THEN cost_usd ELSE 0.0 END), 6) as tts_cost_usd,
                SUM(input_tokens) as total_input_tokens,
                SUM(output_tokens) as total_output_tokens,
                SUM(audio_input_tokens) as total_audio_input_tokens,
                SUM(audio_output_tokens) as total_audio_output_tokens,
                ROUND(SUM(audio_duration_seconds), 2) as total_audio_duration_seconds,
                MIN(timestamp) as first_activity,
                MAX(timestamp) as last_activity
            FROM api_usage_records
            GROUP BY conversation_id
        """)

        db.execute("""
            CREATE VIEW IF NOT EXISTS v_provider_breakdown AS
            SELECT 
                provider,
                service_type,
                model_id,
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(SUM(cost_usd), 6) as total_cost_usd,
                SUM(input_tokens) as total_input_tokens,
                SUM(output_tokens) as total_output_tokens,
                SUM(audio_input_tokens + audio_output_tokens) as total_audio_tokens,
                ROUND(SUM(audio_duration_seconds), 2) as total_audio_duration_seconds
            FROM api_usage_records
            GROUP BY provider, service_type, model_id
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
        conn = await aiosqlite.connect(DB_PATH, timeout=30.0)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=30000")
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


async def save_chat_message(session_id: str, sender: str, content: str, citations_json: str = "[]"):
    t0 = time.perf_counter()
    for attempt in range(5):
        try:
            db, lock = await get_db_connection()
            async with lock:
                await db.execute(
                    "INSERT OR IGNORE INTO sessions (session_id, title) VALUES (?, ?)",
                    (session_id, f"Session {session_id[:8]}"),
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


async def get_chat_history(session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    t0 = time.perf_counter()
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            "SELECT sender, content, citations_json, timestamp FROM chat_history WHERE session_id = ? ORDER BY id ASC LIMIT ?",
            (session_id, limit),
        ) as cursor:
            rows = await cursor.fetchall()
    logger.info(f"[PERF][db_read] get_chat_history(rows={len(rows)}) took {(time.perf_counter() - t0)*1000:.2f}ms")
    return [dict(row) for row in rows]


async def record_document(filename: str, chunk_count: int, status: str = "indexed", is_approved: int = 1):
    db, lock = await get_db_connection()
    async with lock:
        await db.execute(
            "INSERT OR REPLACE INTO uploaded_documents (filename, chunk_count, status, is_approved) VALUES (?, ?, ?, ?)",
            (filename, chunk_count, status, is_approved),
        )
        await db.commit()


async def delete_document(filename: str):
    db, lock = await get_db_connection()
    async with lock:
        await db.execute("DELETE FROM uploaded_documents WHERE filename = ?", (filename,))
        await db.commit()


async def set_document_approval(identifier: str, is_approved: bool) -> bool:
    """Updates approval status by doc id or filename."""
    db, lock = await get_db_connection()
    val = 1 if is_approved else 0
    async with lock:
        if str(identifier).isdigit():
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


async def get_document(identifier: str) -> Optional[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        if str(identifier).isdigit():
            async with db.execute(
                "SELECT id, filename, chunk_count, status, uploaded_at, is_approved FROM uploaded_documents WHERE id = ?",
                (int(identifier),),
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None
        else:
            async with db.execute(
                "SELECT id, filename, chunk_count, status, uploaded_at, is_approved FROM uploaded_documents WHERE filename = ?",
                (str(identifier),),
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None


async def list_documents(approved_only: bool = False) -> List[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        if approved_only:
            query = "SELECT id, filename, chunk_count, status, uploaded_at, is_approved FROM uploaded_documents WHERE is_approved = 1 ORDER BY id DESC"
        else:
            query = "SELECT id, filename, chunk_count, status, uploaded_at, is_approved FROM uploaded_documents ORDER BY id DESC"
        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def list_sessions() -> List[Dict[str, Any]]:
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute(
            "SELECT session_id, created_at, title FROM sessions ORDER BY created_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def rename_session(session_id: str, title: str) -> bool:
    """Renames an existing session."""
    db, lock = await get_db_connection()
    async with lock:
        cursor = await db.execute(
            "UPDATE sessions SET title = ? WHERE session_id = ?",
            (title.strip(), session_id),
        )
        await db.commit()
        return cursor.rowcount > 0


async def delete_session(session_id: str) -> bool:
    """Deletes a session and its associated chat history."""
    db, lock = await get_db_connection()
    async with lock:
        await db.execute("DELETE FROM chat_history WHERE session_id = ?", (session_id,))
        cursor = await db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        await db.commit()
        return cursor.rowcount > 0


# ==========================================
# API USAGE & COST PERSISTENCE AND ANALYTICS
# ==========================================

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
    pricing_version: str = "2026-03-v1",
    is_estimated: bool = False,
    status: str = "success",
    error_message: Optional[str] = None,
    metadata_json: Optional[str] = None,
) -> int:
    """Records a single provider request/response telemetry item into api_usage_records."""
    try:
        t0 = time.perf_counter()
        if provider == "google-gemini":
            provider = "gemini"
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
                    if conversation_id:
                        await db.execute(
                            "INSERT OR IGNORE INTO sessions (session_id, title) VALUES (?, ?)",
                            (conversation_id, f"Session {conversation_id[:8]}"),
                        )
                    cursor = await db.execute(
                        """
                        INSERT INTO api_usage_records (
                            request_id, conversation_id, service_type, provider, model_id,
                            input_tokens, output_tokens, cached_tokens, audio_input_tokens,
                            audio_output_tokens, audio_duration_seconds, character_count,
                            cost_usd, pricing_version, is_estimated, status, error_message, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            request_id, conversation_id, service_type, provider, model_id,
                            input_tokens, output_tokens, cached_tokens, audio_input_tokens,
                            audio_output_tokens, audio_duration_seconds, character_count,
                            cost_usd, pricing_version, 1 if is_estimated else 0, status,
                            error_message, meta_str
                        )
                    )
                    await db.commit()
                    record_id = cursor.lastrowid or 0
                break
            except sqlite3.OperationalError as db_err:
                if "locked" in str(db_err).lower() and attempt < 4:
                    await asyncio.sleep(0.1 * (2 ** attempt))
                    continue
                raise
        logger.info(
            f"[PERF][telemetry_write] Recorded {service_type} usage ({provider}/{model_id}): "
            f"cost=${cost_usd:.6f} took {(time.perf_counter() - t0)*1000:.2f}ms"
        )
        return record_id
    except Exception as e:
        logger.error(f"Failed to record API usage telemetry: {e}", exc_info=True)
        return 0


async def get_analytics_overview(range_filter: Optional[str] = None) -> Dict[str, Any]:
    """Computes global usage & cost metrics across all conversations and providers,
    optionally filtering by range ('24h', '7d', '30d', 'all').
    """
    where_clause = ""
    if range_filter == "24h":
        where_clause = "WHERE timestamp >= datetime('now', '-24 hours')"
    elif range_filter == "7d":
        where_clause = "WHERE timestamp >= datetime('now', '-7 days')"
    elif range_filter == "30d":
        where_clause = "WHERE timestamp >= datetime('now', '-30 days')"

    db, lock = await get_db_connection()
    async with lock:
        # 1. Totals
        async with db.execute(f"""
            SELECT 
                COUNT(*) as total_requests,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) as failed_requests,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as total_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN service_type = 'stt' THEN cost_usd ELSE 0.0 END), 0.0), 6) as stt_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN service_type = 'llm' THEN cost_usd ELSE 0.0 END), 0.0), 6) as llm_cost_usd,
                ROUND(COALESCE(SUM(CASE WHEN service_type = 'tts' THEN cost_usd ELSE 0.0 END), 0.0), 6) as tts_cost_usd,
                COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                COALESCE(SUM(output_tokens), 0) as total_output_tokens,
                COALESCE(SUM(cached_tokens), 0) as total_cached_tokens,
                COALESCE(SUM(audio_input_tokens), 0) as total_audio_input_tokens,
                COALESCE(SUM(audio_output_tokens), 0) as total_audio_output_tokens,
                ROUND(COALESCE(SUM(audio_duration_seconds), 0.0), 2) as total_audio_duration_seconds,
                COUNT(DISTINCT conversation_id) as total_conversations
            FROM api_usage_records
            {where_clause}
        """) as cursor:
            summary = dict(await cursor.fetchone() or {})

        # 2. Token counts per model
        async with db.execute(f"""
            SELECT 
                model_id,
                provider,
                service_type,
                SUM(input_tokens) as input_tokens,
                SUM(output_tokens) as output_tokens,
                SUM(audio_input_tokens) as audio_input_tokens,
                SUM(audio_output_tokens) as audio_output_tokens,
                ROUND(SUM(cost_usd), 6) as cost_usd,
                COUNT(*) as request_count
            FROM api_usage_records
            {where_clause}
            GROUP BY model_id, provider, service_type
            ORDER BY cost_usd DESC
        """) as cursor:
            model_breakdown = [dict(r) for r in await cursor.fetchall()]

        # 3. Daily time-series aggregation for trend charts
        ts_where = where_clause or "WHERE timestamp >= datetime('now', '-30 days')"
        async with db.execute(f"""
            SELECT 
                DATE(timestamp) as date,
                ROUND(COALESCE(SUM(cost_usd), 0.0), 6) as cost_usd,
                COALESCE(SUM(input_tokens + output_tokens), 0) as total_tokens,
                COUNT(*) as request_count
            FROM api_usage_records
            {ts_where}
            GROUP BY DATE(timestamp)
            ORDER BY date ASC
        """) as cursor:
            daily_timeseries = [dict(r) for r in await cursor.fetchall()]

    # Derived metrics
    tot_convo = summary.get("total_conversations", 0) or 0
    tot_cost = summary.get("total_cost_usd", 0.0) or 0.0
    tot_audio_sec = summary.get("total_audio_duration_seconds", 0.0) or 0.0
    tot_audio_min = tot_audio_sec / 60.0 if tot_audio_sec > 0 else 0.0

    cost_per_convo = round(tot_cost / tot_convo, 6) if tot_convo > 0 else 0.0
    cost_per_minute = round(tot_cost / tot_audio_min, 6) if tot_audio_min > 0 else 0.0

    return {
        "total_cost_usd": tot_cost,
        "stt_cost_usd": summary.get("stt_cost_usd", 0.0),
        "llm_cost_usd": summary.get("llm_cost_usd", 0.0),
        "tts_cost_usd": summary.get("tts_cost_usd", 0.0),
        "cost_per_conversation": cost_per_convo,
        "cost_per_minute": cost_per_minute,
        "total_conversations": tot_convo,
        "total_requests": summary.get("total_requests", 0),
        "failed_requests": summary.get("failed_requests", 0),
        "total_input_tokens": summary.get("total_input_tokens", 0),
        "total_output_tokens": summary.get("total_output_tokens", 0),
        "total_cached_tokens": summary.get("total_cached_tokens", 0),
        "total_audio_input_tokens": summary.get("total_audio_input_tokens", 0),
        "total_audio_output_tokens": summary.get("total_audio_output_tokens", 0),
        "total_audio_duration_seconds": tot_audio_sec,
        "model_breakdown": model_breakdown,
        "daily_timeseries": daily_timeseries,
        "range_filter": range_filter or "all",
    }


async def get_analytics_conversations(limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    """Retrieves session-level cost and usage summaries."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute("""
            SELECT * FROM v_session_usage_summary
            ORDER BY last_activity DESC
            LIMIT ? OFFSET ?
        """, (limit, offset)) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_conversation_usage(conversation_id: str) -> List[Dict[str, Any]]:
    """Retrieves the full chronological list of provider API calls for a conversation."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute("""
            SELECT 
                id, request_id, conversation_id, service_type, provider, model_id,
                timestamp, input_tokens, output_tokens, cached_tokens,
                audio_input_tokens, audio_output_tokens, audio_duration_seconds,
                character_count, cost_usd, pricing_version, is_estimated, status,
                error_message, metadata_json
            FROM api_usage_records
            WHERE conversation_id = ?
            ORDER BY id ASC
        """, (conversation_id,)) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_provider_breakdown() -> List[Dict[str, Any]]:
    """Retrieves aggregated metrics by provider, service type and model."""
    db, lock = await get_db_connection()
    async with lock:
        async with db.execute("""
            SELECT * FROM v_provider_breakdown
            ORDER BY total_cost_usd DESC
        """) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]
