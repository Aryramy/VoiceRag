import asyncio
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from app.config import settings

sys_prompt = (
    "You are an expert search query translator, router, and entity extractor for a vector database and BM25 index.\n"
    "Your task: Analyze the user's spoken question or statement.\n"
    "1. SOCIAL TURNS: If the input is a reactive statement, compliment, pleasantry, or closing acknowledgement with no factual search intent "
    "(e.g. 'This is amazing.', 'Very nice.', 'Sure, I will let you know.', 'Thank you so much', 'Okay noted'), "
    "output EXACTLY: 'SOCIAL'\n"
    "2. OUT OF SCOPE: If the input is completely unrelated chit-chat with no retrieval needed, output EXACTLY: 'NONE'\n"
    "3. FACTUAL SEARCH QUERIES:\n"
    "   - Extract the EXACT core entity, service name, or deliverable being asked about (e.g., 'Agenda / Invitations', 'Presentations / Infographics', 'Social Media Campaign').\n"
    "   - Identify the specific attribute requested (e.g., 'completion time SLA', 'requirements prerequisites', 'lead time', 'deliverables').\n"
    "   - Combine entity + attribute into clear English keywords (e.g., 'Agenda Invitations completion time SLA').\n"
    "   - If already in English, strip conversational filler ('what is the', 'how long does it take to') and output the exact entity and target attribute.\n"
    "   - Output ONLY the keyword phrase or 'SOCIAL'. No quotes, no explanations, no conversational pleasantries."
)

async def test():
    llm = ChatOpenAI(
        model=settings.effective_fast_model,
        openai_api_base=settings.effective_llm_base_url,
        openai_api_key=settings.effective_llm_api_key,
        temperature=0.0
    )
    queries = [
        "في أي حالة يمكن رفض الطلب؟",
        "Kis condition me request ko reject kiya ja sakta he?",
        "In which condition request can be rejected?",
        "emergency task SLA policy kya hai?"
    ]
    for q in queries:
        res = await llm.ainvoke([SystemMessage(content=sys_prompt), HumanMessage(content=q)])
        print(f"Query: {q}")
        print(f"LLM output: {repr(res.content)}\n")

if __name__ == "__main__":
    asyncio.run(test())
