from typing import Literal
from app.core.state import AgenticVoiceState


def route_after_query_analysis(state: AgenticVoiceState) -> Literal["retrieve", "generate_answer"]:
    """Conditional router: Directs flow to vector retrieval or short-circuits directly to response generation."""
    needs_retrieval = state.get("needs_retrieval", True)
    route = state.get("route", "rag")
    if not needs_retrieval or route != "rag":
        return "generate_answer"
    return "retrieve"


def route_after_retrieval(state: AgenticVoiceState) -> Literal["generate_answer", "abstain"]:
    """Conditional router: Enforces zero-LLM deterministic abstention when 0 authorized chunks survive."""
    if not state.get("is_context_relevant", False):
        return "abstain"
    return "generate_answer"
