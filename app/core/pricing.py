import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger("pricing")

ACTIVE_PRICING_VERSION = "2026-03-v1"

# Official & standard provider pricing rates (all rates normalized in USD)
PRICING_CATALOG: Dict[str, Dict[str, Any]] = {
    "2026-03-v1": {
        # Google Gemini Models (per 1,000,000 tokens)
        "gemini-3.1-flash-lite": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "cached_input_per_million": 0.01875,
            "audio_input_per_million": 2.00,
            "audio_output_per_million": 8.00,
        },
        "gemini-2.0-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.10,
            "text_output_per_million": 0.40,
            "cached_input_per_million": 0.025,
            "audio_input_per_million": 2.00,
            "audio_output_per_million": 8.00,
        },
        "gemini-1.5-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "cached_input_per_million": 0.01875,
            "audio_input_per_million": 2.00,
            "audio_output_per_million": 8.00,
        },
        "gemini-3.5-transcribe-live": {
            "provider": "gemini",
            "service_type": "stt",
            "audio_input_per_million": 2.00,
            "audio_seconds_per_minute": 0.006,  # Fallback if audio tokens not reported
        },
        "gemini-3.8-flash-lite-tts": {
            "provider": "gemini",
            "service_type": "tts",
            "text_input_per_million": 0.075,
            "audio_output_per_million": 8.00,
            "audio_seconds_per_minute": 0.015,  # Fallback if audio tokens not reported
        },
        # OpenAI Models
        "gpt-4o-mini": {
            "provider": "openai",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.075,
        },
        "whisper-1": {
            "provider": "openai",
            "service_type": "stt",
            "cost_per_second": 0.0001,  # $0.006 per minute
        },
        "tts-1": {
            "provider": "openai",
            "service_type": "tts",
            "cost_per_1k_chars": 0.015,
        },
        # CheaperInference / DeepSeek Models
        "deepseek-v4-flash-0731": {
            "provider": "cheaper-inference",
            "service_type": "llm",
            "text_input_per_million": 0.14,
            "text_output_per_million": 0.28,
        },
        "deepseek-chat": {
            "provider": "deepseek",
            "service_type": "llm",
            "text_input_per_million": 0.14,
            "text_output_per_million": 0.28,
        },
        # Local Models (100% offline, free)
        "bge-small-en-v1.5": {
            "provider": "fastembed",
            "service_type": "embedding",
            "text_input_per_million": 0.0,
        },
        "Splade_PP_en_v1": {
            "provider": "fastembed",
            "service_type": "embedding",
            "text_input_per_million": 0.0,
        },
        "bge-reranker-base": {
            "provider": "fastembed",
            "service_type": "rerank",
            "text_input_per_million": 0.0,
        },
        "silero-vad": {
            "provider": "silero",
            "service_type": "vad",
            "cost_per_second": 0.0,
        },
    }
}


def get_model_pricing(
    model_id: str,
    pricing_version: str = ACTIVE_PRICING_VERSION
) -> Optional[Dict[str, Any]]:
    catalog = PRICING_CATALOG.get(pricing_version, PRICING_CATALOG[ACTIVE_PRICING_VERSION])
    if model_id in catalog:
        return catalog[model_id]
    
    # Fuzzy match / normalized prefix lookup (e.g. 'gemini-3.1-flash-lite-001' -> 'gemini-3.1-flash-lite')
    for key, val in catalog.items():
        if key in model_id.lower():
            return val
    return None


def calculate_cost(
    model_id: str,
    service_type: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    audio_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    audio_duration_seconds: float = 0.0,
    character_count: int = 0,
    pricing_version: str = ACTIVE_PRICING_VERSION
) -> Tuple[float, bool]:
    """Calculates the estimated cost for a given request.
    
    Returns:
        (cost_usd, is_estimated): Tuple where cost_usd is the calculated cost,
        and is_estimated is True ONLY if secondary duration/char fallback rates were used
        instead of exact provider reported tokens.
    """
    rates = get_model_pricing(model_id, pricing_version)
    if not rates:
        return 0.0, False

    cost = 0.0
    is_estimated = False

    # 1. Text token costs
    if input_tokens > 0 and "text_input_per_million" in rates:
        cost += (input_tokens / 1_000_000.0) * rates["text_input_per_million"]

    if output_tokens > 0 and "text_output_per_million" in rates:
        cost += (output_tokens / 1_000_000.0) * rates["text_output_per_million"]

    if cached_tokens > 0 and "cached_input_per_million" in rates:
        cost += (cached_tokens / 1_000_000.0) * rates["cached_input_per_million"]

    # 2. Audio token costs (Gemini Live / multimodal)
    if audio_input_tokens > 0 and "audio_input_per_million" in rates:
        cost += (audio_input_tokens / 1_000_000.0) * rates["audio_input_per_million"]

    if audio_output_tokens > 0 and "audio_output_per_million" in rates:
        cost += (audio_output_tokens / 1_000_000.0) * rates["audio_output_per_million"]

    # 3. Time/duration based costs (Whisper STT or duration fallback)
    if audio_duration_seconds > 0.0:
        if "cost_per_second" in rates:
            cost += audio_duration_seconds * rates["cost_per_second"]
        elif (audio_input_tokens == 0 and audio_output_tokens == 0):
            if service_type == "stt" and "audio_seconds_per_minute" in rates:
                cost += (audio_duration_seconds / 60.0) * rates["audio_seconds_per_minute"]
                is_estimated = True
            elif service_type == "tts" and "audio_seconds_per_minute" in rates:
                cost += (audio_duration_seconds / 60.0) * rates["audio_seconds_per_minute"]
                is_estimated = True

    # 4. Character-based costs (ElevenLabs or OpenAI TTS)
    if character_count > 0 and "cost_per_1k_chars" in rates:
        cost += (character_count / 1000.0) * rates["cost_per_1k_chars"]

    return round(cost, 8), is_estimated


