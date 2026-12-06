"""tests/test_semantic_router_and_social_guards.py - Comprehensive tests for the 3-Layer Defense.

Layer A: FastEmbed Semantic Router & POST /api/internal-route
Layer B: Query Rewriter Prompting & Tightened English Fast-Path Guard
Layer C: LiveKit Worker Acknowledgement Timing & Zero-Collision Gating
"""

import sys
import os
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings
from app.core.semantic_router import (
    SemanticRouter,
    get_semantic_router,
    SemanticRouteResult,
    DOMAIN_TERMS_REGEX,
    FACTUAL_INTERROGATIVES_REGEX,
)
from app.graph.nodes import translate_query_node, rewrite_query_node


# ============================================================================
# Layer A: Semantic Router Guardrail & Classification Tests
# ============================================================================

@pytest.fixture(scope="module")
def router_instance():
    """Returns pre-initialized SemanticRouter singleton."""
    sr = get_semantic_router()
    sr.initialize()
    return sr


class TestSemanticRouterGuardrails:
    def test_word_count_guardrail(self, router_instance):
        """Utterances with > 10 words must immediately fail closed to RAG."""
        long_query = "one two three four five six seven eight nine ten eleven"
        result = router_instance.route(long_query)
        assert result.matched is False
        assert result.route == "rag"
        assert "exceeds_word_limit" in (result.reason or "")

    def test_domain_terms_guardrail(self, router_instance):
        """Any query containing domain terms must immediately fail closed to RAG."""
        domain_queries = [
            "What is the SLA for design?",
            "PRC request policy details",
            "mcit deadline policy",
            "why was my service rejected",
            "can I decline this approval?",
            "how many days for refund return",
            "urgent video report service fee",
            "كم يوم يستغرق طلب التصميم",
            "ما هي سياسة الرفض والارجاع",
            "डिजाइन अप्रूवल फीस क्या है",
            "रिक्वेस्ट स्टेटस क्या है",
        ]
        for dq in domain_queries:
            result = router_instance.route(dq)
            assert result.matched is False
            assert result.route == "rag"
            assert result.reason in ("contains_domain_terms", "contains_factual_interrogatives", "exceeds_word_limit_11")

    def test_factual_interrogatives_guardrail(self, router_instance):
        """Any query containing factual question words must fail closed to RAG."""
        interrogative_queries = [
            "how many days to complete",
            "what is the turnaround time",
            "when is the deadline",
            "where do I submit",
            "why did this happen",
            "which department handles this",
            "كم يستغرق هذا",
            "متى يبدأ العمل",
            "لماذا حدث هذا",
            "कितने दिन लगेंगे",
            "कब पूरा होगा",
            "क्यों नहीं हुआ",
        ]
        for iq in interrogative_queries:
            result = router_instance.route(iq)
            assert result.matched is False
            assert result.route == "rag"

    def test_confirmation_hijacking_guard(self, router_instance):
        """CLOSING_ACK must never be intercepted if last assistant message asked a question."""
        ack_query = "Sure, I will let you know."

        # 1. Statement prior -> Intercepted as CLOSING_ACK
        res_statement = router_instance.route(
            ack_query,
            last_assistant_message="Here are the document guidelines."
        )
        assert res_statement.matched is True
        assert res_statement.intent == "CLOSING_ACK"

        # 2. Interrogative prior (ends with ?) -> Suppressed to allow RAG / confirmation handling
        res_question = router_instance.route(
            ack_query,
            last_assistant_message="Would you like me to submit this request?"
        )
        assert res_question.matched is False
        assert res_question.reason == "confirmation_hijack_suppressed"

        # 3. Arabic confirmation question
        res_ar_q = router_instance.route(
            "تمام شكرا لك",
            last_assistant_message="هل ترغب في تأكيد المعاملة؟"
        )
        assert res_ar_q.matched is False
        assert res_ar_q.reason == "confirmation_hijack_suppressed"

        # 4. Hindi confirmation question
        res_hi_q = router_instance.route(
            "ज़रूर मैं आपको बताता हूँ",
            last_assistant_message="क्या आप इसे प्रोसेस करना चाहते हैं?"
        )
        assert res_hi_q.matched is False
        assert res_hi_q.reason == "confirmation_hijack_suppressed"


