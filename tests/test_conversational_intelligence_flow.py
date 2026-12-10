"""tests/test_conversational_intelligence_flow.py

End-to-end verification of conversational intelligence, multi-turn follow-ups,
and strict language hierarchy routing without hardcoded dictionary fallbacks.
"""

import pytest
from langchain_core.messages import HumanMessage, AIMessage
from app.graph.nodes import translate_query_node, generate_answer_node, detect_user_language
from app.core.intents import detect_social_language


@pytest.mark.anyio
class TestConversationalIntelligence:
    async def test_language_detection_strict_hierarchy(self):
        """User speaking English must NEVER be detected as Hindi even if sticky language is 'hi'."""
        query = "But I was speaking in English then why are you replying in Hindi?"
        
        # Test detect_user_language
        lang = detect_user_language(query)
        assert lang == "en", f"Expected 'en', got '{lang}'"

        # Test detect_social_language with sticky_language='hi'
        social_lang = detect_social_language(
            query,
            query.lower(),
            "META_CONTROL",
            sticky_language="hi"
        )
        assert social_lang == "en", f"Expected 'en' despite sticky_language='hi', got '{social_lang}'"

    async def test_route_social_conversation(self):
        """Social chit-chat routes to 'social' with needs_retrieval=False."""
        state = {
            "raw_query": "I am doing good. How are you?",
            "question": "I am doing good. How are you?",
            "messages": [],
            "session_id": "test-session"
        }
        res = await translate_query_node(state)
        assert res["route"] == "social"
        assert res["needs_retrieval"] is False
        assert res["citations"] == []

    async def test_route_conversational_followups(self):
        """Conversational follow-ups like 'Really?', 'Why?', 'What about the second one?' route to 'followup'."""
        followups = [
            "Really?",
            "Why?",
            "How so?",
            "Can you explain?",
            "What do you mean?",
            "Tell me more",
            "What about the second one?",
            "Why did you say that?",
            "Explain it again",
            "I disagree",
            "Continue"
        ]
        for f in followups:
            state = {
                "raw_query": f,
                "question": f,
                "messages": [
                    HumanMessage(content="Hello"),
                    AIMessage(content="I can help you review documents, check SLA requirements, and answer questions.")
                ],
                "session_id": "test-session"
            }
            res = await translate_query_node(state)
            assert res["route"] in ("followup", "social"), f"Expected 'followup' or 'social' for '{f}', got {res['route']}"
            assert res["needs_retrieval"] is False, f"Expected needs_retrieval=False for '{f}'"

    async def test_route_document_grounded_rag(self):
        """Document questions with domain cues route to 'rag' with needs_retrieval=True."""
        state = {
            "raw_query": "Explain compressed delivery requirement under section 2.3 of the SLA.",
            "question": "Explain compressed delivery requirement under section 2.3 of the SLA.",
            "messages": [],
            "session_id": "test-session"
        }
        res = await translate_query_node(state)
        assert res["route"] == "rag"
        assert res["needs_retrieval"] is True

    async def test_generate_answer_dynamic_social(self):
        """generate_answer_node dynamically produces non-static conversational responses."""
        state = {
            "raw_query": "I am doing good. How are you?",
            "question": "I am doing good. How are you?",
            "route": "social",
            "needs_retrieval": False,
            "retrieved_context": [],
            "is_context_relevant": False,
            "messages": [HumanMessage(content="I am doing good. How are you?")],
            "session_id": "test-session",
            "request_id": "test-req-1"
        }
        res = await generate_answer_node(state)
        answer = res.get("final_answer", "")
        assert len(answer) > 10
        # Must not be a hardcoded static template or RAG fallback apology
        assert "Maaf kijiye" not in answer
        assert "knowledge base" not in answer.lower()
        assert res.get("detected_language") == "en"

    async def test_generate_answer_followup_with_history(self):
        """generate_answer_node answers 'Really?' in context of previous greeting/statement."""
        state = {
            "raw_query": "Really?",
            "question": "Really?",
            "route": "followup",
            "needs_retrieval": False,
            "retrieved_context": [],
            "is_context_relevant": False,
            "messages": [
                AIMessage(content="I can help you review documents, check SLA requirements, and answer questions."),
                HumanMessage(content="Really?")
            ],
            "session_id": "test-session",
            "request_id": "test-req-2"
        }
        res = await generate_answer_node(state)
        answer = res.get("final_answer", "")
        assert len(answer) > 10
        # Must answer affirmatively or contextually, NOT RAG apology
        assert "Maaf kijiye" not in answer
        assert "did not find" not in answer.lower()
        assert res.get("detected_language") == "en"

    async def test_async_sqlite_checkpointer_persistence_and_delete(self, tmp_path, monkeypatch):
        """AsyncSqliteSaver restores multi-turn messages across close/re-init and removes them on delete."""
        from app.graph.workflow import (
            graph,
            init_graph_checkpointer,
            close_graph_checkpointer,
            delete_graph_checkpoints,
        )

        ckpt_path = tmp_path / "langgraph_checkpoints.db"
        monkeypatch.setenv("VOICERAG_CHECKPOINT_DB_PATH", str(ckpt_path))
        thread_id = "user-test-1::session-persist-1"
        config = {"configurable": {"thread_id": thread_id}}

        await close_graph_checkpointer()
        await init_graph_checkpointer()
        try:
            res = await graph.ainvoke(
                {
                    "raw_query": "Hello, how are you?",
                    "question": "Hello, how are you?",
                    "messages": [HumanMessage(content="Hello, how are you?")],
                    "session_id": "session-persist-1",
                    "request_id": "req-persist-1",
                },
                config=config,
            )
            assert res.get("final_answer")
        finally:
            await close_graph_checkpointer()

        # Simulate FastAPI process restart: re-initialize checkpointer from SQLite file
        await init_graph_checkpointer()
        try:
            restored = await graph.aget_state(config)
            restored_msgs = restored.values.get("messages", []) if restored else []
            assert len(restored_msgs) >= 2
            assert any("Hello, how are you?" in str(getattr(m, "content", "")) for m in restored_msgs)

            # Verify deletion purges persisted thread checkpoints
            await delete_graph_checkpoints([thread_id])
            after_delete = await graph.aget_state(config)
            after_msgs = after_delete.values.get("messages", []) if after_delete and after_delete.values else []
            assert after_msgs == []
        finally:
            await close_graph_checkpointer()
