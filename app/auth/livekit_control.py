"""Active LiveKit room tracking and best-effort eviction on session revocation."""

import asyncio
import logging
import threading
from typing import Dict, Set, Tuple
from app.config import settings

logger = logging.getLogger("voicerag.auth.livekit")

_lock = threading.Lock()
# room_name -> (user_id, session_id, participant_identity)
_ACTIVE_ROOMS: Dict[str, Tuple[str, str, str]] = {}


def register_voice_room(room_name: str, user_id: str, session_id: str, participant_identity: str) -> None:
    with _lock:
        _ACTIVE_ROOMS[room_name] = (user_id, session_id, participant_identity)


def unregister_voice_room(room_name: str) -> None:
    with _lock:
        _ACTIVE_ROOMS.pop(room_name, None)


def list_rooms_for_user(user_id: str) -> Set[Tuple[str, str]]:
    with _lock:
        return {
            (room, pid)
            for room, (uid, _sid, pid) in _ACTIVE_ROOMS.items()
            if uid == user_id
        }


def list_rooms_for_session(session_id: str) -> Set[Tuple[str, str]]:
    with _lock:
        return {
            (room, pid)
            for room, (_uid, sid, pid) in _ACTIVE_ROOMS.items()
            if sid == session_id
        }


def _livekit_http_url() -> str:
    ws_url = (settings.LIVEKIT_URL or "ws://127.0.0.1:7880").strip()
    if ws_url.startswith("wss://"):
        return "https://" + ws_url[len("wss://"):]
    if ws_url.startswith("ws://"):
        return "http://" + ws_url[len("ws://"):]
    return ws_url


async def _evict_rooms(targets: Set[Tuple[str, str]], reason: str) -> None:
    if not targets:
        return
    api_key = settings.LIVEKIT_API_KEY
    api_secret = settings.LIVEKIT_API_SECRET
    if not api_key or not api_secret:
        return

    try:
        from livekit.api import DeleteRoomRequest, LiveKitAPI, RoomParticipantIdentity
    except ImportError:
        return

    lkapi = LiveKitAPI(url=_livekit_http_url(), api_key=api_key, api_secret=api_secret)
    try:
        for room_name, participant_identity in targets:
            try:
                await asyncio.wait_for(
                    lkapi.room.remove_participant(
                        RoomParticipantIdentity(room=room_name, identity=participant_identity)
                    ),
                    timeout=1.5,
                )
            except Exception:
                pass
            try:
                await asyncio.wait_for(
                    lkapi.room.delete_room(DeleteRoomRequest(room=room_name)),
                    timeout=1.5,
                )
            except Exception:
                pass
            unregister_voice_room(room_name)
            logger.info(f"[LiveKitControl] Evicted room={room_name} reason={reason}")
    finally:
        try:
            await lkapi.aclose()
        except Exception:
            pass


async def evict_user_voice_rooms(user_id: str) -> None:
    targets = list_rooms_for_user(user_id)
    await _evict_rooms(targets, reason="user_session_revoked")


async def evict_session_voice_rooms(session_id: str) -> None:
    targets = list_rooms_for_session(session_id)
    await _evict_rooms(targets, reason="conversation_deleted")