class TestSemanticRouterClassification:
    def test_social_smalltalk_english(self, router_instance):
        """English small-talk & compliments match SOCIAL_SMALLTALK with >= 0.78 similarity."""
        queries = ["This is amazing.", "Very nice.", "You are doing great.", "That sounds wonderful."]
        for q in queries:
            res = router_instance.route(q)
            assert res.matched is True, f"Failed for '{q}': {res.reason}"
            assert res.intent == "SOCIAL_SMALLTALK"
            assert res.score >= settings.SEMANTIC_ROUTER_THRESHOLD
            assert (res.score - res.contrast_score) >= 0.05
            assert res.response is not None

    def test_closing_ack_english(self, router_instance):
        """English polite acknowledgements match CLOSING_ACK."""
        queries = ["Sure, I will let you know.", "Noted, thank you.", "Understood, thanks."]
        for q in queries:
            res = router_instance.route(q)
            assert res.matched is True, f"Failed for '{q}': {res.reason}"
            assert res.intent == "CLOSING_ACK"
            assert res.score >= settings.SEMANTIC_ROUTER_THRESHOLD
            assert (res.score - res.contrast_score) >= 0.05

    def test_meta_control_english(self, router_instance):
        """English conversational control matches META_CONTROL."""
        queries = ["Could you repeat that?", "Can you speak slower?", "Hold on a second."]
        for q in queries:
            res = router_instance.route(q)
            assert res.matched is True, f"Failed for '{q}': {res.reason}"
            assert res.intent == "META_CONTROL"
            assert res.score >= settings.SEMANTIC_ROUTER_THRESHOLD
            assert (res.score - res.contrast_score) >= 0.05

    def test_authentic_arabic_routing(self, router_instance):
        """Authentic Arabic script matches appropriate social intents."""
        # Smalltalk
        res_st = router_instance.route("انت ممتاز")
        assert res_st.matched is True, f"Failed for 'انت ممتاز': {res_st.reason}"
        assert res_st.intent == "SOCIAL_SMALLTALK"

        # Closing ack
        res_ack = router_instance.route("تمام شكرا لك")
        assert res_ack.matched is True, f"Failed for 'تمام شكرا لك': {res_ack.reason}"
        assert res_ack.intent == "CLOSING_ACK"

        # Meta control
        res_meta = router_instance.route("ممكن تعيد")
        assert res_meta.matched is True, f"Failed for 'ممكن تعيد': {res_meta.reason}"
        assert res_meta.intent == "META_CONTROL"

    def test_hindi_and_hinglish_routing(self, router_instance):
        """Devanagari Hindi & Hinglish match appropriate social intents."""
        # Smalltalk
        res_hi_st = router_instance.route("यह बहुत बढ़िया है")
        assert res_hi_st.matched is True, f"Failed for 'यह बहुत बढ़िया है': {res_hi_st.reason}"
        assert res_hi_st.intent == "SOCIAL_SMALLTALK"

        res_hing_st = router_instance.route("yeh bohot badhiya hai")
        assert res_hing_st.matched is True, f"Failed for 'yeh bohot badhiya hai': {res_hing_st.reason}"
        assert res_hing_st.intent == "SOCIAL_SMALLTALK"

        # Closing ack
        res_hing_ack = router_instance.route("sure main bataunga")
        assert res_hing_ack.matched is True, f"Failed for 'sure main bataunga': {res_hing_ack.reason}"
        assert res_hing_ack.intent == "CLOSING_ACK"


# ============================================================================
# Layer A: FastAPI POST /api/internal-route Endpoint Tests
# ============================================================================

