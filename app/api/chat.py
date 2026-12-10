import asyncio
import json
import os
import time
import uuid
import logging
from typing import List, Optional, Dict, Any, AsyncGenerator
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, AIMessage
from app.auth.database import auth_db_session
from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.auth.sessions import is_session_valid
from app.graph.workflow import graph
from app.core.database import (
    ensure_owned_session,
    get_session_owner,
    save_chat_message,
    get_chat_history,
    list_sessions,
    rename_session,
    delete_session,
    list_documents,
)
from app.config import settings
from app.core.quotas import (
    acquire_text_stream_slot,
    enforce_user_quota,
    evaluate_user_quota,
    release_text_stream_slot,
)

logger = logging.getLogger("chat_api")
router = APIRouter(prefix="/api", tags=["chat"])

class ChatRequest(BaseModel):
    session_id: str
    message: str
    stream: Optional[bool] = False

class CitationItem(BaseModel):
    chunk_id: str
    source_file: str
    text: str

class ChatResponse(BaseModel):
    session_id: str
    answer: str
    citations: List[CitationItem]

async def _assert_session_access(session_id: str, user_id: str, *, allow_create: bool = False) -> None:
    exists, owner_id = await get_session_owner(session_id)
    if exists:
        if owner_id != user_id:
            raise HTTPException(status_code=403, detail="Access denied to this conversation.")
        return
    if not allow_create:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found.")


def _check_session_still_active(user: AuthenticatedUser) -> bool:
    with auth_db_session() as db:
        return is_session_valid(
            db,
            user_id=user.id,
            jti=user.jti,
            token_version=user.token_version,
        ) is not None


async def stream_chat_events(
    session_id: str,
    message: str,
    current_user: AuthenticatedUser,
    request: Optional[Request] = None,
    initial_quota: Optional[Dict[str, Any]] = None,
    slot_acquired: bool = False,
) -> AsyncGenerator[str, None]:
    """Emit Server-Sent Events (SSE) for citations, tokens, quota warnings, and final answer."""
    try:
        # 0. Immediate start event so HTTP 200 headers are dispatched to the client instantly
        yield f"data: {json.dumps({'type': 'start', 'session_id': session_id})}\n\n"
        if initial_quota and initial_quota.get("status") in ("warning", "exceeded_soft"):
            yield f"data: {json.dumps({'type': 'quota_status', 'quota': initial_quota})}\n\n"

        # 1. Save incoming user message to SQLite with strict user_id ownership
        await save_chat_message(session_id, "user", message, user_id=current_user.id)

        queue: asyncio.Queue = asyncio.Queue()

        async def citations_callback(citations_list: List[Dict[str, Any]]):
            await queue.put({"type": "citations", "citations": citations_list})

        async def token_callback(token_str: str):
            if token_str:
                await queue.put({"type": "token", "text": token_str})

        api_key = settings.effective_llm_api_key
        config = {
            "configurable": {
                "thread_id": f"{current_user.id}::{session_id}",
                "api_key": api_key,
                "openrouter_key": api_key,
                "citations_callback": citations_callback,
                "token_callback": token_callback,
                "response_mode": "text",
            }
        }
        req_id = f"chat_{session_id}_{int(time.time()*1000)}"
        initial_state = {
            "raw_query": message,
            "question": message,
            "translated_query": "",
            "rewritten_query": "",
            "messages": [HumanMessage(content=message)],
            "session_id": session_id,
            "request_id": req_id,
            "user_id": current_user.id,
            "user_role": current_user.role,
        }

        # Start graph execution in background task
        task = asyncio.create_task(graph.ainvoke(initial_state, config=config))
        last_recheck = time.monotonic()

        try:
            while not task.done() or not queue.empty():
                if request is not None and await request.is_disconnected():
                    task.cancel()
                    return
                if time.monotonic() - last_recheck >= 5.0:
                    last_recheck = time.monotonic()
                    if not _check_session_still_active(current_user):
                        task.cancel()
                        yield f"data: {json.dumps({'type': 'error', 'session_id': session_id, 'error': 'Session revoked or expired.'})}\n\n"
                        return
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.05)
                    yield f"data: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    continue

            # Extract result
            result = await task
            final_answer = result.get("final_answer", "")
            route = result.get("route", "rag")
            needs_retrieval = result.get("needs_retrieval", True)
            is_context_relevant = result.get("is_context_relevant", False)
            raw_citations = result.get("citations", [])

            citations = []
            if route == "rag" and needs_retrieval and is_context_relevant and raw_citations:
                for c in raw_citations:
                    citations.append(
                        {
                            "chunk_id": str(c.get("chunk_id", "chunk")),
                            "source_file": str(c.get("source_file", "Knowledge Base")),
                            "text": str(c.get("text", ""))
                        }
                    )

            citations_json = json.dumps(citations)
            # Save agent response to SQLite
            await save_chat_message(session_id, "agent", final_answer, citations_json, user_id=current_user.id)

            # Re-evaluate post-turn quota so frontend banner updates right after warning/crossing threshold
            try:
                post_quota = await evaluate_user_quota(current_user.id, fresh=True)
                if post_quota.get("status") in ("warning", "exceeded_soft", "blocked", "paused"):
                    yield f"data: {json.dumps({'type': 'quota_status', 'quota': post_quota})}\n\n"
            except Exception:
                pass

            # Emit done event
            done_payload = {
                "type": "done",
                "session_id": session_id,
                "answer": final_answer,
                "citations": citations
            }
            yield f"data: {json.dumps(done_payload)}\n\n"

        except asyncio.CancelledError:
            task.cancel()
            raise
        except Exception as exc:
            logger.error(f"[ChatStream] Streaming failed for session {session_id}: {exc}", exc_info=True)
            err_payload = {
                "type": "error",
                "session_id": session_id,
                "error": "Chat processing failed."
            }
            yield f"data: {json.dumps(err_payload)}\n\n"
    finally:
        await release_text_stream_slot(current_user.id, slot_acquired)

