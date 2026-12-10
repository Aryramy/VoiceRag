import logging
import os
from pathlib import Path
from typing import List, Optional

import aiosqlite
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from app.core.state import AgenticVoiceState, GraphState
from app.graph.nodes import (
    abstain_node,
    generate_answer_node,
    retrieve_node,
    rewrite_query_node,
    translate_query_node,
)
from app.graph.edges import route_after_query_analysis, route_after_retrieval

logger = logging.getLogger("graph_workflow")


def get_checkpoint_db_path() -> Path:
    """Resolve the dedicated LangGraph SQLite checkpoint DB path."""
    explicit = (os.environ.get("VOICERAG_CHECKPOINT_DB_PATH") or "").strip()
    if explicit:
        return Path(explicit)
    data_dir = (os.environ.get("VOICERAG_DATA_DIR") or "").strip()
    if data_dir:
        return Path(data_dir) / "data" / "langgraph_checkpoints.db"
    return Path("./data/langgraph_checkpoints.db")

builder = StateGraph(AgenticVoiceState)
builder.add_node("translate_query", translate_query_node)
builder.add_node("rewrite_query", rewrite_query_node)
builder.add_node("retrieve", retrieve_node)
builder.add_node("generate_answer", generate_answer_node)
builder.add_node("abstain", abstain_node)

builder.add_edge(START, "translate_query")
builder.add_conditional_edges(
    "translate_query",
    route_after_query_analysis,
    {
        "retrieve": "rewrite_query",
        "generate_answer": "generate_answer",
    }
)
builder.add_edge("rewrite_query", "retrieve")
builder.add_conditional_edges(
    "retrieve",
    route_after_retrieval,
    {
        "generate_answer": "generate_answer",
        "abstain": "abstain",
    }
)
builder.add_edge("generate_answer", END)
builder.add_edge("abstain", END)

_memory_checkpointer = MemorySaver()
checkpointer = _memory_checkpointer
graph = builder.compile(checkpointer=_memory_checkpointer)

_sqlite_conn: Optional[aiosqlite.Connection] = None
_sqlite_checkpointer: Optional[AsyncSqliteSaver] = None


async def init_graph_checkpointer(db_path: str | Path | None = None) -> AsyncSqliteSaver:
    """Initialize WAL-mode AsyncSqliteSaver on a dedicated checkpoint DB and bind it to graph."""
    global _sqlite_conn, _sqlite_checkpointer, checkpointer
    if _sqlite_checkpointer is not None:
        return _sqlite_checkpointer

    target = Path(db_path) if db_path is not None else get_checkpoint_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(str(target), timeout=30.0)
    try:
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=30000")
        await conn.commit()

        saver = AsyncSqliteSaver(conn)
        await saver.setup()
    except Exception:
        await conn.close()
        raise

    _sqlite_conn = conn
    _sqlite_checkpointer = saver
    checkpointer = saver
    graph.checkpointer = saver
    logger.info(f"[LangGraph] AsyncSqliteSaver initialized cleanly (db='{target}', mode=WAL)")
    return saver


async def close_graph_checkpointer() -> None:
    """Close AsyncSqliteSaver connection cleanly on shutdown and restore MemorySaver fallback."""
    global _sqlite_conn, _sqlite_checkpointer, checkpointer
    graph.checkpointer = _memory_checkpointer
    checkpointer = _memory_checkpointer
    if _sqlite_conn is not None:
        try:
            await _sqlite_conn.close()
            logger.info("[LangGraph] AsyncSqliteSaver connection closed cleanly.")
        except Exception as e:
            logger.warning(f"[LangGraph] Error closing AsyncSqliteSaver connection: {e}")
        finally:
            _sqlite_conn = None
            _sqlite_checkpointer = None


async def delete_graph_checkpoints(thread_ids: List[str]) -> int:
    """Delete persisted and in-memory LangGraph checkpoints for the given thread IDs."""
    clean_ids = list(dict.fromkeys(str(t).strip() for t in thread_ids if t and str(t).strip()))
    if not clean_ids:
        return 0

    for tid in clean_ids:
        try:
            await _memory_checkpointer.adelete_thread(tid)
        except Exception:
            pass

    if _sqlite_checkpointer is not None:
        for tid in clean_ids:
            try:
                await _sqlite_checkpointer.adelete_thread(tid)
            except Exception as e:
                if "no such table" not in str(e).lower():
                    logger.warning(f"[LangGraph] Failed deleting checkpoint for thread '{tid}': {e}")
        return len(clean_ids)

    db_path = get_checkpoint_db_path()
    if db_path.exists():
        conn = await aiosqlite.connect(str(db_path), timeout=30.0)
        try:
            await conn.execute("PRAGMA busy_timeout=30000")
            for tid in clean_ids:
                for tbl in ("checkpoints", "writes"):
                    try:
                        await conn.execute(f"DELETE FROM {tbl} WHERE thread_id = ?", (tid,))
                    except Exception as e:
                        if "no such table" not in str(e).lower():
                            raise
            await conn.commit()
        finally:
            await conn.close()
    return len(clean_ids)
