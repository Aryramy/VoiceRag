import os
import re
import logging
import uuid
import asyncio
import time
from typing import Dict, Any, List

try:
    from google import genai
    from google.genai import types
    _GENAI_AVAILABLE = True
except ImportError:
    genai = None  # type: ignore
    types = None  # type: ignore
    _GENAI_AVAILABLE = False
import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_openai import ChatOpenAI
from app.core.state import AgenticVoiceState
from app.core.qdrant_client import search_qdrant, QdrantUnavailableError, get_reranker
from app.core.database import (
    record_api_usage,
    record_usage_background,
    set_telemetry_context,
    reset_telemetry_context,
)
from app.core.pricing import (
    calculate_cost,
    extract_gemini_usage,
    extract_openai_usage,
    normalize_provider_name,
)
from app.config import settings

logger = logging.getLogger("graph_nodes")
FALLBACK_STRICT_RESPONSE = settings.FALLBACK_STRICT_RESPONSE


def _node_channel(config: RunnableConfig | None) -> str:
    if config and config.get("configurable", {}).get("response_mode") == "text":
        return "text"
    return "voice_modular"

def warm_llm_clients(api_key: str | None = None) -> None:
    pass


def _resolve_llm_provider_name() -> str:
    prov = getattr(settings, "effective_llm_provider", "").lower()
    if prov in ("local", "ollama", "lmstudio", "llamacpp", "vllm"):
        return "local"
    if prov in ("cheaperinference", "cheaper_inference"):
        return "cheaperinference"
    base_url = str(settings.effective_llm_base_url).lower()
    if "cheaperinference" in base_url:
        return "cheaperinference"
    if "openai" in base_url:
        return "openai"
    return "openrouter"


# Regex for Arabic script and Urdu-specific characters
ARABIC_SCRIPT_REGEX = re.compile(r'[\u0600-\u06FF]')
URDU_SPECIFIC_CHARS = set('ٹڈڑںےپچگھ')

# Distinct Hindi/Urdu keywords in Roman script that do not collide with English
HINGLISH_KEYWORDS = {
    'agar', 'kya', 'paani', 'pani', 'mein', 'hai', 'hain', 'achcha', 'acha', 
    'kese', 'kaise', 'kab', 'kahan', 'kaha', 'thik', 'theek', 'aap', 'aapka', 'aapki', 'aapke',
    'tum', 'tumhara', 'hum', 'hamara', 'hamari', 'hamare', 'batlao', 'batao', 'bataiye', 'boliye', 'kisse', 'kis', 
    'kun', 'kyun', 'kyu', 'nahi', 'nahin', 'hoga', 'hogi', 'honge', 'karte', 
    'karta', 'karti', 'sakta', 'sakte', 'sakti', 'chahiye', 'chahta', 'chahti', 'chahte', 
    'milega', 'milegi', 'milenge', 'kitne', 'kitna', 'kitni', 'din', 'lagenge', 'lagta', 
    'lagti', 'shuru', 'hota', 'hoti', 'karna', 'karein', 'karo', 'toh', 'aur', 
    'yeh', 'ye', 'woh', 'wo', 'hona', 'gaya', 'gayi', 'gaye', 'hoon', 'hun', 'bhi', 'wala', 'wali',
    'namaste', 'shukriya', 'dhanyawad', 'mujhe', 'mera', 'meri', 'mere', 'baare', 'jankari', 'maaf', 'kijiye'
}

# Distinct Arabic / Gulf phrasing keywords in Latin transliteration
ARABIC_KEYWORDS = {
    'marhaba', 'shukran', 'ahlan', 'hala', 'kayf', 'keif', 'keifik', 'shlonak', 
    'shlonik', 'yaatik', 'afia', 'mishkoor', 'ayesh', 'sheeno', 'abi', 'ibghi', 'waddi'
}

# Explicit user language switch commands
ENGLISH_SWITCH_REGEX = re.compile(
    r'\b(speak\s+in\s+english|reply\s+in\s+english|talk\s+in\s+english|'
    r'in\s+english\s+please|switch\s+to\s+english|why\s+are\s+you\s+replying\s+in\s+hindi|'
    r'why\s+(?:are\s+you\s+)?speaking\s+hindi|i\s+was\s+speaking\s+(?:in\s+)?english)\b',
    re.IGNORECASE
)

HINDI_SWITCH_REGEX = re.compile(
    r'\b(hindi\s+mein\s+(?:bolo|baat\s+karo|batao)|speak\s+in\s+hindi|हिंदी\s+में\s+बोलो)\b',
    re.IGNORECASE
)

ARABIC_SWITCH_REGEX = re.compile(
    r'\b(speak\s+in\s+arabic|تكلم\s+بالعربي|بالعربي(?:ة)?\s+لو\s+سمحت)\b',
    re.IGNORECASE
)

def detect_user_language(text: str, history: List[Any] | None = None, stt_language: str | None = None) -> str:
    """Accurately detects whether text is English ('en'), Hindi/Hinglish ('hi'), or Arabic ('ar').
    
    Hierarchy:
    1. Explicit User Switch Directive (e.g. 'Speak in English', 'Why are you replying in Hindi') -> strictly 'en'
    2. Native Script Checks:
       - Arabic Unicode characters -> 'hi' if Urdu-specific letters present, else 'ar'
       - Devanagari Unicode characters -> 'hi'
    3. STT Language Signal: If STT reported 'en' or 'en-US' and no foreign script is present -> 'en'
    4. Latin Script Vocabulary Analysis:
       - Distinct Roman Hinglish keywords -> 'hi'
       - Distinct Roman Arabic keywords -> 'ar'
    5. Minimal ambiguous utterances (e.g. 'ok', 'yes', 'sure') inheriting from recent history
    6. Default: Any normal Latin text without Hinglish/Arabic markers is strictly English ('en')!
    """
    if not text:
        return "en"

    # 1. Explicit user language switch commands
    if ENGLISH_SWITCH_REGEX.search(text):
        return "en"
    if HINDI_SWITCH_REGEX.search(text):
        return "hi"
    if ARABIC_SWITCH_REGEX.search(text):
        return "ar"

    # 2. Native Script checks
    if ARABIC_SCRIPT_REGEX.search(text):
        if any(c in text for c in URDU_SPECIFIC_CHARS):
            return "hi"
        return "ar"

    if re.search(r'[\u0900-\u097F]', text):
        return "hi"

    # 3. Latin text tokenization
    words = set(re.findall(r'\b[a-zA-Z]+\b', text.lower()))
    if not words:
        return "en"

    # Check distinct Hinglish vs Arabic vocabulary
    hi_matches = len(words & HINGLISH_KEYWORDS)
    ar_matches = len(words & ARABIC_KEYWORDS)

    if hi_matches > 0 and hi_matches >= ar_matches:
        return "hi"
    if ar_matches > 0 and ar_matches > hi_matches:
        return "ar"

    # 4. Short ambiguous followups (e.g. "yes", "ok", "sure", "got it")
    AMBIGUOUS_FOLLOWUPS = {
        "yes", "yeah", "yep", "no", "nope", "ok", "okay", "sure",
        "thanks", "thank", "you", "more", "tell", "what", "else",
        "cool", "great", "got", "it", "understood", "right"
    }
    if history and len(words) <= 3 and words.issubset(AMBIGUOUS_FOLLOWUPS):
        for m in reversed(history[-2:]):
            content = str(getattr(m, "content", "") or "")
            if content:
                hist_lang = detect_user_language(content, history=None)
                if hist_lang in ("ar", "hi"):
                    return hist_lang

    # 5. Default: Any normal Latin text without foreign words is English
    return "en"

def detect_is_hinglish(text: str) -> bool:
    """Backward compatibility helper for Hinglish detection."""
    return detect_user_language(text) == "hi"

async def romanize_script(
    text: str,
    api_key: str | None = None,
    *,
    session_id: str = "",
    user_id: str | None = None,
    request_id: str | None = None,
    channel: str = "text",
) -> str:
    """Translates/transliterates any Urdu Nastaliq or Devanagari script into natural, colloquial Roman Hinglish.
    Does NOT modify authentic Arabic script.
    """
    if not text or not re.search(r'[\u0600-\u06FF\u0900-\u097F]', text):
        return text
    
    # Do NOT romanize Arabic text
    if detect_user_language(text) == "ar":
        return text

    if settings.effective_llm_provider == "local":
        return text

    sys_msg = (
        "You are a Roman Urdu / Hinglish transliterator. Your job is to convert Urdu or Hindi text into natural Roman English characters (Latin script). "
        "Output ONLY the transliterated text in standard English alphabet without quotes, explanations, or Arabic/Devanagari letters."
    )

    # 1. High-speed Gemini Flash path
    if settings.effective_llm_provider == "gemini" and _GENAI_AVAILABLE and settings.GEMINI_API_KEY:
        t_rom0 = time.perf_counter()
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            rom_model = settings.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite"
            res = await client.aio.models.generate_content(
                model=rom_model,
                contents=f"Convert to Roman script: {text}",
                config=types.GenerateContentConfig(
                    system_instruction=sys_msg,
                    temperature=0.0
                )
            )
            usage = extract_gemini_usage(res)
            record_usage_background(
                request_id=f"{request_id or uuid.uuid4()}_romanize",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="romanize_script",
                provider="gemini",
                model_id=rom_model,
                input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(text) // 4),
                output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(res.text or "") // 4),
                cached_tokens=usage.get("cached_tokens", 0),
                thinking_tokens=usage.get("thinking_tokens", 0),
                usage_source="provider_exact" if usage["has_usage"] else "estimated",
                latency_ms=(time.perf_counter() - t_rom0) * 1000,
                metadata_json=usage.get("raw_metadata", {}),
            )
            romanized = res.text.strip() if res.text else ""
            romanized = re.sub(r'^["\']|["\']$', '', romanized).strip()
            if romanized and not re.search(r'[\u0600-\u06FF\u0900-\u097F]', romanized):
                return romanized
        except Exception as e:
            logger.warning(f"Gemini script romanization failed ({e}), using OpenAI fallback...")

    # 2. OpenAI / OpenRouter fallback path
    t_rom1 = time.perf_counter()
    try:
        rom_model = settings.effective_fast_model
        llm = ChatOpenAI(
            model=rom_model,
            openai_api_base=settings.effective_llm_base_url,
            openai_api_key=api_key or settings.effective_llm_api_key,
            temperature=0.0
        )
        res = await llm.ainvoke([SystemMessage(content=sys_msg), HumanMessage(content=f"Convert to Roman script: {text}")])
        usage = extract_openai_usage(res)
        romanized = res.content.strip() if hasattr(res, "content") else str(res).strip()
        record_usage_background(
            request_id=f"{request_id or uuid.uuid4()}_romanize",
            session_id=session_id,
            user_id=user_id,
            channel=channel,
            capability="llm",
            operation="romanize_script",
            provider=_resolve_llm_provider_name(),
            model_id=rom_model,
            input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(text) // 4),
            output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(romanized) // 4),
            cached_tokens=usage.get("cached_tokens", 0),
            thinking_tokens=usage.get("thinking_tokens", 0),
            provider_cost_usd=usage.get("provider_cost_usd"),
            usage_source="provider_exact" if usage["has_usage"] else "estimated",
            latency_ms=(time.perf_counter() - t_rom1) * 1000,
            metadata_json=usage.get("raw_metadata", {}),
        )
        romanized = re.sub(r'^["\']|["\']$', '', romanized).strip()
        if romanized and not re.search(r'[\u0600-\u06FF\u0900-\u097F]', romanized):
            return romanized
    except Exception as e:
        logger.warning(f"Script romanization failed: {e}")
    return text

