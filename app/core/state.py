from typing import Annotated, Sequence, TypedDict, Any, List, Dict, Optional
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

class AgenticVoiceState(TypedDict, total=False):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    raw_query: str
    question: str
    translated_query: str
    rewritten_query: str
    search_queries: List[str]
    query_decomposed: bool
    route: str  # "rag" | "social" | "out_of_scope"
    needs_retrieval: bool
    router_reasoning: Optional[str]
    retrieved_context: List[Dict[str, Any]]
    is_context_relevant: bool
    final_answer: str
    citations: List[Dict[str, Any]]
    detected_language: str
    session_id: str
    request_id: str
    user_id: Optional[str]
    user_role: Optional[str]
    telemetry: List[Dict[str, Any]]
    technical_error: Optional[str]

# Alias for LangGraph standard naming conventions
GraphState = AgenticVoiceState