def extract_gemini_usage(usage_metadata: Any) -> Dict[str, Any]:
    """Extracts exact token metrics from Google Gemini's response or usage_metadata object/dict.
    
    Includes prompt_token_count, candidates_token_count, cached_content_token_count,
    and modality-specific details (audio tokens in prompt_tokens_details and candidates_tokens_details).
    """
    if not usage_metadata:
        return {
            "has_usage": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_tokens": 0,
            "audio_input_tokens": 0,
            "audio_output_tokens": 0,
            "raw_metadata": {}
        }

    # Automatically extract usage_metadata if full GenerateContentResponse or dict with usage_metadata was passed
    meta = getattr(usage_metadata, "usage_metadata", usage_metadata)
    if isinstance(meta, dict) and "usage_metadata" in meta:
        meta = meta["usage_metadata"]

    # Handle object or dict
    if isinstance(meta, dict):
        p_tokens = meta.get("prompt_token_count") or 0
        c_tokens = meta.get("candidates_token_count") or 0
        cached = meta.get("cached_content_token_count") or 0
        p_details = meta.get("prompt_tokens_details") or []
        c_details = meta.get("candidates_tokens_details") or []
        raw_dict = meta
    else:
        p_tokens = getattr(meta, "prompt_token_count", 0) or 0
        c_tokens = getattr(meta, "candidates_token_count", 0) or 0
        cached = getattr(meta, "cached_content_token_count", 0) or 0
        p_details = getattr(meta, "prompt_tokens_details", []) or []
        c_details = getattr(meta, "candidates_tokens_details", []) or []
        # Attempt to convert to dict for storage
        raw_dict = {}
        for attr in ("prompt_token_count", "candidates_token_count", "total_token_count", "cached_content_token_count"):
            if hasattr(meta, attr):
                raw_dict[attr] = getattr(meta, attr)

    audio_in = 0
    if p_details:
        for d in p_details:
            mod = getattr(d, "modality", None) or (d.get("modality") if isinstance(d, dict) else None)
            count = getattr(d, "token_count", 0) or (d.get("token_count", 0) if isinstance(d, dict) else 0)
            if str(mod).upper() == "AUDIO":
                audio_in += count

    audio_out = 0
    if c_details:
        for d in c_details:
            mod = getattr(d, "modality", None) or (d.get("modality") if isinstance(d, dict) else None)
            count = getattr(d, "token_count", 0) or (d.get("token_count", 0) if isinstance(d, dict) else 0)
            if str(mod).upper() == "AUDIO":
                audio_out += count

    # Non-audio text tokens
    text_in = max(0, p_tokens - audio_in)
    text_out = max(0, c_tokens - audio_out)

    return {
        "has_usage": True,
        "input_tokens": text_in,
        "output_tokens": text_out,
        "cached_tokens": cached,
        "audio_input_tokens": audio_in,
        "audio_output_tokens": audio_out,
        "raw_metadata": raw_dict
    }


def extract_openai_usage(usage_metadata: Any) -> Dict[str, Any]:
    """Extracts exact token metrics from OpenAI / LangChain response, AIMessage, usage_metadata object or dict."""
    if not usage_metadata:
        return {
            "has_usage": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_tokens": 0,
            "audio_input_tokens": 0,
            "audio_output_tokens": 0,
            "raw_metadata": {}
        }

    # Automatically extract usage from LangChain AIMessage or response object
    meta = (
        getattr(usage_metadata, "usage_metadata", None)
        or getattr(usage_metadata, "response_metadata", {}).get("token_usage")
        or getattr(usage_metadata, "usage", None)
        or usage_metadata
    )

    if isinstance(meta, dict):
        in_t = meta.get("input_tokens") or meta.get("prompt_tokens") or 0
        out_t = meta.get("output_tokens") or meta.get("completion_tokens") or 0
        input_details = meta.get("input_token_details") or {}
        cached = input_details.get("cached_tokens") or 0 if isinstance(input_details, dict) else 0
        audio_in = input_details.get("audio") or 0 if isinstance(input_details, dict) else 0
        output_details = meta.get("output_token_details") or {}
        audio_out = output_details.get("audio") or 0 if isinstance(output_details, dict) else 0
        raw_dict = meta
    else:
        in_t = getattr(meta, "input_tokens", 0) or getattr(meta, "prompt_tokens", 0) or 0
        out_t = getattr(meta, "output_tokens", 0) or getattr(meta, "completion_tokens", 0) or 0
        cached = getattr(meta, "cached_tokens", 0) or 0
        audio_in = getattr(meta, "audio_input_tokens", 0) or 0
        audio_out = getattr(meta, "audio_output_tokens", 0) or 0
        raw_dict = {"input_tokens": in_t, "output_tokens": out_t}

    return {
        "has_usage": True,
        "input_tokens": in_t,
        "output_tokens": out_t,
        "cached_tokens": cached,
        "audio_input_tokens": audio_in,
        "audio_output_tokens": audio_out,
        "raw_metadata": raw_dict
    }