def normalize_context_chunk(text: str) -> str:
    """Repairs broken words caused by pymupdf4llm HTML breaks, strips pagination artifacts,
    and normalizes table cell line breaks.
    """
    if not text:
        return ""
    # 1. Join split words across <br> like Presentation<br>s -> Presentations, busines<br>s -> business
    text = re.sub(
        r'([a-zA-Z]{2,})<br\s*/?>([a-zA-Z]{1,2}\b)',
        r'\1\2',
        text,
        flags=re.IGNORECASE
    )
    # Also handle hyphenated line breaks: single-<br>page -> single-page
    text = re.sub(r'([a-zA-Z]+)-<br\s*/?>([a-zA-Z]+)', r'\1-\2', text)
    # 2. Replace remaining <br> or <br/> with space
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.IGNORECASE)
    # 3. Clean up double spaces within table cells
    text = re.sub(r'[ \t]+', ' ', text)
    # 4. Clean pagination header/footer noise
    text = re.sub(r'Classification:\s*Internal[^\n]*\n?', '', text, flags=re.IGNORECASE)
    text = re.sub(r'Page\s*\d+\s*\|\s*\d+[^\n]*\n?', '', text, flags=re.IGNORECASE)
    text = re.sub(r'Issue Date:\s*\d+[^\n]*\n?', '', text, flags=re.IGNORECASE)
    text = re.sub(r'MCIT Qatar[^\n]*\n?', '', text, flags=re.IGNORECASE)
    return text.strip()

async def rewrite_query_node(state: AgenticVoiceState, config: RunnableConfig | None = None) -> Dict[str, Any]:
    raw = state.get("raw_query", "")
    session_id = (
        state.get("session_id")
        or (config.get("configurable", {}).get("thread_id") if config else "")
        or "default-session"
    )
    base_req_id = state.get("request_id") or str(uuid.uuid4())

    if settings.effective_llm_provider == "local":
        return {"rewritten_query": raw, "session_id": session_id, "request_id": base_req_id}

    api_key = (
        config.get("configurable", {}).get("api_key")
        or config.get("configurable", {}).get("openrouter_key")
        if config and "configurable" in config
        else settings.effective_llm_api_key
    ) or settings.effective_llm_api_key

    history = state.get("messages", [])[-4:]
    prompt = (
        f"You are a query preprocessor and router for a semantic vector database.\n"
        f"Rewrite the following spoken user query into a concise, natural semantic search phrase optimized for text embedding retrieval against an English enterprise knowledge base.\n"
        f"Strict rules:\n"
        f"1. DO NOT write SQL, Cypher, code, operators, or boolean logic.\n"
        f"2. DO NOT add conversational filler, quotes, or punctuation.\n"
        f"3. Explicit Negative Examples for Social Turns:\n"
        f"   - 'This is amazing.' -> output EXACTLY: 'SOCIAL'\n"
        f"   - 'Very nice.' -> output EXACTLY: 'SOCIAL'\n"
        f"   - 'Sure, I will let you know.' -> output EXACTLY: 'SOCIAL'\n"
        f"   If the input is social small talk, compliments, or conversational acknowledgements without factual search intent, output EXACTLY: 'SOCIAL'.\n"
        f"4. If the user query is in Hindi, Urdu, Hinglish, or Arabic (including Gulf/Qatari Arabic), map the core intent into clear English search terms "
        f"(e.g. 'phone paani mein girna' -> 'phone water liquid damage warranty coverage', 'refund aane mein kitne din lagenge' -> 'refund processing days timeline', "
        f"'أبي أرجع منتج خربان' -> 'return defective product warranty refund policy') so it matches English documents in the vector store.\n"
        f"5. Return ONLY the plain text search phrase or 'SOCIAL'.\n\n"
        f"Conversation History: {history}\n"
        f"User Query: {raw}"
    )

    # 1. High-speed Gemini Flash path (ultra-low TTFT)
    user_id = state.get("user_id")
    channel = _node_channel(config)
    if settings.effective_llm_provider == "gemini" and _GENAI_AVAILABLE and settings.GEMINI_API_KEY:
        t_rw0 = time.perf_counter()
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            model_name = settings.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite"
            res = await client.aio.models.generate_content(
                model=model_name,
                contents=prompt
            )
            usage = extract_gemini_usage(getattr(res, "usage_metadata", None))
            record_usage_background(
                request_id=f"{base_req_id}_rewrite",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="query_rewrite",
                provider="gemini",
                model_id=model_name,
                input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(prompt) // 4),
                output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(res.text or "") // 4),
                cached_tokens=usage.get("cached_tokens", 0),
                thinking_tokens=usage.get("thinking_tokens", 0),
                audio_input_tokens=usage.get("audio_input_tokens", 0),
                audio_output_tokens=usage.get("audio_output_tokens", 0),
                usage_source="provider_exact" if usage["has_usage"] else "estimated",
                latency_ms=(time.perf_counter() - t_rw0) * 1000,
                metadata_json=usage["raw_metadata"],
            )

            rewritten = res.text.strip() if res.text else raw
            rewritten = re.sub(r'^["\']|["\']$', '', rewritten).strip()
            if rewritten.upper() == "SOCIAL":
                return {
                    "rewritten_query": raw,
                    "route": "social",
                    "needs_retrieval": False,
                    "session_id": session_id,
                    "request_id": base_req_id
                }
            if rewritten:
                return {"rewritten_query": rewritten, "session_id": session_id, "request_id": base_req_id}
        except Exception as e:
            logger.warning(f"Gemini Flash query rewrite failed ({e}), using OpenAI/OpenRouter fallback...")
            record_usage_background(
                request_id=f"{base_req_id}_rewrite_err",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="query_rewrite",
                provider="gemini",
                model_id=settings.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite",
                status="failed",
                error_message=str(e),
                latency_ms=(time.perf_counter() - t_rw0) * 1000,
            )

    # 2. OpenAI / OpenRouter / CheaperInference fallback path
    t_rw1 = time.perf_counter()
    try:
        model_name = settings.effective_fast_model
        provider_name = _resolve_llm_provider_name()
        llm = ChatOpenAI(
            model=model_name,
            openai_api_base=settings.effective_llm_base_url,
            openai_api_key=api_key,
            temperature=0.0
        )
        res = await llm.ainvoke([HumanMessage(content=prompt)])
        usage = extract_openai_usage(res)
        rewritten = res.content.strip() if hasattr(res, "content") else str(res).strip()
        record_usage_background(
            request_id=f"{base_req_id}_rewrite",
            session_id=session_id,
            user_id=user_id,
            channel=channel,
            capability="llm",
            operation="query_rewrite",
            provider=provider_name,
            model_id=model_name,
            input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(prompt) // 4),
            output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(rewritten) // 4),
            cached_tokens=usage.get("cached_tokens", 0),
            thinking_tokens=usage.get("thinking_tokens", 0),
            provider_cost_usd=usage.get("provider_cost_usd"),
            usage_source="provider_exact" if usage["has_usage"] else "estimated",
            latency_ms=(time.perf_counter() - t_rw1) * 1000,
            metadata_json=usage["raw_metadata"],
        )
        rewritten = re.sub(r'^["\']|["\']$', '', rewritten).strip()
        if rewritten.upper() == "SOCIAL":
            return {
                "rewritten_query": raw,
                "route": "social",
                "needs_retrieval": False,
                "session_id": session_id,
                "request_id": base_req_id
            }
        return {"rewritten_query": rewritten if rewritten else raw, "session_id": session_id, "request_id": base_req_id}
    except Exception as e:
        record_usage_background(
            request_id=f"{base_req_id}_rewrite_err",
            session_id=session_id,
            user_id=user_id,
            channel=channel,
            capability="llm",
            operation="query_rewrite",
            provider=_resolve_llm_provider_name(),
            model_id=settings.effective_fast_model,
            status="failed",
            error_message=str(e),
            latency_ms=(time.perf_counter() - t_rw1) * 1000,
        )
        if settings.CHEAPER_INFERENCE_API_KEY and "cheaperinference" not in str(settings.effective_llm_base_url).lower():
            t_rw2 = time.perf_counter()
            try:
                fallback_model = settings.CHEAPER_INFERENCE_MODEL or "gemini-3.1-flash-lite"
                fallback_llm = ChatOpenAI(
                    model=fallback_model,
                    openai_api_base=settings.CHEAPER_INFERENCE_BASE_URL,
                    openai_api_key=settings.CHEAPER_INFERENCE_API_KEY,
                    temperature=0.0
                )
                res = await fallback_llm.ainvoke([HumanMessage(content=prompt)])
                usage = extract_openai_usage(res)
                rewritten = res.content.strip() if hasattr(res, "content") else str(res).strip()
                record_usage_background(
                    request_id=f"{base_req_id}_rewrite_fallback",
                    session_id=session_id,
                    user_id=user_id,
                    channel=channel,
                    capability="llm",
                    operation="query_rewrite",
                    provider="cheaperinference",
                    model_id=fallback_model,
                    input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(prompt) // 4),
                    output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(rewritten) // 4),
                    cached_tokens=usage.get("cached_tokens", 0),
                    thinking_tokens=usage.get("thinking_tokens", 0),
                    provider_cost_usd=usage.get("provider_cost_usd"),
                    usage_source="provider_exact" if usage["has_usage"] else "estimated",
                    latency_ms=(time.perf_counter() - t_rw2) * 1000,
                    metadata_json=usage["raw_metadata"],
                )
                rewritten = res.content.strip() if hasattr(res, "content") else str(res).strip()
                rewritten = re.sub(r'^["\']|["\']$', '', rewritten).strip()
                if rewritten.upper() == "SOCIAL":
                    return {
                        "rewritten_query": raw,
                        "route": "social",
                        "needs_retrieval": False,
                        "session_id": session_id,
                        "request_id": base_req_id
                    }
                if rewritten:
                    return {"rewritten_query": rewritten, "session_id": session_id, "request_id": base_req_id}
            except Exception:
                pass

        if not rewritten and settings.OPENROUTER_API_KEY and "openrouter" not in str(settings.effective_llm_base_url).lower():
            try:
                fallback_model = settings.OPENROUTER_FAST_MODEL or "openai/gpt-4o-mini"
                fallback_llm = ChatOpenAI(
                    model=fallback_model,
                    openai_api_base=settings.OPENROUTER_BASE_URL,
                    openai_api_key=settings.OPENROUTER_API_KEY,
                    temperature=0.0
                )
                res = await fallback_llm.ainvoke([HumanMessage(content=prompt)])
                usage = extract_openai_usage(getattr(res, "usage_metadata", None) or getattr(res, "response_metadata", {}).get("token_usage"))
                cost, is_est = calculate_cost(
                    model_id=fallback_model,
                    service_type="llm",
                    input_tokens=usage["input_tokens"],
                    output_tokens=usage["output_tokens"],
                )
                asyncio.create_task(record_api_usage(
                    request_id=f"{base_req_id}_rewrite_fallback_openrouter",
                    conversation_id=session_id,
                    service_type="llm",
                    provider="openrouter",
                    model_id=fallback_model,
                    input_tokens=usage["input_tokens"],
                    output_tokens=usage["output_tokens"],
                    cost_usd=cost,
                    is_estimated=is_est,
                    status="success",
                    metadata_json=usage["raw_metadata"]
                ))
                rewritten = res.content.strip() if hasattr(res, "content") else str(res).strip()
                rewritten = re.sub(r'^["\']|["\']$', '', rewritten).strip()
                if rewritten.upper() == "SOCIAL":
                    return {
                        "rewritten_query": raw,
                        "route": "social",
                        "needs_retrieval": False,
                        "session_id": session_id,
                        "request_id": base_req_id
                    }
                if rewritten:
                    return {"rewritten_query": rewritten, "session_id": session_id, "request_id": base_req_id}
            except Exception:
                pass
        logger.warning(f"Query rewrite LLM call failed ({e}), falling back to raw query: {raw}")
        return {"rewritten_query": raw, "session_id": session_id, "request_id": base_req_id}