@router.post("/chat", response_model=None)
async def handle_chat(
    req: ChatRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    await _assert_session_access(req.session_id, current_user.id, allow_create=True)
    quota_eval = await enforce_user_quota(current_user.id, channel="text", target_email=current_user.email)
    if req.stream:
        slot_acquired = await acquire_text_stream_slot(current_user.id, quota_eval)
        return StreamingResponse(
            stream_chat_events(
                req.session_id,
                req.message,
                current_user,
                request=request,
                initial_quota=quota_eval,
                slot_acquired=slot_acquired,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )

    try:
        # 1. Save incoming user message to SQLite
        await save_chat_message(req.session_id, "user", req.message, user_id=current_user.id)

        # 2. Invoke LangGraph pipeline
        api_key = settings.effective_llm_api_key
        config = {
            "configurable": {
                "thread_id": f"{current_user.id}::{req.session_id}",
                "api_key": api_key,
                "openrouter_key": api_key,
                "response_mode": "text",
            }
        }
        req_id = f"chat_{req.session_id}_{int(time.time()*1000)}"
        initial_state = {
            "raw_query": req.message,
            "question": req.message,
            "translated_query": "",
            "rewritten_query": "",
            "messages": [HumanMessage(content=req.message)],
            "session_id": req.session_id,
            "request_id": req_id,
            "user_id": current_user.id,
            "user_role": current_user.role,
        }

        result = await graph.ainvoke(initial_state, config=config)

        final_answer = result.get("final_answer", "")

        # 3. Format citations for UI rendering with strict Hard Citation Invariant
        route = result.get("route", "rag")
        needs_retrieval = result.get("needs_retrieval", True)
        is_context_relevant = result.get("is_context_relevant", False)
        raw_citations = result.get("citations", [])

        citations = []
        if route == "rag" and needs_retrieval and is_context_relevant and raw_citations:
            for c in raw_citations:
                citations.append(
                    CitationItem(
                        chunk_id=str(c.get("chunk_id", "chunk")),
                        source_file=str(c.get("source_file", "Knowledge Base")),
                        text=str(c.get("text", ""))
                    )
                )

        citations_dict = [c.model_dump() if hasattr(c, "model_dump") else c.dict() for c in citations]
        citations_json = json.dumps(citations_dict)

        # 4. Save agent response to SQLite
        await save_chat_message(req.session_id, "agent", final_answer, citations_json, user_id=current_user.id)

        return ChatResponse(
            session_id=req.session_id,
            answer=final_answer,
            citations=citations
        )

    except HTTPException:
        raise
    except PermissionError:
        raise HTTPException(status_code=403, detail="Access denied to this conversation.")
    except Exception as e:
        logger.error(f"Chat processing failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Chat processing failed.")

@router.post("/chat/stream")
async def handle_chat_stream(
    req: ChatRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    await _assert_session_access(req.session_id, current_user.id, allow_create=True)
    quota_eval = await enforce_user_quota(current_user.id, channel="text", target_email=current_user.email)
    slot_acquired = await acquire_text_stream_slot(current_user.id, quota_eval)
    return StreamingResponse(
        stream_chat_events(
            req.session_id,
            req.message,
            current_user,
            request=request,
            initial_quota=quota_eval,
            slot_acquired=slot_acquired,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )

@router.get("/chat/history/{session_id}")
async def get_history(session_id: str, current_user: AuthenticatedUser = Depends(get_current_user)):
    await _assert_session_access(session_id, current_user.id, allow_create=False)
    history = await get_chat_history(session_id, user_id=current_user.id)
    return {"session_id": session_id, "history": history}

@router.get("/sessions")
async def get_sessions(current_user: AuthenticatedUser = Depends(get_current_user)):
    sessions = await list_sessions(user_id=current_user.id)
    return {"sessions": sessions}


class SessionRenameRequest(BaseModel):
    title: str


@router.patch("/sessions/{session_id}")
async def rename_chat_session(
    session_id: str,
    req: SessionRenameRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    await _assert_session_access(session_id, current_user.id, allow_create=False)
    success = await rename_session(session_id, req.title, user_id=current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found.")
    return {"status": "ok", "session_id": session_id, "title": req.title}


@router.delete("/sessions/{session_id}")
async def delete_chat_session(
    session_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    await _assert_session_access(session_id, current_user.id, allow_create=False)
    success = await delete_session(session_id, user_id=current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found.")
    try:
        from app.graph.workflow import delete_graph_checkpoints

        await delete_graph_checkpoints([f"{current_user.id}::{session_id}", session_id])
    except Exception as exc:
        logger.warning(f"Failed deleting graph checkpoints for session {session_id}: {exc}")
    try:
        from app.auth.livekit_control import evict_session_voice_rooms

        await evict_session_voice_rooms(session_id)
    except Exception:
        pass
    return {"status": "ok", "session_id": session_id}


@router.get("/sources")
async def get_client_sources(current_user: AuthenticatedUser = Depends(get_current_user)):
    """Authenticated read-only endpoint returning approved documents visible to the caller's role."""
    from app.auth.acl import allowed_visibilities_for_role
    docs = await list_documents(
        approved_only=True,
        allowed_visibilities=allowed_visibilities_for_role(current_user.role),
    )
    sources = [
        {
            "id": d.get("id"),
            "doc_family_id": d.get("doc_family_id"),
            "doc_version": d.get("doc_version", 1),
            "filename": d.get("filename"),
            "display_name": d.get("display_name") or d.get("filename"),
            "format_type": d.get("format_type") or "txt",
            "strict_local_only": bool(int(d.get("strict_local_only", 0) or 0)),
            "visibility": d.get("visibility"),
            "chunk_count": d.get("chunk_count", 0),
            "uploaded_at": d.get("uploaded_at"),
            "effective_date": d.get("effective_date"),
        }
        for d in docs
    ]
    return {"sources": sources}
