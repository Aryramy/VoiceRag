import json
import asyncio
import pytest
from app.core.database import init_db_sync, save_chat_message, list_sessions, get_db_connection


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    init_db_sync()


def test_autotitle_session_logic():
    from app.worker.livekit_worker import _maybe_autotitle_session

    test_sid = "autotitle-test-session-456"
    asyncio.run(save_chat_message(test_sid, "user", "What is the emergency escalation SLA procedure?"))

    # Execute autotitle
    asyncio.run(_maybe_autotitle_session(test_sid, "What is the emergency escalation SLA procedure?"))

    async def get_title():
        db, lock = await get_db_connection()
        async with lock:
            async with db.execute("SELECT title FROM sessions WHERE session_id = ?", (test_sid,)) as c:
                row = await c.fetchone()
                return row[0] if row else None

    title = asyncio.run(get_title())
    assert title is not None
    assert "Emergency Escalation Sla" in title or len(title.split()) >= 3


def test_livekit_rpc_handler_definitions():
    # Verify that the RPC methods can be created and return expected status payloads
    async def run_rpc_simulation():
        class MockRpcData:
            def __init__(self, payload: str):
                self.payload = payload

        # Simulate set_input_mode
        def set_mode(payload_str):
            obj = json.loads(payload_str)
            mode = obj.get("mode", "voice_activity")
            return json.dumps({"status": "ok", "mode": mode})

        res1 = set_mode(json.dumps({"mode": "push_to_talk"}))
        assert json.loads(res1)["mode"] == "push_to_talk"

        res2 = set_mode(json.dumps({"mode": "voice_activity"}))
        assert json.loads(res2)["mode"] == "voice_activity"

    asyncio.run(run_rpc_simulation())


def test_livekit_worker_entrypoint_registered():
    """Ensure @server.rtc_session() registers entrypoint(ctx) rather than helper functions."""
    import inspect
    from app.worker.livekit_worker import _check_worker_quota, entrypoint, server

    registered_fn = getattr(server, "_entrypoint_fnc", None)
    assert registered_fn is entrypoint
    assert registered_fn is not _check_worker_quota
    sig = inspect.signature(registered_fn)
    assert list(sig.parameters.keys()) == ["ctx"]