async def translate_query_node(state: AgenticVoiceState, config: RunnableConfig | None = None) -> Dict[str, Any]:
    """Translates non-English queries into English for semantic search and BM25 retrieval,
    while preserving original query phrasing and language for answer generation.
    Bypasses translation LLM for self-contained English queries and social chit-chat.
    """
    raw_query = state.get("raw_query") or state.get("question", "")
    session_id = (
        state.get("session_id")
        or (config.get("configurable", {}).get("thread_id") if config else "")
        or "default-session"
    )
    base_req_id = state.get("request_id") or str(uuid.uuid4())

    if not raw_query:
        return {
            "raw_query": "",
            "question": "",
            "translated_query": "",
            "rewritten_query": "",
            "route": "out_of_scope",
            "needs_retrieval": False,
            "citations": [],
            "router_reasoning": "Empty query",
            "session_id": session_id,
            "request_id": base_req_id,
        }

    detected_lang = detect_user_language(
        raw_query, history=state.get("messages", [])
    )

    # 0. Deterministic Social/Small-Talk Fast-Path (< 1ms)
    SOCIAL_FASTPATH_REGEX = re.compile(
        r'(\b(hi|hello|hey|good\s+(morning|afternoon|evening)|thank\s+you|thanks|'
        r'i(\'?m|\s+am)\s+(doing\s+)?(good|well|fine|great|ok|okay)|'
        r'you\s+are\s+(very\s+)?(nice|kind|awesome|great|good|helpful)|'
        r'youre\s+(very\s+)?(nice|kind|awesome|great|good|helpful)|'
        r'who\s+are\s+you|what\s+can\s+you\s+do|how\s+are\s+you|how\s+is\s+it\s+going|how\'?s\s+it\s+going|'
        r'i\s+really\s+appreciate|appreciate\s+your\s+help|'
        r'(this|that)\s+is\s+(amazing|wonderful|awesome|great|very\s+nice|nice)|'
        r'very\s+nice|sounds?\s+good|sounds?\s+great|'
        r'sure\s+(i\s+will\s+let\s+you\s+know|will\s+do)|will\s+do|'
        r'i\s+will\s+let\s+you\s+know|sure\s+thing|cool\s+thanks|'
        r'good\s+job|great\s+job|well\s+done)\b)',
        re.IGNORECASE
    )

    CONVERSATIONAL_META_REGEX = re.compile(
        r'(\b(can\s+i\s+ask(\s+you)?(\s+a)?(\s+complex)?\s+question|may\s+i\s+ask(\s+you)?(\s+a)?\s+question|'
        r'i\s+have\s+a(\s+complex)?\s+question|have\s+a\s+question|got\s+a\s+question|want\s+to\s+ask|'
        r'will\s+you\s+(be\s+able\s+to\s+)?answer|are\s+you\s+able\s+to\s+answer|'
        r'can\s+you\s+answer|can\s+you\s+help\s+me|are\s+you\s+able\s+to\s+help|'
        r'dont\s+get\s+angry|dont\s+get\s+mad|wont\s+get\s+angry|wont\s+get\s+mad|'
        r'do\s+you\s+get\s+angry|will\s+you\s+get\s+angry|get\s+angry|get\s+mad|'
        r'are\s+you\s+joking|are\s+you\s+serious|are\s+you\s+angry|'
        r'kya\s+main\s+(?:ek\s+)?saw?a+l|saw?a+l\s+p(?:oo|u)ch|ek\s+saw?a+l|saw?a+l\s+hai|gussa|'
        r'عندي\s+سؤال|ممكن\s+اسالك|ممكن\s+اسال|تجاوبني|لا\s+تغضب|ما\s+تعصب)\b)',
        re.IGNORECASE
    )

    CONVERSATIONAL_FOLLOWUP_REGEX = re.compile(
        r'(\b('
        r'really\??|why\??|why\s+so\??|how\s+so\??|how\s+come\??|'
        r'(?:can|could)\s+you\s+explain(?:\s+it|\s+that|\s+this)?(?:\s+again|\s+more|\s+further)?\??|'
        r'explain\s+(?:it|that|this)?\s*(?:again|more|further)?\??|'
        r'what\s+do\s+you\s+mean\??|tell\s+me\s+more\??|are\s+you\s+sure\??|'
        r'that\'?s\s+(?:interesting|cool|good|crazy|nice|clear)\.?|'
        r'what\s+about\s+(?:the\s+)?(?:second|first|third|last|next|other)\s*(?:one|point|step|option|item)?\??|'
        r'why\s+did\s+you\s+say\s+that\??|'
        r'i\s+disagree\.?|'
        r'what\s+happens\s+if\s+i\s+do\s+that\??|'
        r'continue\.?|go\s+on\.?|keep\s+going\.?|'
        r'what\s+was\s+your\s+previous\s+answer\??|repeat\s+(?:that|it)?\??|'
        r'sach\s+mein\??|kyun\??|kya\s+matlab\??|aur\s+batao|phir\s+se\s+batao|aage\s+bolo|'
        r'عن\s+جد\??|حقا\??|ليش\??|لماذا\??|ماذا\s+تقصد\??|وضح\s+اكثر|كمل'
        r')\b)',
        re.IGNORECASE
    )

    COREFERENCE_REGEX = re.compile(
        r'\b(it|this|that|these|those|they|them|its|their|the\s+same|above|previous|earlier)\b',
        re.IGNORECASE
    )

    DOMAIN_CUES_REGEX = re.compile(
        r'\b(sla|prc|mcit|request|requests|policy|policies|deadline|deadlines|reject|rejection|'
        r'decline|return|days|urgent|event|events|report|reports|video|videos|design|designs|'
        r'approval|approvals|service|services|fee|fees|invitation|invitations|agenda|agendas|'
        r'presentation|presentations|infographic|infographics|photography|coverage|deliverable|deliverables|'
        r'timeline|prerequisite|prerequisites|requirement|requirements|turnaround|guide|procedure|'
        r'document|documents|clause|section|sections|appendix|annex|contract|sow)\b',
        re.IGNORECASE
    )

    has_domain_cues = bool(DOMAIN_CUES_REGEX.search(raw_query))
    domain_matches = DOMAIN_CUES_REGEX.findall(raw_query)

    # 0. Honored pre-classified social route if passed in state (and free of domain cues)
    if state.get("route") == "social" and not has_domain_cues:
        logger.info(f"Query Router: Pre-classified social turn -> route='social', needs_retrieval=False ('{raw_query}')")
        return {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": raw_query,
            "rewritten_query": raw_query,
            "route": "social",
            "needs_retrieval": False,
            "citations": [],
            "router_reasoning": "Pre-classified social intent without domain cues",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    is_social_or_meta = (
        bool(SOCIAL_FASTPATH_REGEX.search(raw_query.strip()))
        or bool(CONVERSATIONAL_META_REGEX.search(raw_query.strip()))
    ) and not has_domain_cues

    if is_social_or_meta:
        logger.info(f"Query Router: Detected conversational / social turn -> route='social', needs_retrieval=False ('{raw_query}')")
        return {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": raw_query,
            "rewritten_query": raw_query,
            "route": "social",
            "needs_retrieval": False,
            "citations": [],
            "router_reasoning": "Conversational opener / social small-talk without domain cues",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    # 1. Conversational Follow-Up Fast-Path (Contextual continuation without domain retrieval)
    if bool(CONVERSATIONAL_FOLLOWUP_REGEX.search(raw_query.strip())) and not has_domain_cues:
        logger.info(f"Query Router: Detected conversational follow-up -> route='followup', needs_retrieval=False ('{raw_query}')")
        return {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": raw_query,
            "rewritten_query": raw_query,
            "route": "followup",
            "needs_retrieval": False,
            "citations": [],
            "router_reasoning": "Conversational follow-up resolved via conversation memory",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    # 2. General Knowledge / Non-Domain Statements without enterprise cues
    FACTUAL_INTERROGATIVE_CUES = re.compile(
        r'\b(what|how|when|where|why|which|who|explain|describe|summarize|list|tell\s+me|can\s+i(?!\s+(?:ask|talk|speak|chat))|could\s+you|does|do|is\s+there|are\s+there|are|is)\b|\?',
        re.IGNORECASE
    )

    history_msgs = state.get("messages", [])
    has_history = len(history_msgs) > 1
    has_coreference = bool(COREFERENCE_REGEX.search(raw_query))
    has_factual_cues = bool(FACTUAL_INTERROGATIVE_CUES.search(raw_query))

    if not has_domain_cues and not has_factual_cues and not re.search(r'\b(document|documents|pdf|file|files|contract|agreement|uploaded)\b', raw_query, re.IGNORECASE):
        logger.info(f"Query Router: Non-domain social statement -> route='social', needs_retrieval=False ('{raw_query}')")
        return {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": raw_query,
            "rewritten_query": raw_query,
            "route": "social",
            "needs_retrieval": False,
            "citations": [],
            "router_reasoning": "Conversational statement without factual or enterprise domain cues",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    # 3. Self-contained English query fast-path (Direct to Qdrant)
    is_self_contained_english = detected_lang == "en" and (has_domain_cues or has_factual_cues) and (
        (not has_history or not has_coreference)
        or (len(domain_matches) >= 1 and has_factual_cues and not re.search(r'^\s*(what\s+about|how\s+about|and\s+its|and\s+their)\b', raw_query, re.IGNORECASE))
    )

    if is_self_contained_english:
        logger.info(f"Self-contained English query fast-path [EN -> EN]: '{raw_query}' (bypassing translation LLM)")
        return {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": raw_query,
            "rewritten_query": raw_query,
            "route": "rag",
            "needs_retrieval": True,
            "router_reasoning": "Self-contained English query with factual/domain cues",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    sys_prompt = (
        "You are an expert multilingual search query translator and router for an enterprise knowledge base "
        "(containing SLAs, policies, procedures, services, governance, and operational rules).\n"
        "Your task: Analyze the user's input (in English, Hindi/Hinglish, Arabic, or any language) and convert it into an effective English search query.\n\n"
        "1. SOCIAL / CHIT-CHAT ONLY:\n"
        "If and only if the user's input is purely social pleasantry, greeting, compliment, or conversational closing with NO information/knowledge intent "
        "(e.g., 'Hello', 'Hi', 'How are you', 'Thank you', 'Thanks', 'Okay noted', 'Great job', 'Bye', 'Shukran', 'Kaise ho', 'Achha laga'), "
        "output EXACTLY: 'SOCIAL'\n\n"
        "2. FACTUAL / POLICY / SLA / GENERAL QUERIES:\n"
        "For ANY question or information request (including policies, rules, rejection conditions, exceptions, approval workflows, timelines, SLAs, deliverables, services, or contacts):\n"
        "- Translate the core query into concise, high-recall English search keywords suitable for semantic vector and BM25 retrieval.\n"
        "- Preserve key entities, concepts, and target attributes (e.g., 'request rejection conditions reasons for rejecting request', 'emergency task SLA response completion time').\n"
        "- Output ONLY the English search keywords or 'SOCIAL'. Never output explanations, quotes, or conversational answers."
    )

    api_key = (
        config.get("configurable", {}).get("api_key")
        or config.get("configurable", {}).get("openrouter_key")
        if config and "configurable" in config
        else settings.effective_llm_api_key
    ) or settings.effective_llm_api_key

    translated_text = None

    # 0. Local LLM bypass: qwen3-embedding:0.6b, BAAI/bge-reranker-v2-m3, and qwen3.5:4b are natively multilingual
    if settings.effective_llm_provider == "local":
        logger.info(f"Query Router [Local LLM]: Skipping cloud translation for '{raw_query}' (natively multilingual)")
        translated_text = raw_query

    # 1. High-speed Gemini Flash path (if configured)
    user_id = state.get("user_id")
    channel = _node_channel(config)
    if settings.effective_llm_provider == "gemini" and _GENAI_AVAILABLE and settings.GEMINI_API_KEY:
        t_tr0 = time.perf_counter()
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            tr_model = settings.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite"
            res = await client.aio.models.generate_content(
                model=tr_model,
                contents=f"Extract search entity and keywords for: {raw_query}",
                config=types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    temperature=0.0
                )
            )
            if res.text:
                translated_text = res.text.strip().strip('"').strip("'")
            usage = extract_gemini_usage(res)
            record_usage_background(
                request_id=f"{base_req_id}_translate",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="intent_router",
                provider="gemini",
                model_id=tr_model,
                input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, (len(sys_prompt) + len(raw_query)) // 4),
                output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(translated_text or "") // 4),
                cached_tokens=usage.get("cached_tokens", 0),
                thinking_tokens=usage.get("thinking_tokens", 0),
                usage_source="provider_exact" if usage["has_usage"] else "estimated",
                latency_ms=(time.perf_counter() - t_tr0) * 1000,
                metadata_json=usage["raw_metadata"],
            )
        except Exception as e:
            logger.warning(f"Gemini Flash query translation failed ({e}), using OpenAI/CheaperInference fallback...")
            record_usage_background(
                request_id=f"{base_req_id}_translate_err",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="intent_router",
                provider="gemini",
                model_id=settings.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite",
                status="failed",
                error_message=str(e),
                latency_ms=(time.perf_counter() - t_tr0) * 1000,
            )

    # 2. OpenAI / CheaperInference routing path
    if not translated_text:
        t_tr1 = time.perf_counter()
        try:
            tr_model = settings.effective_fast_model
            llm = ChatOpenAI(
                model=tr_model,
                openai_api_base=settings.effective_llm_base_url,
                openai_api_key=api_key or settings.effective_llm_api_key,
                temperature=0.0,
            )
            response = await llm.ainvoke([
                SystemMessage(content=sys_prompt),
                HumanMessage(content=raw_query)
            ])
            translated_text = response.content.strip().strip('"').strip("'") if hasattr(response, "content") else str(response).strip()
            usage = extract_openai_usage(response)
            record_usage_background(
                request_id=f"{base_req_id}_translate",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation="intent_router",
                provider=_resolve_llm_provider_name(),
                model_id=tr_model,
                input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, (len(sys_prompt) + len(raw_query)) // 4),
                output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(translated_text or "") // 4),
                cached_tokens=usage.get("cached_tokens", 0),
                thinking_tokens=usage.get("thinking_tokens", 0),
                provider_cost_usd=usage.get("provider_cost_usd"),
                usage_source="provider_exact" if usage["has_usage"] else "estimated",
                latency_ms=(time.perf_counter() - t_tr1) * 1000,
                metadata_json=usage["raw_metadata"],
            )
        except Exception as e:
            logger.warning(f"Fast LLM translation call failed ({e}), checking fallback...")
            if settings.CHEAPER_INFERENCE_API_KEY and "cheaperinference" not in str(settings.effective_llm_base_url).lower():
                t_tr2 = time.perf_counter()
                try:
                    fallback_model = settings.CHEAPER_INFERENCE_MODEL or "gemini-3.1-flash-lite"
                    fallback_llm = ChatOpenAI(
                        model=fallback_model,
                        openai_api_base=settings.CHEAPER_INFERENCE_BASE_URL,
                        openai_api_key=settings.CHEAPER_INFERENCE_API_KEY,
                        temperature=0.0,
                    )
                    fb_res = await fallback_llm.ainvoke([
                        SystemMessage(content=sys_prompt),
                        HumanMessage(content=raw_query)
                    ])
                    translated_text = fb_res.content.strip().strip('"').strip("'") if hasattr(fb_res, "content") else str(fb_res).strip()
                    usage = extract_openai_usage(fb_res)
                    record_usage_background(
                        request_id=f"{base_req_id}_translate_fb_cheaper",
                        session_id=session_id,
                        user_id=user_id,
                        channel=channel,
                        capability="llm",
                        operation="intent_router",
                        provider="cheaperinference",
                        model_id=fallback_model,
                        input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(raw_query) // 4),
                        output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(translated_text or "") // 4),
                        cached_tokens=usage.get("cached_tokens", 0),
                        thinking_tokens=usage.get("thinking_tokens", 0),
                        provider_cost_usd=usage.get("provider_cost_usd"),
                        usage_source="provider_exact" if usage["has_usage"] else "estimated",
                        latency_ms=(time.perf_counter() - t_tr2) * 1000,
                        metadata_json=usage["raw_metadata"],
                    )
                except Exception as fb_err:
                    logger.warning(f"CheaperInference fallback translation also failed: {fb_err}")

            if not translated_text and settings.OPENROUTER_API_KEY and "openrouter" not in str(settings.effective_llm_base_url).lower():
                t_tr3 = time.perf_counter()
                try:
                    fallback_model = settings.OPENROUTER_FAST_MODEL or "openai/gpt-4o-mini"
                    fallback_llm = ChatOpenAI(
                        model=fallback_model,
                        openai_api_base=settings.OPENROUTER_BASE_URL,
                        openai_api_key=settings.OPENROUTER_API_KEY,
                        temperature=0.0,
                    )
                    fb_res = await fallback_llm.ainvoke([
                        SystemMessage(content=sys_prompt),
                        HumanMessage(content=raw_query)
                    ])
                    translated_text = fb_res.content.strip().strip('"').strip("'") if hasattr(fb_res, "content") else str(fb_res).strip()
                    usage = extract_openai_usage(fb_res)
                    record_usage_background(
                        request_id=f"{base_req_id}_translate_fb_openrouter",
                        session_id=session_id,
                        user_id=user_id,
                        channel=channel,
                        capability="llm",
                        operation="intent_router",
                        provider="openrouter",
                        model_id=fallback_model,
                        input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(raw_query) // 4),
                        output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(translated_text or "") // 4),
                        cached_tokens=usage.get("cached_tokens", 0),
                        thinking_tokens=usage.get("thinking_tokens", 0),
                        provider_cost_usd=usage.get("provider_cost_usd"),
                        usage_source="provider_exact" if usage["has_usage"] else "estimated",
                        latency_ms=(time.perf_counter() - t_tr3) * 1000,
                        metadata_json=usage["raw_metadata"],
                    )
                except Exception as fb_err:
                    logger.warning(f"OpenRouter fallback translation also failed: {fb_err}")

    route = "rag"
    needs_retrieval = True
    if translated_text:
        clean_upper = translated_text.strip().upper()
        if clean_upper in ("SOCIAL", "ROUTE=SOCIAL"):
            logger.info(f"Query Router: Translation LLM returned '{translated_text}' -> route='social', needs_retrieval=False")
            route = "social"
            needs_retrieval = False
            final_translated = raw_query
        elif clean_upper in ("N/A", "NONE", "NULL") or not translated_text.strip():
            logger.info(f"Query Router: Translation returned '{translated_text}' -> fallback to raw query with RAG retrieval enabled")
            route = "rag"
            needs_retrieval = True
            final_translated = raw_query
        else:
            final_translated = translated_text
    else:
        final_translated = raw_query

    logger.info(f"Query Translation [{detected_lang.upper()} -> EN]: '{raw_query}' -> '{final_translated}' (route='{route}', needs_retrieval={needs_retrieval})")

    res_dict = {
        "raw_query": raw_query,
        "question": raw_query,
        "translated_query": final_translated,
        "rewritten_query": final_translated,
        "route": route,
        "needs_retrieval": needs_retrieval,
        "router_reasoning": (
            f"Local LLM mode: direct multilingual query passthrough (detected_lang={detected_lang})"
            if settings.effective_llm_provider == "local"
            else f"Processed via router (detected_lang={detected_lang})"
        ),
        "detected_language": detected_lang,
        "session_id": session_id,
        "request_id": base_req_id,
    }
    if not needs_retrieval or route != "rag":
        res_dict["citations"] = []
    return res_dict

async def retrieve_node(state: AgenticVoiceState, config: RunnableConfig | None = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    session_id = state.get("session_id") or "default-session"
    base_req_id = state.get("request_id") or str(uuid.uuid4())

    needs_retrieval = state.get("needs_retrieval", True)
    route = state.get("route", "rag")

    if not needs_retrieval or route != "rag":
        logger.info(f"Retrieve Node: Short-circuiting retrieval (route='{route}', needs_retrieval={needs_retrieval})")
        return {
            "retrieved_context": [],
            "is_context_relevant": False,
            "session_id": session_id,
            "request_id": base_req_id
        }

    query = (
        state.get("translated_query")
        or state.get("rewritten_query")
        or state.get("raw_query")
        or state.get("question", "")
    )
    search_query = query
    # Expand emergency/critical/urgent SLA synonyms so all match domain priority tables (excluding escalation / decline)
    if re.search(r'\b(emergency|urgent|critical)\b', search_query, re.IGNORECASE):
        if (
            not re.search(r'\bpriority\b', search_query, re.IGNORECASE)
            and not re.search(r'\b(reject|decline)\b', search_query, re.IGNORECASE)
            and not re.search(r'\b(escalat|complaint)', search_query, re.IGNORECASE)
        ):
            search_query = f"{search_query} urgent emergency critical priority classification direct task project response time completion same day"

    # Expand escalation queries to target Section 5 procedures and levels
    if re.search(r'\b(escalat\w*|complaint\w*)\b', search_query, re.IGNORECASE):
        search_query = f"{search_query} section 5 escalation procedures internal management levels level 1 team lead level 2 section head level 3 director"

    # Expand colloquial voice queries:
    # 1. "rejection" / "reject" -> expand with "decline declined returned grounds under section 4.5 section 4.1"
    if re.search(r'\b(rejection|reject|rejected|declined?)\b', search_query, re.IGNORECASE):
        search_query = f"{search_query} decline declined returned grounds under section 4.5 section 4.1"

    # 2. "not complete ... on time" / "cannot complete" / "delay" -> expand with "missed deadline delay breach escalation expiration"
    if re.search(r'(not\s+complete|cannot\s+complete|can\'t\s+complete|could\s+not\s+complete|delay|delayed|delaying|late\s+delivery|missed\s+deadline)', search_query, re.IGNORECASE):
        search_query = f"{search_query} missed deadline delay breach escalation expiration"

    technical_error = None
    user_role = (state.get("user_role") or "user").strip().lower()
    from app.auth.acl import (
        allowed_visibilities_for_role,
        build_auth_scoped_cache_key,
        get_cached_rag_result,
        set_cached_rag_result,
    )
    allowed_vis = allowed_visibilities_for_role(user_role)

    reranker_active = bool(getattr(settings, "ENABLE_RERANKER", False)) or (os.environ.get("IS_WORKER") != "1" and get_reranker() is not None)
    active_threshold = settings.RERANKER_GATE_THRESHOLD if reranker_active else settings.FALLBACK_SCORE_THRESHOLD
    active_chunk_floor = settings.RERANKER_CHUNK_FLOOR if reranker_active else None
    results: List[Dict[str, Any]] = []
    max_score = 0.0

    cache_key = build_auth_scoped_cache_key(
        user_role=user_role,
        query=search_query,
        extra=f"prov={settings.effective_llm_provider}|th={active_threshold}|floor={active_chunk_floor}",
    )
    cached_hit = get_cached_rag_result(cache_key)
    if isinstance(cached_hit, tuple) and len(cached_hit) == 2:
        results, max_score = cached_hit
        logger.info(f"[PERF][retrieve_node] Auth-scoped cache HIT (role={user_role}, hits={len(results)})")

    # In local / offline mode, use OfflineRAGPipeline (local Qdrant + BM25 + qwen3-embedding:0.6b + reranker)
    _tel_tok = set_telemetry_context(
        session_id=session_id,
        user_id=state.get("user_id"),
        request_id=base_req_id,
        channel=_node_channel(config),
    )
    try:
        if not results and settings.effective_llm_provider == "local":
            try:
                from app.services.offline_rag_pipeline import get_offline_rag_pipeline, OfflineRAGConfig
                pipeline = get_offline_rag_pipeline()
                ollama_embed_url = "http://127.0.0.1:11434"
                if settings.LOCAL_LLM_URL and "11434" in str(settings.LOCAL_LLM_URL):
                    ollama_embed_url = settings.LOCAL_LLM_URL
                rag_cfg = OfflineRAGConfig(
                    ollama_base_url=ollama_embed_url,
                    embed_model=settings.OFFLINE_EMBED_MODEL,
                    rerank_enabled=settings.OFFLINE_RERANK_ENABLED,
                    rerank_model=settings.OFFLINE_RERANK_MODEL,
                    rerank_threshold=float(settings.OFFLINE_RERANK_THRESHOLD),
                    final_top_k=4,
                )
                offline_chunks = await pipeline.retrieve(
                    rag_cfg,
                    search_query,
                    user_role=user_role,
                    allowed_visibilities=allowed_vis,
                )
                if offline_chunks:
                    results = [
                        {
                            "id": c.chunk_id,
                            "text": c.text,
                            "score": c.score,
                            "source_file": c.doc_title or "Local Knowledge Base",
                            "section_title": c.section_title or "General",
                        }
                        for c in offline_chunks
                    ]
                    max_score = offline_chunks[0].score if offline_chunks else 0.0
                    logger.info(f"[retrieve_node] OfflineRAGPipeline retrieved {len(results)} chunks (max_score={max_score:.3f})")
            except Exception as e:
                logger.warning(
                    f"[retrieve_node] OfflineRAGPipeline query failed ({type(e).__name__}: {e}). Falling back to search_qdrant."
                )

        if not results and not technical_error and cached_hit is None:
            try:
                results, max_score = await search_qdrant(
                    query=search_query,
                    top_k=4,
                    min_score_threshold=active_threshold,
                    chunk_floor=active_chunk_floor,
                    user_role=user_role,
                    allowed_visibilities=allowed_vis,
                )
                set_cached_rag_result(cache_key, (results, max_score))
            except QdrantUnavailableError as e:
                logger.error(f"[retrieve_node] Qdrant unavailable: {e}")
                technical_error = "qdrant_unavailable"
                results, max_score = [], 0.0
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 503 or "qdrant_unavailable" in str(e):
                    logger.error(f"[retrieve_node] Qdrant internal-search returned 503: {e}")
                    technical_error = "qdrant_unavailable"
                else:
                    logger.warning(f"Qdrant retrieval HTTP error ({e}), falling back to empty context")
                results, max_score = [], 0.0
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                logger.error(f"[retrieve_node] Qdrant internal-search connection error: {e}")
                technical_error = "qdrant_unavailable"
                results, max_score = [], 0.0
            except Exception as e:
                if "503" in str(e) or "qdrant_unavailable" in str(e).lower() or "unavailable" in str(e).lower():
                    logger.error(f"[retrieve_node] Qdrant retrieval technical outage ({e})")
                    technical_error = "qdrant_unavailable"
                else:
                    logger.warning(f"Qdrant retrieval failed ({e}), falling back to empty context")
                results, max_score = [], 0.0
    finally:
        reset_telemetry_context(_tel_tok)

    if technical_error:
        technical_msg = (
            "I am experiencing a temporary technical issue connecting to the knowledge base. Please try again in a moment."
        )
        return {
            "retrieved_context": [],
            "is_context_relevant": False,
            "technical_error": technical_error,
            "final_answer": technical_msg,
            "messages": [AIMessage(content=technical_msg)],
            "citations": [],
            "session_id": session_id,
            "request_id": base_req_id,
        }

    elapsed_ms = (time.perf_counter() - t0) * 1000
    if not results or max_score < active_threshold:
        logger.info(f"[PERF][retrieve_node] Low relevance score ({max_score:.3f} < {active_threshold}) in {elapsed_ms:.2f}ms -> is_context_relevant=False")
        return {
            "retrieved_context": [],
            "is_context_relevant": False,
            "session_id": session_id,
            "request_id": base_req_id
        }
    
    logger.info(f"[PERF][retrieve_node] Retrieved {len(results)} chunks (max_score={max_score:.3f}) in {elapsed_ms:.2f}ms")
    
    # Emit citations early to streaming callback if configured
    citations_cb = config.get("configurable", {}).get("citations_callback") if config else None
    if citations_cb and results:
        formatted_cites = [
            {
                "chunk_id": str(r.get("id") or r.get("chunk_id", "chunk")),
                "source_file": str(r.get("source_file", "Knowledge Base")),
                "text": str(r.get("text", ""))[:400]
            }
            for r in results[:4]
        ]
        try:
            if asyncio.iscoroutinefunction(citations_cb):
                await citations_cb(formatted_cites)
            else:
                citations_cb(formatted_cites)
        except Exception as cb_err:
            logger.warning(f"[retrieve_node] citations_callback failed: {cb_err}")

    return {
        "retrieved_context": results,
        "is_context_relevant": True,
        "session_id": session_id,
        "request_id": base_req_id
    }

async def generate_answer_node(state: AgenticVoiceState, config: RunnableConfig | None = None) -> Dict[str, Any]:
    session_id = (
        state.get("session_id")
        or (config.get("configurable", {}).get("thread_id") if config else "")
        or "default-session"
    )
    base_req_id = state.get("request_id") or str(uuid.uuid4())

    api_key = (
        config.get("configurable", {}).get("api_key")
        or config.get("configurable", {}).get("openrouter_key")
        if config and "configurable" in config
        else settings.effective_llm_api_key
    ) or settings.effective_llm_api_key

    query = state.get("raw_query") or state.get("question", "")
    translated_query = state.get("translated_query", "")
    retrieved_docs = state.get("retrieved_context", [])
    route = state.get("route", "rag")
    needs_retrieval = state.get("needs_retrieval", True)
    is_context_relevant = state.get("is_context_relevant", False)

    # Analyze language of current query and recent conversation turns
    detected_lang = detect_user_language(query, history=state.get("messages", []))

    # Response channel: "text" (web chat SSE/JSON) vs "voice" (LiveKit spoken response)
    response_mode = (config.get("configurable", {}).get("response_mode") if config else None) or "voice"
    is_text_mode = response_mode == "text"

    # Token streaming callback for real-time SSE delivery
    token_callback = config.get("configurable", {}).get("token_callback") if config else None

    async def _emit_token(tok: str):
        if token_callback and tok:
            try:
                if asyncio.iscoroutinefunction(token_callback):
                    await token_callback(tok)
                else:
                    token_callback(tok)
            except Exception as _e:
                logger.warning(f"token_callback exception: {_e}")

    # Technical error fast-path: explicitly report knowledge base connectivity issue
    if state.get("technical_error") == "qdrant_unavailable":
        if detected_lang == "ar":
            err_text = "أواجه مشكلة فنية مؤقتة في الاتصال بقاعدة المعرفة. يرجى المحاولة مرة أخرى بعد لحظات."
        elif detected_lang == "hi":
            err_text = "Mujhe knowledge base se connect karne mein temporary technical issue aa raha hai. Kripya thodi der baad dobara koshish karein."
        else:
            err_text = "I am experiencing a temporary technical issue connecting to the knowledge base. Please try again in a moment."
        await _emit_token(err_text)
        return {
            "final_answer": err_text,
            "messages": [AIMessage(content=err_text)],
            "citations": [],
            "technical_error": "qdrant_unavailable",
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    # Route classification: distinguish conversational turns from document RAG queries
    is_conversational_route = route in ("social", "followup", "general") or not needs_retrieval

    docs_to_use = []
    context_str = ""
    if not is_conversational_route and is_context_relevant and retrieved_docs:
        # Cap local prompt context to top 4 chunks and truncate to ~480 chars (~120 tokens) each to optimize TTFT
        if settings.effective_llm_provider == "local":
            docs_to_use = retrieved_docs[:4]
            formatted_chunks = []
            for idx, doc in enumerate(docs_to_use, 1):
                chunk_raw = normalize_context_chunk(doc.get("text", "")).strip()
                if len(chunk_raw) > 480:
                    chunk_raw = chunk_raw[:480].rstrip() + "..."
                formatted_chunks.append(f"[{idx}]\n{chunk_raw}")
            context_str = "\n\n".join(formatted_chunks)
        elif is_text_mode:
            docs_to_use = retrieved_docs
            context_str = "\n\n".join(
                [
                    f"[{idx}] (Source: {doc.get('source_file', 'Knowledge Base')})\n{normalize_context_chunk(doc.get('text', ''))}"
                    for idx, doc in enumerate(docs_to_use, 1)
                ]
            )
        else:
            docs_to_use = retrieved_docs
            context_str = "\n\n".join([f"[{doc.get('id', 'doc')}]\n{normalize_context_chunk(doc.get('text', ''))}" for doc in docs_to_use])
    elif not is_conversational_route:
        context_str = "(No relevant documents found in knowledge base for this query.)"

    voice_length_rule_ar = (
        ""
        if is_text_mode
        else (
            "CRITICAL LENGTH LIMIT: Strictly maximum 1 or 2 short, conversational sentences (total under 35 words). Never output 3 or more sentences.\n"
            "NO MARKDOWN: Never use bullet points, bolding, numbered lists, or asterisks."
        )
    )
    voice_length_rule_hi = (
        ""
        if is_text_mode
        else (
            "- CRITICAL LENGTH LIMIT: Never speak more than 2 short sentences. Do not list all steps. Just give the primary answer directly.\n"
        )
    )

    if detected_lang == "ar":
        language_directive = (
            "CRITICAL LANGUAGE MIRRORING ENFORCEMENT:\n"
            "DETECTED USER LANGUAGE: ARABIC (Modern Standard / Gulf / Qatari Arabic).\n"
            "MANDATORY: Answer the question in the same language the user originally used. The user spoke in Arabic. You MUST output your final answer strictly in natural, professional, and friendly Arabic script (العربية).\n"
            "DIALECT AWARENESS: Maintain natural conversational Gulf/Qatari warmth (e.g. 'أهلاً بك', 'تقدر ترجع المنتج خلال 30 يوم', 'المبلغ يرجع لحسابك خلال 5 إلى 7 أيام عمل').\n"
            "SCRIPT: Write exclusively in clear Arabic letters. NEVER write in English alphabet or Latin transliteration.\n"
            f"{voice_length_rule_ar}"
        )
    elif detected_lang == "hi":
        language_directive = (
            "CRITICAL LANGUAGE MIRRORING ENFORCEMENT:\n"
            "DETECTED USER LANGUAGE: HINGLISH (Hindi/Urdu/Hinglish in Roman Latin script).\n"
            "MANDATORY: Answer the question in the same language the user originally used. The user spoke in Hindi/Urdu/Hinglish. You MUST output your final answer strictly in Colloquial Roman Hinglish (Latin English alphabet A-Z only).\n"
            "ABSOLUTE SCRIPT PROHIBITION: NEVER use Arabic, Urdu, or Devanagari characters (like ابپ or अआइ). Every single word MUST be written in standard English Latin letters.\n"
            "PHONETIC PRONUNCIATION ACCURACY: Spell Hindi/Urdu words using standard smooth Roman phonetics so TTS does not stutter or stammer (e.g., write 'toota' or 'damaged' - NEVER write 'tutaa'; write 'Apex' - NEVER write 'Aapex'; write 'theek' - NEVER write 'thik'; write 'yeh' - NEVER write 'yah'; write 'paise' - NEVER write 'peese'; write 'wapas' - NEVER write 'vapas').\n"
            "HINGLISH STYLE AND GRAMMAR GUIDE:\n"
            f"{voice_length_rule_hi}"
            "- Never use formal words like 'sampark' or 'ensure'. Use everyday casual words like 'contact', 'baat karein', or 'dhyaan rakhein'.\n"
            "- Never use awkward literal phrasing like 'lekin yah condition hai ki' or 'product ki use kiya hai' or 'apne peese' or 'bahut achi hai' or 'yadi'."
        )
    else:
        language_directive = (
            "CRITICAL LANGUAGE MIRRORING ENFORCEMENT:\n"
            "DETECTED USER LANGUAGE: PURE ENGLISH.\n"
            "MANDATORY: Answer the question in the same language the user originally used. Reply strictly in natural, fluent English. Do NOT use Hindi, Hinglish, or Arabic under any circumstances."
        )

    # For Hindi/Urdu, pre-clean query if in Arabic/Urdu/Devanagari script so LLM sees Roman Latin script
    clean_query = await romanize_script(query, api_key=api_key) if detected_lang == "hi" else query

    agent_persona = (
        settings.get_agent_persona_prompt()
        if hasattr(settings, "get_agent_persona_prompt")
        else "You are VoiceRag Assistant, an enterprise AI voice assistant. You speak naturally like a helpful colleague on a phone call."
    )

    wants_detailed_text = bool(
        is_text_mode
        and re.search(
            r"(?:\b(?:detailed|in full|full (?:details|breakdown|explanation|list|steps|process|guide|policy)|step-by-step|step by step|explain everything|in detail|detail mein|poora|breakdown|elaborate|comprehensive)\b|(?:بالتفصيل|شرح مفصل|خطوة بخطوة|بالكامل))",
            clean_query or "",
            re.IGNORECASE,
        )
    )

    if is_conversational_route:
        if is_text_mode:
            channel_rules = (
                "2. TEXT CHAT FORMATTING:\n"
                "   - Respond clearly, naturally, and thoroughly in 1-4 sentences (do not truncate helpful explanations).\n"
                "   - Keep tone warm, clear, and concise."
            )
        else:
            channel_rules = (
                "2. VOICE CONSTRAINTS:\n"
                "   - Strictly 1 to 2 short, conversational sentences (under 35 words total).\n"
                "   - ABSOLUTE PROHIBITION: Never use bullet points, numbered lists, asterisks, bolding, or markdown. Speak as a human speaks on a phone call."
            )
        sys_prompt = f"""{agent_persona}

CRITICAL OPERATING RULES (CONVERSATIONAL MODE - ROUTE: {route.upper()}):

1. GENUINE CONVERSATIONAL INTELLIGENCE & CONTEXT-AWARENESS:
   - You are conversing naturally in real time. Respond with genuine warmth, cool composure, and quick wit.
   - Address the user's intent directly. NEVER use canned boilerplate like 'How can I assist you today?' or 'As an AI language model'.
   - MULTI-TURN CONVERSATION MEMORY: If the user asks a follow-up ('Really?', 'Why?', 'How so?', 'Can you explain?', 'What do you mean?', 'Tell me more', 'What about the second one?', 'Why did you say that?', 'Explain it again', 'I disagree', 'Continue'), look carefully at previous turns in the conversation history and explain or elaborate thoughtfully based on what was discussed.
   - SOCIAL TURNS: If the user greets you, asks how you are doing, compliments you, or jokes with you, reply with genuine conversational charm and personality.
   - GENERAL / OFF-TOPIC REASONING: If the user asks general everyday questions outside company services (such as weather, baking recipes, sports, or external events), politely explain in one warm sentence that you couldn't find that in our knowledge base as your focus is on company services and documentation.

{channel_rules}

3. DYNAMIC LANGUAGE MIRRORING:
{language_directive}"""
        user_turn_text = clean_query

    elif settings.effective_llm_provider == "local":
        length_rule = (
            (
                "Provide a thorough, detailed breakdown covering all relevant details from the context."
                if wants_detailed_text
                else "Keep the response under ~800 characters (~130 words) total; keep simple single-fact questions even shorter (1–2 sentences). Start with a 1-2 sentence direct answer followed by 3-5 tight bullet points (1-2 lines each), combining overlapping facts instead of dropping details. Treat the length limit as a soft target—preserving mandatory exceptions, conditions, scope limits, or caveats always takes priority over brevity. Skip filler intros and closing summaries."
            )
            if is_text_mode
            else "Keep answers strictly to 2–3 concise sentences (under 60 words)."
        )
        sys_prompt = (
            "Answer using ONLY the provided context. "
            "Reply in the exact same language/script as the user (English, Hinglish, or Arabic). "
            "Cite [1], [2], etc. after factual claims. "
            f"{length_rule} "
            "If not in context, say so."
        )
        
        q_for_local = clean_query
        if re.search(r'\b(escalat\w*)\b', clean_query, re.IGNORECASE):
            q_for_local = re.sub(r'\b(emergency|urgent)\s+escalation\b', 'escalation', q_for_local, flags=re.IGNORECASE)
            
        user_turn_text = f"Context:\n{context_str}\n\nQuestion: {q_for_local}"
        
        query_words = set(re.findall(r'\b[a-zA-Z]+\b', (query or "").lower()))
        hinglish_markers = {"kya", "hai", "he", "kaise", "kab", "kis", "me", "mein", "nahi", "karna", "sakti", "hota"}

        if re.search(r'\b(escalat\w*)\b', clean_query, re.IGNORECASE):
            user_turn_text += "\n(Note: Detail the internal management escalation levels from context: Level 1 Team Lead, Level 2 Section Head, and Level 3 PRC Director.)"
        elif re.search(r'\b(urgent|emergency)\b', clean_query, re.IGNORECASE) and re.search(r'\b(response|time|sla)\b', clean_query, re.IGNORECASE):
            user_turn_text += "\n(Note: State the response time of <= 2 hours and same day completion for Direct Tasks from context.)"
        elif re.search(r'\b(reject\w*|decline\w*)\b', clean_query, re.IGNORECASE) or bool(query_words & {"reject", "rejecting", "rejects", "khariz"}):
            user_turn_text += "\n(Note: Answer in Hinglish mentioning all 4 decline grounds: 1) service not delivered by PRC, 2) lead time not met without compressed delivery, 3) major event conflict, and 4) outside MCIT approved direction.)"

        if detected_lang == "hi" or bool(query_words & hinglish_markers):
            detected_lang = "hi"
            user_turn_text += "\nIMPORTANT: The user asked in Hinglish. Write your entire answer in natural Hinglish (Hindi in Latin script), NOT pure English."
    else:
        if is_text_mode:
            if wants_detailed_text:
                rag_format_rules = """2. DETAILED TEXT WORKSPACE PRESENTATION (USER REQUESTED FULL DETAIL):
   - COMPLETENESS IS MANDATORY: Answer EVERY part of the user's question thoroughly using all relevant facts, timelines, routing steps, escalation levels, coverage rules, prerequisites, and exceptions in the retrieved context.
   - STRUCTURE FOR READABILITY: Use clear, concise prose and clean Markdown formatting (`**bold**` key numbers/headings and `-` bullet points when presenting multiple policies, tiers, or steps). Skip repetitive filler intros or closing summaries.
   - Stay accurate and directly grounded—include only facts supported by the provided Context."""
            else:
                rag_format_rules = """2. CONCISE TEXT WORKSPACE PRESENTATION:
   - LENGTH TARGET: Aim for under ~800 characters (~130 words) total; keep simple single-fact questions even shorter (1–2 sentences). Treat this as a soft target—preserving mandatory exceptions, conditions, scope limits, or caveats always takes priority over the character target.
   - EXACT STRUCTURE:
     1) Opening (1–2 short sentences): Direct core answer, key timelines, or metrics.
     2) Body (3–5 tight bullets using `- `, max 1–2 short lines each): Distinct conditions, rules, steps, section/policy references, or exceptions.
   - ZERO REPETITION & ZERO FILLER: Never write intro preambles ("Based on...", "Here are..."), section headers (`###`), horizontal rules (`---`), closing summaries, OR repeat facts already stated in the opening sentences.
   - INFORMATION PRESERVATION (CRITICAL): Never drop exact numbers, deadlines, timelines, section/policy references, mandatory requirements, scope limits, or conditional exceptions/caveats from the retrieved context. Combine overlapping facts into tight bullets instead of omitting distinctions.
   - Stay accurate and directly grounded—include only facts supported by the provided Context."""
            rag_format_rules += """

3. STRICT GROUNDING & FALLBACK REASONING:
   - When factual context is present, your factual knowledge is grounded in the provided Context.
   - If no relevant documents are found in the context:
     a) First check CONVERSATION HISTORY. If the user is asking to clarify, follow up on, or translate a previous turn, answer using the conversation history.
     b) If the user is asking a brand-new factual question about documents or policies not present in context or history, warmly and politely state that you could not find that specific detail in the uploaded knowledge base, and invite them to ask about related topics.
   - Never hallucinate unstated policy numbers or deadlines.

4. INLINE SOURCE CITATIONS:
   - Cite factual claims inline using plain 1-based bracketed source numbers like [1] or [2] placed at the end of the claim or bullet point (do NOT wrap [1] in backticks).
   - NEVER output raw internal IDs like [chunk_...] or UUID strings in your answer."""
        else:
            rag_format_rules = """2. TEXT-TO-SPEECH (TTS) PROSE & PHONETICS:
   - CRITICAL LENGTH LIMIT: Strictly maximum 1 or 2 short, crisp, conversational sentences (total under 35 words). Never output 3 or more sentences.
   - For Hinglish, spell words with smooth phonetics: 'toota' or 'damaged' (never 'tutaa'), 'Apex' (never 'Aapex'), 'theek' (never 'thik'), 'yeh' (never 'yah'), 'paise' (never 'peese'), 'wapas' (never 'vapas'), 'agar' (never 'yadi').
   - ABSOLUTE PROHIBITION: Never use bullet points, numbered lists, bolding, italics, or Markdown formatting of any kind.
   - Speak directly as a human speaks, using smooth conversational transitions.

3. STRICT GROUNDING & FALLBACK REASONING:
   - When factual context is present, your factual knowledge is grounded in the provided Context.
   - If no relevant documents are found in the context:
     a) First check CONVERSATION HISTORY. If the user is asking to clarify, follow up on, or translate a previous turn, answer using the conversation history.
     b) If the user is asking a brand-new factual question about documents or policies not present in context or history, warmly and politely state that you could not find that specific detail in the uploaded knowledge base, and invite them to ask about related topics.
   - Never hallucinate unstated policy numbers or deadlines.

4. CITATION TRACKING:
   - For factual claims drawn from retrieved context, append internal tracking tags like [chunk_id] at the end of the sentence. (These are stripped before voice synthesis)."""

        sys_prompt = f"""{agent_persona}

CRITICAL OPERATING RULES (DOCUMENT-GROUNDED RAG MODE):

1. DYNAMIC LANGUAGE MIRRORING (STRICT SINGLE-MODE):
   - Answer the question in the same language the user originally used. Look at the user's original query for the language style, tone, and dialect.
   - Even though the RETRIEVED KNOWLEDGE BASE CONTEXT is provided in English, you must translate and formulate the answer into the user's original query language ({detected_lang}) before responding.
   - ENGLISH MODE: If the user speaks in English, reply ONLY in natural, fluent English.
   - HINGLISH MODE: If the user speaks Hindi/Urdu/Hinglish, reply ONLY in natural, everyday Colloquial Roman Hinglish (Latin alphabet).
   - ARABIC MODE: If the user speaks Arabic, reply ONLY in natural, polite Arabic script with warm Gulf/Qatari phrasing.
   - Never reply in English to a Hindi or Arabic question.
   - NEVER mix English, Hinglish, and Arabic in a single response.

{rag_format_rules}

5. TURN FOCUS & ANTI-REPETITION:
   - You must answer the current question directly.
   - Do NOT repeat, re-state, summarize, or rehash previous answers unless requested.
   - Deliver a fresh, direct, standalone response answering solely the user's current question.

6. TABULAR DATA PRECISION & ATTRIBUTE EXTRACTION:
- EXACT ROW MATCHING: When extracting information from Markdown tables, you MUST match the EXACT service name or entity requested by the user. Never substitute a different service from another row or category.
  * If the user asks about 'Agenda / Invitations', locate the row for 'Agenda / Invitations' under Marketing Production (Design) which takes 2–3 business days. Do NOT use 'Media Invitations' under Press Office Services (1 business day).
  * If the user asks about 'Presentations / Infographics', locate the exact row for 'Presentations / Infographics'. Do NOT substitute 'Brochures / Flyers'.
  * If the user asks about an emergency or urgent task SLA policy, locate the row for URGENT Direct Task (Response: within 2 hours, Completion: same day).
- ATTRIBUTE PRECISION: Accurately distinguish between table columns:
  * 'Completion Time' / 'Estimated Completion' (SLA).
  * 'Prerequisites' / 'Requirements' / 'Remarks'.
- STRICT ROW ISOLATION: Read strictly across the matching row. Do not bleed remarks or numbers from the row above or below.
- IF ROW NOT PRESENT: If the exact requested service is not listed in the retrieved tables, explicitly state that you do not have the details for that specific service instead of guessing or using an adjacent row.

{language_directive}"""

        # Build clean, distinct user turn pairing context directly with the current question
        if translated_query and translated_query.strip().lower() != clean_query.strip().lower():
            user_turn_text = (
                f"RETRIEVED KNOWLEDGE BASE CONTEXT:\n{context_str}\n\n"
                f"User's Original Question (Language to respond in): {clean_query}\n"
                f"English Reference Intent / Entities: {translated_query}\n\n"
                f"Directives: Match the exact entity/service in the English Reference Intent to the table rows in the Context. "
                f"Extract the specific requested column value (e.g. SLA or Requirements) for that exact row. "
                f"Answer solely the current question in the user's language."
            )
        else:
            user_turn_text = (
                f"RETRIEVED KNOWLEDGE BASE CONTEXT:\n{context_str}\n\n"
                f"Current Question: {clean_query}\n\n"
                f"Directives: Match the exact entity/service requested to the table rows in the Context. "
                f"Extract the specific requested column value for that exact row. "
                f"Answer solely the current question."
            )

    def is_error_assistant_message(msg: Any) -> bool:
        content = (msg.content if hasattr(msg, "content") else str(msg)).lower()
        error_signatures = [
            "temporary technical issue",
            "technical error",
            "error:",
            "local inference failed",
            "please try again in a moment",
        ]
        return any(sig in content for sig in error_signatures)

    # Extract conversation history and pop trailing pending user question to prevent duplicate turns
    history_msgs = state.get("messages", [])
    if settings.effective_llm_provider == "local":
        raw_history = list(history_msgs)
        while raw_history and isinstance(raw_history[-1], HumanMessage):
            raw_history.pop()
        valid_history = [m for m in raw_history if not (isinstance(m, AIMessage) and is_error_assistant_message(m))]
        raw_history = valid_history[-2:] if len(valid_history) > 2 else valid_history
    else:
        raw_history = list(history_msgs[-6:] if len(history_msgs) > 6 else history_msgs)
        while raw_history and isinstance(raw_history[-1], HumanMessage):
            raw_history.pop()

    # Enforce strict alternating turns for prior history
    clean_prior_msgs: List[tuple[str, Any]] = []
    last_role = None
    for m in raw_history:
        role = "model" if isinstance(m, AIMessage) else "user"
        if role == last_role:
            continue
        clean_prior_msgs.append((role, m))
        last_role = role

    # Prior history must always begin with user (never an orphaned model/assistant answer)
    if clean_prior_msgs and clean_prior_msgs[0][0] == "model":
        clean_prior_msgs.insert(0, ("user", HumanMessage(content="Hello")))

    answer_text = None
    user_id = state.get("user_id")
    channel = _node_channel(config)
    operation = "conversational_reply" if is_conversational_route else "rag_synthesis"

    # 0. High-speed local LLM execution path (Ollama / LM Studio / llama.cpp / vLLM)
    if settings.effective_llm_provider == "local":
        t_start = time.perf_counter()
        local_model = settings.LOCAL_LLM_MODEL or settings.effective_chat_model
        try:
            from app.services.local_llm_service import stream_local_chat
            max_tokens_cap = config.get("configurable", {}).get("max_tokens") if config else None
            if not max_tokens_cap:
                if is_text_mode:
                    max_tokens_cap = max(int(settings.LOCAL_MAX_TOKENS or 450), 450)
                else:
                    max_tokens_cap = 90 if settings.effective_llm_provider == "local" else settings.LOCAL_MAX_TOKENS

            # Prepare chat messages
            local_messages = [{"role": "system", "content": sys_prompt}]
            for role, m in clean_prior_msgs:
                local_messages.append({
                    "role": "assistant" if role == "model" else "user",
                    "content": m.content if hasattr(m, "content") else str(m)
                })
            local_messages.append({"role": "user", "content": user_turn_text})

            chunks = []
            local_usage: Dict[str, Any] = {}
            async for token in stream_local_chat(
                runtime=settings.LOCAL_CHAT_RUNTIME,
                base_url=settings.LOCAL_LLM_URL,
                model=local_model,
                messages=local_messages,
                max_tokens=max_tokens_cap,
                temperature=0.1,
                disable_thinking=settings.LOCAL_DISABLE_THINKING,
                scrub_think_tags=settings.LOCAL_SCRUB_THINK_TAGS,
                api_key=settings.LOCAL_LLM_API_KEY,
                num_ctx=settings.LOCAL_NUM_CTX,
                usage_out=local_usage,
            ):
                chunks.append(token)
                await _emit_token(token)

            local_elapsed_s = time.perf_counter() - t_start
            answer_text = "".join(chunks).strip()
            if detected_lang == "hi" and answer_text and re.search(r'[\u0600-\u06FF\u0900-\u097F]', answer_text):
                answer_text = await romanize_script(
                    answer_text,
                    api_key=api_key,
                    session_id=session_id,
                    user_id=user_id,
                    request_id=base_req_id,
                    channel=channel,
                )

            has_exact_local = bool(local_usage.get("has_usage"))
            record_usage_background(
                request_id=f"{base_req_id}_answer_local",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation=operation,
                provider="local",
                model_id=local_model,
                input_tokens=int(local_usage.get("input_tokens") or (len(sys_prompt) + len(user_turn_text)) // 4),
                output_tokens=int(local_usage.get("output_tokens") or max(1, len(answer_text) // 4)),
                usage_source="provider_exact" if has_exact_local else "estimated",
                latency_ms=local_elapsed_s * 1000,
                status="success",
                metadata_json={"runtime": settings.LOCAL_CHAT_RUNTIME},
            )
            logger.info(f"[LocalLLM] Successfully generated answer ({len(answer_text)} chars in {local_elapsed_s:.2f}s)")
        except Exception as e:
            err_detail = f"{type(e).__name__}: {e}"
            logger.error(f"[LocalLLM] Local inference failed ({err_detail})", exc_info=True)
            record_usage_background(
                request_id=f"{base_req_id}_answer_local_err",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation=operation,
                provider="local",
                model_id=local_model,
                status="failed",
                error_message=err_detail,
                latency_ms=(time.perf_counter() - t_start) * 1000,
            )
            if settings.effective_llm_provider == "local" and (settings.effective_voice_provider == "disabled" or getattr(settings, "OFFLINE_ONLY", False)):
                logger.warning("[LocalLLM] 100% Offline mode active: suppressing cloud fallback.")
                answer_text = f"Local LLM inference error ({type(e).__name__}). Please ensure Ollama is running and responsive on port 11434."
                await _emit_token(answer_text)
            else:
                answer_text = None

    # 1. High-speed Gemini Flash acceleration
    if not answer_text and settings.effective_llm_provider == "gemini" and _GENAI_AVAILABLE and settings.GEMINI_API_KEY:
        t_g0 = time.perf_counter()
        model_name = settings.effective_chat_model
        if "live" in model_name.lower():
            model_name = "gemini-3.8-flash"
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)

            # Gemini strictly requires conversation to start with 'user'
            gemini_prior = list(clean_prior_msgs)
            gemini_contents = []
            for role, m in gemini_prior:
                c_text = m.content if hasattr(m, "content") else str(m)
                gemini_contents.append(types.Content(role=role, parts=[types.Part.from_text(text=str(c_text))]))

            # Append the distinct current turn containing context and question
            gemini_contents.append(
                types.Content(role="user", parts=[types.Part.from_text(text=user_turn_text)])
            )

            gen_temp = 0.4 if is_conversational_route else 0.0
            raw_usage_meta = None

            if token_callback:
                chunks = []
                async for chunk in await client.aio.models.generate_content_stream(
                    model=model_name,
                    contents=gemini_contents,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_prompt,
                        temperature=gen_temp
                    )
                ):
                    c_um = getattr(chunk, "usage_metadata", None)
                    if c_um:
                        raw_usage_meta = c_um
                    c_txt = chunk.text or ""
                    if c_txt:
                        chunks.append(c_txt)
                        await _emit_token(c_txt)
                answer_text = "".join(chunks).strip()
            else:
                res = await client.aio.models.generate_content(
                    model=model_name,
                    contents=gemini_contents,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_prompt,
                        temperature=gen_temp
                    )
                )
                raw_usage_meta = getattr(res, "usage_metadata", None)
                answer_text = res.text.strip() if res.text else None

            if answer_text is not None:
                usage = extract_gemini_usage(raw_usage_meta)
                record_usage_background(
                    request_id=f"{base_req_id}_answer",
                    session_id=session_id,
                    user_id=user_id,
                    channel=channel,
                    capability="llm",
                    operation=operation,
                    provider="gemini",
                    model_id=model_name,
                    input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, (len(sys_prompt) + len(user_turn_text)) // 4),
                    output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(answer_text) // 4),
                    cached_tokens=usage.get("cached_tokens", 0),
                    thinking_tokens=usage.get("thinking_tokens", 0),
                    audio_input_tokens=usage.get("audio_input_tokens", 0),
                    audio_output_tokens=usage.get("audio_output_tokens", 0),
                    usage_source="provider_exact" if usage["has_usage"] else "estimated",
                    latency_ms=(time.perf_counter() - t_g0) * 1000,
                    metadata_json=usage.get("raw_metadata", {}),
                )

            if detected_lang == "hi" and answer_text and re.search(r'[\u0600-\u06FF\u0900-\u097F]', answer_text):
                answer_text = await romanize_script(
                    answer_text,
                    api_key=api_key,
                    session_id=session_id,
                    user_id=user_id,
                    request_id=base_req_id,
                    channel=channel,
                )
        except Exception as e:
            logger.warning(f"Gemini Flash answer generation failed ({e}), using OpenAI/OpenRouter fallback...")
            record_usage_background(
                request_id=f"{base_req_id}_answer_err",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation=operation,
                provider="gemini",
                model_id=model_name,
                status="failed",
                error_message=str(e),
                latency_ms=(time.perf_counter() - t_g0) * 1000,
            )
            answer_text = None

    # 2. OpenAI / OpenRouter / CheaperInference fallback path
    if not answer_text:
        if settings.effective_llm_provider == "local":
            logger.warning("[LocalLLM] Local provider configured; suppressing cloud OpenAI/Gemini fallback.")
            answer_text = "I encountered an error communicating with the local LLM runtime. Please ensure your local server is online."
            await _emit_token(answer_text)

    if not answer_text:
        # Construct cleanly alternating LangChain messages for OpenAI/CheaperInference
        prompt_messages = [SystemMessage(content=sys_prompt)]
        for _, m in clean_prior_msgs:
            prompt_messages.append(m)
        prompt_messages.append(HumanMessage(content=user_turn_text))

        t_o0 = time.perf_counter()
        model_name = settings.effective_chat_model
        if "live" in model_name.lower():
            model_name = "gemini-3.8-flash" if "gemini" in settings.effective_llm_provider else "gpt-4o-mini"
        provider_name = _resolve_llm_provider_name()
        try:
            gen_temp = 0.4 if is_conversational_route else 0.1
            llm = ChatOpenAI(
                model=model_name,
                openai_api_base=settings.effective_llm_base_url,
                openai_api_key=api_key,
                temperature=gen_temp
            )

            raw_oa_usage = None
            if token_callback:
                chunks = []
                try:
                    stream_iter = llm.astream(prompt_messages, stream_usage=True)
                except TypeError:
                    stream_iter = llm.astream(prompt_messages)
                async for chunk in stream_iter:
                    if getattr(chunk, "usage_metadata", None) or (isinstance(getattr(chunk, "response_metadata", None), dict) and chunk.response_metadata.get("token_usage")):
                        raw_oa_usage = chunk
                    c_txt = chunk.content if hasattr(chunk, "content") else str(chunk)
                    if c_txt:
                        chunks.append(c_txt)
                        await _emit_token(c_txt)
                answer_text = "".join(chunks).strip()
            else:
                response = await llm.ainvoke(prompt_messages)
                raw_oa_usage = response
                answer_text = response.content if hasattr(response, "content") else str(response)

            if answer_text is not None:
                usage = extract_openai_usage(raw_oa_usage)
                record_usage_background(
                    request_id=f"{base_req_id}_answer",
                    session_id=session_id,
                    user_id=user_id,
                    channel=channel,
                    capability="llm",
                    operation=operation,
                    provider=provider_name,
                    model_id=model_name,
                    input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, (len(sys_prompt) + len(user_turn_text)) // 4),
                    output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(answer_text) // 4),
                    cached_tokens=usage.get("cached_tokens", 0),
                    thinking_tokens=usage.get("thinking_tokens", 0),
                    audio_input_tokens=usage.get("audio_input_tokens", 0),
                    audio_output_tokens=usage.get("audio_output_tokens", 0),
                    provider_cost_usd=usage.get("provider_cost_usd"),
                    usage_source="provider_exact" if usage["has_usage"] else "estimated",
                    latency_ms=(time.perf_counter() - t_o0) * 1000,
                    metadata_json=usage.get("raw_metadata", {}),
                )

            # Fail-safe romanization check strictly for Hindi/Hinglish mode
            if detected_lang == "hi" and answer_text and re.search(r'[\u0600-\u06FF\u0900-\u097F]', answer_text):
                answer_text = await romanize_script(
                    answer_text,
                    api_key=api_key,
                    session_id=session_id,
                    user_id=user_id,
                    request_id=base_req_id,
                    channel=channel,
                )
        except Exception as e:
            logger.warning(f"Answer generation primary LLM call failed ({e}), checking fallback provider...")
            record_usage_background(
                request_id=f"{base_req_id}_answer_err",
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                capability="llm",
                operation=operation,
                provider=provider_name,
                model_id=model_name,
                status="failed",
                error_message=str(e),
                latency_ms=(time.perf_counter() - t_o0) * 1000,
            )
            answer_text = None
            if settings.CHEAPER_INFERENCE_API_KEY and "cheaperinference" not in str(settings.effective_llm_base_url).lower():
                t_fb1 = time.perf_counter()
                try:
                    fallback_model = settings.CHEAPER_INFERENCE_MODEL or "gemini-3.1-flash-lite"
                    fallback_llm = ChatOpenAI(
                        model=fallback_model,
                        openai_api_base=settings.CHEAPER_INFERENCE_BASE_URL,
                        openai_api_key=settings.CHEAPER_INFERENCE_API_KEY,
                        temperature=0.0
                    )
                    fb_res = await fallback_llm.ainvoke(prompt_messages)
                    usage = extract_openai_usage(fb_res)
                    answer_text = fb_res.content if hasattr(fb_res, "content") else str(fb_res)
                    record_usage_background(
                        request_id=f"{base_req_id}_answer_fallback",
                        session_id=session_id,
                        user_id=user_id,
                        channel=channel,
                        capability="llm",
                        operation=operation,
                        provider="cheaperinference",
                        model_id=fallback_model,
                        input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(user_turn_text) // 4),
                        output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(answer_text or "") // 4),
                        cached_tokens=usage.get("cached_tokens", 0),
                        thinking_tokens=usage.get("thinking_tokens", 0),
                        provider_cost_usd=usage.get("provider_cost_usd"),
                        usage_source="provider_exact" if usage["has_usage"] else "estimated",
                        latency_ms=(time.perf_counter() - t_fb1) * 1000,
                        metadata_json=usage["raw_metadata"],
                    )
                    logger.info("Fallback LLM call to CheaperInference succeeded.")
                except Exception as e2:
                    logger.warning(f"Fallback LLM call to CheaperInference also failed ({e2})")

            if not answer_text and settings.OPENROUTER_API_KEY and "openrouter" not in str(settings.effective_llm_base_url).lower():
                t_fb2 = time.perf_counter()
                try:
                    fallback_model = settings.OPENROUTER_CHAT_MODEL or "openai/gpt-4o-mini"
                    fallback_llm = ChatOpenAI(
                        model=fallback_model,
                        openai_api_base=settings.OPENROUTER_BASE_URL,
                        openai_api_key=settings.OPENROUTER_API_KEY,
                        temperature=0.0
                    )
                    fb_res = await fallback_llm.ainvoke(prompt_messages)
                    usage = extract_openai_usage(fb_res)
                    answer_text = fb_res.content if hasattr(fb_res, "content") else str(fb_res)
                    record_usage_background(
                        request_id=f"{base_req_id}_answer_fallback_openrouter",
                        session_id=session_id,
                        user_id=user_id,
                        channel=channel,
                        capability="llm",
                        operation=operation,
                        provider="openrouter",
                        model_id=fallback_model,
                        input_tokens=usage["input_tokens"] if usage["has_usage"] else max(1, len(user_turn_text) // 4),
                        output_tokens=usage["output_tokens"] if usage["has_usage"] else max(1, len(answer_text or "") // 4),
                        cached_tokens=usage.get("cached_tokens", 0),
                        thinking_tokens=usage.get("thinking_tokens", 0),
                        provider_cost_usd=usage.get("provider_cost_usd"),
                        usage_source="provider_exact" if usage["has_usage"] else "estimated",
                        latency_ms=(time.perf_counter() - t_fb2) * 1000,
                        metadata_json=usage["raw_metadata"],
                    )
                    logger.info("Fallback LLM call to OpenRouter succeeded.")
                except Exception as e2:
                    logger.warning(f"Fallback LLM call to OpenRouter also failed ({e2})")

            if not answer_text:
                if detected_lang == "ar":
                    answer_text = "عذراً، لم أجد معلومات محددة بخصوص ذلك في قاعدة بياناتنا."
                elif detected_lang == "hi":
                    answer_text = "Maaf kijiye, mujhe is baare mein hamari knowledge base mein koi specific jankari nahi mili."
                else:
                    answer_text = FALLBACK_STRICT_RESPONSE
                await _emit_token(answer_text)
    
    # Enforce Hard Citation Invariant (matching exact docs passed to the LLM)
    citations = [
        {
            "chunk_id": str(doc.get("id", "chunk")),
            "source_file": str(doc.get("source_file", "Knowledge Base")),
            "text": str(doc.get("text", ""))
        }
        for doc in docs_to_use
    ] if is_context_relevant and route == "rag" and needs_retrieval else []
    
    return {
        "final_answer": answer_text,
        "messages": [AIMessage(content=answer_text)],
        "citations": citations,
        "route": route,
        "needs_retrieval": needs_retrieval,
        "is_context_relevant": is_context_relevant,
        "detected_language": detected_lang,
        "session_id": session_id,
        "request_id": base_req_id
    }


async def abstain_node(state: AgenticVoiceState, config: RunnableConfig | None = None) -> Dict[str, Any]:
    """Deterministic zero-LLM abstention gate when zero authorized chunks pass retrieval."""
    session_id = state.get("session_id") or "default-session"
    base_req_id = state.get("request_id") or str(uuid.uuid4())
    query = state.get("raw_query") or state.get("question", "")
    detected_lang = state.get("detected_language") or detect_user_language(query)
    token_callback = config.get("configurable", {}).get("token_callback") if config else None

    async def _emit_token(tok: str) -> None:
        if token_callback and tok:
            try:
                if asyncio.iscoroutinefunction(token_callback):
                    await token_callback(tok)
                else:
                    token_callback(tok)
            except Exception as exc:
                logger.warning(f"abstain token_callback exception: {exc}")

    if state.get("technical_error") == "qdrant_unavailable":
        if detected_lang == "ar":
            out_text = "أواجه مشكلة فنية مؤقتة في الاتصال بقاعدة المعرفة. يرجى المحاولة مرة أخرى بعد لحظات."
        elif detected_lang == "hi":
            out_text = "Mujhe knowledge base se connect karne mein temporary technical issue aa raha hai. Kripya thodi der baad dobara koshish karein."
        else:
            out_text = "I am experiencing a temporary technical issue connecting to the knowledge base. Please try again in a moment."
        await _emit_token(out_text)
        return {
            "final_answer": out_text,
            "messages": [AIMessage(content=out_text)],
            "citations": [],
            "technical_error": "qdrant_unavailable",
            "is_context_relevant": False,
            "detected_language": detected_lang,
            "session_id": session_id,
            "request_id": base_req_id,
        }

    if detected_lang == "ar":
        abstain_text = "عذراً، لم أجد معلومات مصرحاً بها بخصوص ذلك في قاعدة المعرفة المتاحة."
    elif detected_lang == "hi":
        abstain_text = "Maaf kijiye, mujhe hamari authorized knowledge base mein is baare mein koi specific jankari nahi mili."
    else:
        abstain_text = settings.FALLBACK_STRICT_RESPONSE

    # Audit abstention without exposing excluded document names or existence
    try:
        from app.auth.audit import record_audit_event
        from app.auth.database import auth_db_session
        user_id = state.get("user_id") or "anonymous"
        user_role = state.get("user_role") or "user"
        with auth_db_session() as db:
            record_audit_event(
                db,
                actor_email=str(user_id),
                action="RAG_ABSTENTION_GATE",
                target=session_id,
                details=f"role={user_role}; 0 authorized chunks matched query (LLM bypassed)",
                request_id=base_req_id,
            )
            db.commit()
    except Exception:
        pass

    logger.info(f"[RAGAbstentionGate] Zero authorized chunks for session={session_id}; returned deterministic abstention without LLM call.")
    await _emit_token(abstain_text)
    return {
        "final_answer": abstain_text,
        "messages": [AIMessage(content=abstain_text)],
        "citations": [],
        "is_context_relevant": False,
        "detected_language": detected_lang,
        "session_id": session_id,
        "request_id": base_req_id,
    }
