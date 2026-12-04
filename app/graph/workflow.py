from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from app.core.state import AgenticVoiceState, GraphState
from app.graph.nodes import translate_query_node, retrieve_node, generate_answer_node, rewrite_query_node
from app.graph.edges import route_after_query_analysis, route_after_retrieval

builder = StateGraph(AgenticVoiceState)
builder.add_node("translate_query", translate_query_node)
builder.add_node("retrieve", retrieve_node)
builder.add_node("generate_answer", generate_answer_node)

builder.add_edge(START, "translate_query")
builder.add_conditional_edges(
    "translate_query",
    route_after_query_analysis,
    {
        "retrieve": "retrieve",
        "generate_answer": "generate_answer",
    }
)
builder.add_edge("retrieve", "generate_answer")
builder.add_edge("generate_answer", END)

checkpointer = MemorySaver()
graph = builder.compile(checkpointer=checkpointer)