class TestFastAPIInternalRouteEndpoint:
    @pytest.fixture
    def test_client(self):
        from fastapi.testclient import TestClient
        from app.main import app
        # Ensure semantic router is initialized
        get_semantic_router().initialize()
        return TestClient(app)

    @staticmethod
    def _internal_headers():
        from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
        return {INTERNAL_SERVICE_HEADER: get_internal_service_token()}

    def test_post_internal_route_social_match(self, test_client):
        """POST /api/internal-route requires internal token and returns matched=True for social turns."""
        unauth = test_client.post("/api/internal-route", json={"query": "This is amazing."})
        assert unauth.status_code == 401
        response = test_client.post(
            "/api/internal-route",
            headers=self._internal_headers(),
            json={"query": "This is amazing."}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["matched"] is True
        assert data["route"] == "social"
        assert data["intent"] == "SOCIAL_SMALLTALK"
        assert data["score"] >= 0.78
        assert data["response"] is not None

    def test_post_internal_route_domain_rejection(self, test_client):
        """POST /api/internal-route fails closed (matched=False) for domain queries."""
        response = test_client.post(
            "/api/internal-route",
            headers=self._internal_headers(),
            json={"query": "What is the SLA for graphic design requests?"}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["matched"] is False
        assert data["route"] == "rag"

    def test_post_internal_route_confirmation_guard(self, test_client):
        """POST /api/internal-route suppresses CLOSING_ACK if previous assistant msg was a question."""
        response = test_client.post(
            "/api/internal-route",
            headers=self._internal_headers(),
            json={
                "query": "Sure, I will let you know.",
                "last_assistant_message": "Shall I proceed with your refund?"
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["matched"] is False
        assert data["route"] == "rag"
        assert data["reason"] == "confirmation_hijack_suppressed"


# ============================================================================
# Layer B: Query Rewriter & English Fast-Path Guard Tests
# ============================================================================

@pytest.mark.anyio
class TestLayerBQueryRewriterAndFastPath:
    async def test_tightened_english_fastpath_blocks_social_statements(self):
        """Short reactive statements without factual/domain cues must NOT bypass to Qdrant."""
        social_statements = [
            "This is amazing.",
            "Very nice.",
            "Sure, I will let you know.",
            "Sounds good.",
            "I will let you know.",
            "Well done.",
            "Great, can I ask you a question?",
            "Sure, I have a question. Can I ask if you don't get angry?",
            "Yeah, I have a the complex question. Will you be able to answer?",
        ]
        for s in social_statements:
            state = {
                "raw_query": s,
                "question": s,
                "messages": []
            }
            res = await translate_query_node(state)
            assert res["route"] == "social", f"Expected route='social' for '{s}', got {res['route']}"
            assert res["needs_retrieval"] is False, f"Expected needs_retrieval=False for '{s}'"

    async def test_tightened_english_fastpath_allows_factual_domain_queries(self):
        """English queries with factual or domain cues MUST bypass directly to Qdrant."""
        factual_queries = [
            "What is the completion time for Agenda / Invitations?",
            "How many business days does it take to design annual reports and publications?",
            "If I want photography coverage for an event, how many days in advance must I submit the request?",
            "PRC policy on deadline extensions",
            "SLA requirement for rush requests",
            "Explain compressed delivery requirement under section 2.3 of the SLA.",
        ]
        for q in factual_queries:
            state = {
                "raw_query": q,
                "question": q,
                "messages": []
            }
            res = await translate_query_node(state)
            assert res["route"] == "rag", f"Expected route='rag' for '{q}', got {res['route']}"
            assert res["needs_retrieval"] is True, f"Expected needs_retrieval=True for '{q}'"

    async def test_conversational_intents_fastpath(self):
        """Conversational openers, capability inquiries, and emotional probes classify as social intents."""
        from app.core.intents import classify_social_intent, normalize_transcript, select_social_response

        test_cases = [
            ("Great, can I ask you a question?", "QUESTION_OPENER"),
            ("Sure, I have a question. Can I ask if you don't get angry?", "EMOTIONAL_PROBE"),
            ("Yeah, I have a the complex question. Will you be able to answer?", "CAPABILITY_QUERY"),
            ("can i ask something", "QUESTION_OPENER"),
            ("kya main ek sawal puch sakta hoon", "QUESTION_OPENER"),
            ("ممكن اسالك سؤال", "QUESTION_OPENER"),
            ("will you be able to answer", "CAPABILITY_QUERY"),
            ("dont get angry", "EMOTIONAL_PROBE"),
        ]
        for query, expected_intent in test_cases:
            norm = normalize_transcript(query)
            intent = classify_social_intent(norm)
            assert intent == expected_intent, f"Expected '{expected_intent}' for '{query}', got '{intent}'"
            reply = select_social_response(intent, "en")
            assert len(reply) > 5, f"Expected non-empty reply for '{intent}'"


# ============================================================================
# Layer C: LiveKit Worker Routing & Acknowledgement Gating Tests
# ============================================================================

@pytest.mark.anyio
class TestLayerCWorkerGating:
    async def test_check_semantic_route_fails_closed_on_timeout(self):
        """check_semantic_route must strictly fail closed (return None) on HTTP timeout."""
        from app.worker.livekit_worker import check_semantic_route

        # Simulate timeout in HTTP client when router is not available in-process
        mock_router = MagicMock()
        mock_router.is_initialized = False
        with patch("app.core.semantic_router.get_semantic_router", return_value=mock_router):
            with patch("httpx.AsyncClient.post", side_effect=Exception("ReadTimeout")):
                res = await check_semantic_route("hello there", session_id="test_session")
                assert res is None, "Expected check_semantic_route to fail closed (None) on timeout"

    async def test_check_semantic_route_returns_match_in_memory(self):
        """check_semantic_route returns matched dictionary when semantic router matches in-process."""
        from app.worker.livekit_worker import check_semantic_route

        get_semantic_router().initialize()
        res = await check_semantic_route("This is amazing.", session_id="test_session")
        assert res is not None
        assert res.get("matched") is True
        assert res.get("intent") == "SOCIAL_SMALLTALK"
        assert res.get("score", 0.0) >= 0.78
