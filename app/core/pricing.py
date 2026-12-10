"""Centralized, modality-aware pricing & usage-extraction engine for VoiceRag."""

import logging
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("pricing")

ACTIVE_PRICING_VERSION = "2026-04-v2"

# Normalized USD rates per 1M tokens / 1M chars / audio minute.
# Keys are checked exact-first, then longest-substring match so specific variants
# (e.g. 'gemini-3.8-flash-lite-tts') never collide with shorter base names.
PRICING_CATALOG: Dict[str, Dict[str, Any]] = {
    "2026-04-v2": {
        # Google Gemini & Gemma 4 Text LLMs (per 1M tokens)
        "gemma-4-26b-a4b-it": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.10,
            "text_output_per_million": 0.30,
            "thinking_per_million": 0.30,
        },
        "gemma-4-31b-it": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.12,
            "text_output_per_million": 0.36,
            "thinking_per_million": 0.36,
        },
        "gemma-3-27b-it": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.10,
            "text_output_per_million": 0.30,
        },
        "gemma-3-12b-it": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.05,
            "text_output_per_million": 0.15,
        },
        "gemma-3-4b-it": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.02,
            "text_output_per_million": 0.06,
        },
        "gemini-3.8-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
            "thinking_per_million": 0.60,
            "audio_input_per_million": 2.00,
            "audio_output_per_million": 8.00,
        },
        "gemini-3.7-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
            "thinking_per_million": 0.60,
        },
        "gemini-3.6-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
            "thinking_per_million": 0.60,
        },
        "gemini-3.5-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
            "thinking_per_million": 0.60,
        },
        "gemini-3.5-flash-lite": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "cached_input_per_million": 0.01875,
        },
        "gemini-3.1-flash-lite": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "cached_input_per_million": 0.01875,
            "thinking_per_million": 0.30,
            "audio_input_per_million": 2.00,
            "audio_output_per_million": 8.00,
        },
        "gemini-3-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
        },
        "gemini-3.1-pro-preview": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 1.25,
            "text_output_per_million": 5.00,
            "cached_input_per_million": 0.3125,
            "thinking_per_million": 5.00,
        },
        "gemini-2.5-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.0375,
            "thinking_per_million": 0.60,
        },
        "gemini-2.5-flash-lite": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "cached_input_per_million": 0.01875,
        },
        "gemini-2.5-pro": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 1.25,
            "text_output_per_million": 10.00,
            "cached_input_per_million": 0.3125,
            "thinking_per_million": 10.00,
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
        # Gemini Multimodal Live WebSocket (BidiGenerateContent)
        "gemini-3.8-live": {
            "provider": "gemini",
            "service_type": "live_model",
            "text_input_per_million": 0.35,
            "text_output_per_million": 1.50,
            "cached_input_per_million": 0.0875,
            "thinking_per_million": 1.50,
            "audio_input_per_million": 2.10,
            "audio_output_per_million": 8.50,
        },
        "gemini-3.8-live-extended-thinking": {
            "provider": "gemini",
            "service_type": "live_model",
            "text_input_per_million": 0.35,
            "text_output_per_million": 1.50,
            "cached_input_per_million": 0.0875,
            "thinking_per_million": 1.50,
            "audio_input_per_million": 2.10,
            "audio_output_per_million": 8.50,
        },
        # Gemini 4 / Omni catalog preview tiers (honestly flagged estimated until finalized GA card)
        "gemini-4-argon": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "is_estimated": True,
        },
        "gemini-4-carbon": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.30,
            "text_output_per_million": 2.50,
            "is_estimated": True,
        },
        "gemini-4-hydrogen": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.075,
            "text_output_per_million": 0.30,
            "is_estimated": True,
        },
        "gemini-4-neon": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.50,
            "text_output_per_million": 2.00,
            "is_estimated": True,
        },
        "gemini-omni-1.2-flash": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.30,
            "text_output_per_million": 2.50,
            "is_estimated": True,
        },
        "gemini-omni-flash-preview": {
            "provider": "gemini",
            "service_type": "llm",
            "text_input_per_million": 0.30,
            "text_output_per_million": 2.50,
            "is_estimated": True,
        },
        # Gemini STT / TTS / Embeddings
        "gemini-3.5-transcribe-live": {
            "provider": "gemini",
            "service_type": "stt",
            "audio_input_per_million": 2.00,
            "audio_seconds_per_minute": 0.006,
        },
        "gemini-3.8-flash-lite-tts": {
            "provider": "gemini",
            "service_type": "tts",
            "text_input_per_million": 0.075,
            "audio_output_per_million": 8.00,
            "audio_seconds_per_minute": 0.015,
        },
        "gemini-3.8-flash-tts": {
            "provider": "gemini",
            "service_type": "tts",
            "text_input_per_million": 0.15,
            "audio_output_per_million": 10.00,
            "audio_seconds_per_minute": 0.018,
        },
        "gemini-2.5-flash-preview-tts": {
            "provider": "gemini",
            "service_type": "tts",
            "text_input_per_million": 0.50,
            "audio_output_per_million": 10.00,
            "audio_seconds_per_minute": 0.018,
        },
        "gemini-2.5-pro-preview-tts": {
            "provider": "gemini",
            "service_type": "tts",
            "text_input_per_million": 1.00,
            "audio_output_per_million": 20.00,
            "audio_seconds_per_minute": 0.036,
        },
        "text-embedding-004": {
            "provider": "gemini",
            "service_type": "embedding",
            "text_input_per_million": 0.02,
        },
        # OpenAI
        "gpt-4o-mini": {
            "provider": "openai",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.075,
        },
        "gpt-4o": {
            "provider": "openai",
            "service_type": "llm",
            "text_input_per_million": 2.50,
            "text_output_per_million": 10.00,
            "cached_input_per_million": 1.25,
        },
        "gpt-4-turbo": {
            "provider": "openai",
            "service_type": "llm",
            "text_input_per_million": 10.00,
            "text_output_per_million": 30.00,
        },
        # OpenAI Realtime Live API (GA gpt-realtime-2.1 family)
        "gpt-realtime-2.1": {
            "provider": "openai",
            "service_type": "live_model",
            "text_input_per_million": 4.00,
            "text_output_per_million": 24.00,
            "cached_input_per_million": 0.40,
            "audio_input_per_million": 32.00,
            "audio_output_per_million": 64.00,
            "cached_audio_input_per_million": 3.20,
        },
        "gpt-realtime-2.1-mini": {
            "provider": "openai",
            "service_type": "live_model",
            "text_input_per_million": 0.60,
            "text_output_per_million": 2.40,
            "cached_input_per_million": 0.06,
            "audio_input_per_million": 10.00,
            "audio_output_per_million": 20.00,
            "cached_audio_input_per_million": 1.00,
        },
        "whisper-1": {
            "provider": "openai",
            "service_type": "stt",
            "cost_per_second": 0.0001,  # $0.006 / minute
        },
        "gpt-4o-mini-transcribe": {
            "provider": "openai",
            "service_type": "stt",
            "audio_seconds_per_minute": 0.003,
        },
        "tts-1": {
            "provider": "openai",
            "service_type": "tts",
            "chars_per_million": 15.00,
        },
        "tts-1-hd": {
            "provider": "openai",
            "service_type": "tts",
            "chars_per_million": 30.00,
        },
        "gpt-4o-mini-tts": {
            "provider": "openai",
            "service_type": "tts",
            "chars_per_million": 15.00,
        },
        "text-embedding-3-small": {
            "provider": "openai",
            "service_type": "embedding",
            "text_input_per_million": 0.02,
        },
        "text-embedding-3-large": {
            "provider": "openai",
            "service_type": "embedding",
            "text_input_per_million": 0.13,
        },
        "text-embedding-ada-002": {
            "provider": "openai",
            "service_type": "embedding",
            "text_input_per_million": 0.10,
        },
        # OpenRouter & ElevenLabs
        "meta-llama/llama-3.1-8b-instruct": {
            "provider": "openrouter",
            "service_type": "llm",
            "text_input_per_million": 0.055,
            "text_output_per_million": 0.055,
        },
        "openai/gpt-4o-mini": {
            "provider": "openrouter",
            "service_type": "llm",
            "text_input_per_million": 0.15,
            "text_output_per_million": 0.60,
            "cached_input_per_million": 0.075,
        },
        "anthropic/claude-3.5-haiku": {
            "provider": "openrouter",
            "service_type": "llm",
            "text_input_per_million": 0.80,
            "text_output_per_million": 4.00,
        },
        "openai/whisper-large-v3-turbo": {
            "provider": "openrouter",
            "service_type": "stt",
            "audio_seconds_per_minute": 0.002,
        },
        "openai/gpt-4o-mini-transcribe": {
            "provider": "openrouter",
            "service_type": "stt",
            "audio_seconds_per_minute": 0.003,
        },
        "openai/tts-1": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 15.00,
        },
        "openai/tts-1-hd": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 30.00,
        },
        "elevenlabs/eleven-v4-turbo": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 180.00,
        },
        "elevenlabs/eleven-v4": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 240.00,
        },
        "elevenlabs/eleven-flash-v2.5": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 150.00,
        },
        "elevenlabs/eleven-multilingual-v2": {
            "provider": "openrouter",
            "service_type": "tts",
            "chars_per_million": 240.00,
        },
        # Budget provider (CheaperInference / DeepSeek)
        "deepseek-v4-flash-0731": {
            "provider": "cheaperinference",
            "service_type": "llm",
            "text_input_per_million": 0.14,
            "text_output_per_million": 0.28,
        },
        "deepseek-chat": {
            "provider": "cheaperinference",
            "service_type": "llm",
            "text_input_per_million": 0.14,
            "text_output_per_million": 0.28,
        },
        # Deepgram STT
        "nova-2": {
            "provider": "deepgram",
            "service_type": "stt",
            "audio_seconds_per_minute": 0.0043,
        },
        "nova-3": {
            "provider": "deepgram",
            "service_type": "stt",
            "audio_seconds_per_minute": 0.0043,
        },
        # Local Offline Models (100% free)
        "qwen3-embedding:0.6b": {
            "provider": "local",
            "service_type": "embedding",
            "local_free": True,
        },
        "qwen3.5:4b": {
            "provider": "local",
            "service_type": "llm",
            "local_free": True,
        },
        "bge-small-en-v1.5": {
            "provider": "local",
            "service_type": "embedding",
            "local_free": True,
        },
        "BAAI/bge-small-en-v1.5": {
            "provider": "local",
            "service_type": "embedding",
            "local_free": True,
        },
        "sentence-transformers/all-MiniLM-L6-v2": {
            "provider": "local",
            "service_type": "embedding",
            "local_free": True,
        },
        "Splade_PP_en_v1": {
            "provider": "local",
            "service_type": "embedding",
            "local_free": True,
        },
        "BAAI/bge-reranker-v2-m3": {
            "provider": "local",
            "service_type": "rerank",
            "local_free": True,
        },
        "BAAI/bge-reranker-base": {
            "provider": "local",
            "service_type": "rerank",
            "local_free": True,
        },
        "bge-reranker-base": {
            "provider": "local",
            "service_type": "rerank",
            "local_free": True,
        },
        "silero-vad": {
            "provider": "local",
            "service_type": "vad",
            "local_free": True,
        },
    }
}

# Backward-compatible catalog alias for tests or callers querying older pricing_version
PRICING_CATALOG["2026-03-v1"] = PRICING_CATALOG["2026-04-v2"]


def normalize_provider_name(provider: Optional[str]) -> str:
    p = (provider or "").strip().lower()
    if p in ("google-gemini", "google_gemini", "google", "gemini-live", "gemini_live"):
        return "gemini"
    if p in ("cheaper_inference", "cheaper-inference", "cheaperinference"):
        return "cheaperinference"
    if p in ("ollama", "fastembed", "silero", "llamacpp", "lmstudio", "vllm", "local"):
        return "local"
    return p or "unknown"


def get_model_pricing(
    model_id: str,
    pricing_version: str = ACTIVE_PRICING_VERSION,
) -> Optional[Dict[str, Any]]:
    catalog = PRICING_CATALOG.get(pricing_version, PRICING_CATALOG[ACTIVE_PRICING_VERSION])
    raw = (model_id or "").strip()
    if not raw:
        return None
    if raw in catalog:
        return catalog[raw]

    low = raw.lower()
    for key, val in catalog.items():
        if key.lower() == low:
            return val

    # Longest-substring match so 'gemini-3.8-flash-lite-tts' beats 'gemini-3.8-flash'
    best_key = None
    best_val = None
    for key, val in catalog.items():
        k_low = key.lower()
        if k_low in low:
            if best_key is None or len(k_low) > len(best_key):
                best_key = k_low
                best_val = val
    return best_val


def calculate_cost_detailed(
    model_id: str,
    service_type: str,
    *,
    provider: Optional[str] = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    cached_text_tokens: Optional[int] = None,
    cached_audio_tokens: Optional[int] = None,
    thinking_tokens: int = 0,
    audio_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    audio_duration_seconds: float = 0.0,
    character_count: int = 0,
    requests_count: int = 1,
    provider_cost_usd: Optional[float] = None,
    usage_source: str = "estimated",
    pricing_version: str = ACTIVE_PRICING_VERSION,
) -> Dict[str, Any]:
    """Calculates USD cost, billing units, and honest pricing status.

    Never double-counts cached tokens inside text input tokens, and never returns
    silent $0.00 'exact' pricing for uncatalogued paid cloud models.
    """
    norm_prov = normalize_provider_name(provider)
    cap = (service_type or "llm").strip().lower()
    in_t = max(0, int(input_tokens or 0))
    out_t = max(0, int(output_tokens or 0))
    cached_t = max(0, int(cached_tokens or 0))
    think_t = max(0, int(thinking_tokens or 0))
    aud_in_t = max(0, int(audio_input_tokens or 0))
    aud_out_t = max(0, int(audio_output_tokens or 0))
    dur_s = max(0.0, float(audio_duration_seconds or 0.0))
    chars = max(0, int(character_count or 0))

    # Determine primary billable units & unit type
    total_tokens = in_t + out_t + think_t + aud_in_t + aud_out_t
    if cap == "stt" and dur_s > 0.0 and aud_in_t == 0:
        unit_type = "audio_seconds"
        billable_units = round(dur_s, 4)
    elif cap == "tts" and aud_out_t == 0 and chars > 0:
        unit_type = "characters"
        billable_units = float(chars)
    elif total_tokens > 0 or cached_t > 0:
        unit_type = "tokens"
        billable_units = float(total_tokens)
    elif dur_s > 0.0:
        unit_type = "audio_seconds"
        billable_units = round(dur_s, 4)
    elif chars > 0:
        unit_type = "characters"
        billable_units = float(chars)
    else:
        unit_type = "requests"
        billable_units = float(max(1, int(requests_count or 1)))

    # 1. Provider-reported exact cost (e.g., OpenRouter usage.cost)
    if provider_cost_usd is not None:
        return {
            "cost_usd": round(max(0.0, float(provider_cost_usd)), 8),
            "is_estimated": False,
            "pricing_status": "exact",
            "billable_units": billable_units,
            "unit_type": unit_type,
        }

    rates = get_model_pricing(model_id, pricing_version=pricing_version)

    # 2. Local / free models
    if norm_prov == "local" or (rates and rates.get("local_free")):
        return {
            "cost_usd": 0.0,
            "is_estimated": False,
            "pricing_status": "local_free",
            "billable_units": billable_units,
            "unit_type": unit_type,
        }

    # 3. Unknown paid cloud model -> mark unpriced explicitly (never silent $0.00 exact)
    if not rates:
        return {
            "cost_usd": 0.0,
            "is_estimated": False,
            "pricing_status": "unpriced",
            "billable_units": billable_units,
            "unit_type": unit_type,
        }

    cost = 0.0
    used_fallback_estimate = False

    # 4. Text & Audio input tokens: separate cached text vs cached audio so neither is double-billed
    if cached_text_tokens is not None or cached_audio_tokens is not None:
        c_text_t = min(in_t, max(0, int(cached_text_tokens or 0)))
        c_audio_t = min(aud_in_t, max(0, int(cached_audio_tokens or 0)))
        # If total cached_tokens exceeds provided split, allocate remainder without exceeding inputs
        remaining_cached = max(0, cached_t - (c_text_t + c_audio_t))
        if remaining_cached > 0:
            extra_text = min(max(0, in_t - c_text_t), remaining_cached)
            c_text_t += extra_text
            remaining_cached -= extra_text
        if remaining_cached > 0:
            c_audio_t += min(max(0, aud_in_t - c_audio_t), remaining_cached)
    else:
        c_text_t = min(in_t, cached_t)
        c_audio_t = min(aud_in_t, max(0, cached_t - c_text_t))

    billable_text_in = max(0, in_t - c_text_t)
    if billable_text_in > 0 and "text_input_per_million" in rates:
        cost += (billable_text_in / 1_000_000.0) * rates["text_input_per_million"]

    if c_text_t > 0:
        cached_rate = rates.get("cached_input_per_million", rates.get("text_input_per_million", 0.0))
        cost += (c_text_t / 1_000_000.0) * cached_rate

    if out_t > 0 and "text_output_per_million" in rates:
        cost += (out_t / 1_000_000.0) * rates["text_output_per_million"]

    if think_t > 0:
        think_rate = rates.get("thinking_per_million", rates.get("text_output_per_million", 0.0))
        cost += (think_t / 1_000_000.0) * think_rate

    # 5. Audio token costs (Gemini Live / OpenAI Realtime / Gemini TTS)
    billable_audio_in = max(0, aud_in_t - c_audio_t)
    if billable_audio_in > 0 and "audio_input_per_million" in rates:
        cost += (billable_audio_in / 1_000_000.0) * rates["audio_input_per_million"]

    if c_audio_t > 0:
        cached_audio_rate = rates.get(
            "cached_audio_input_per_million",
            rates.get("cached_input_per_million", rates.get("audio_input_per_million", 0.0)),
        )
        cost += (c_audio_t / 1_000_000.0) * cached_audio_rate

    if aud_out_t > 0 and "audio_output_per_million" in rates:
        cost += (aud_out_t / 1_000_000.0) * rates["audio_output_per_million"]

    # 6. Audio duration fallback / STT billing
    if dur_s > 0.0:
        if "cost_per_second" in rates and aud_in_t == 0:
            cost += dur_s * rates["cost_per_second"]
        elif aud_in_t == 0 and aud_out_t == 0 and "audio_seconds_per_minute" in rates:
            cost += (dur_s / 60.0) * rates["audio_seconds_per_minute"]
            if cap != "stt":
                used_fallback_estimate = True

    # 7. Character-based TTS costs (OpenAI tts-1, ElevenLabs)
    if chars > 0 and aud_out_t == 0:
        if "chars_per_million" in rates:
            cost += (chars / 1_000_000.0) * rates["chars_per_million"]
        elif "cost_per_1k_chars" in rates:
            cost += (chars / 1000.0) * rates["cost_per_1k_chars"]

    is_est = used_fallback_estimate or bool(rates.get("is_estimated", False)) or (usage_source != "provider_exact")
    pricing_status = "estimated" if is_est else "exact"

    return {
        "cost_usd": round(cost, 8),
        "is_estimated": is_est,
        "pricing_status": pricing_status,
        "billable_units": billable_units,
        "unit_type": unit_type,
    }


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
    pricing_version: str = ACTIVE_PRICING_VERSION,
    thinking_tokens: int = 0,
    provider: Optional[str] = None,
) -> Tuple[float, bool]:
    """Backward-compatible wrapper returning (cost_usd, is_estimated)."""
    res = calculate_cost_detailed(
        model_id=model_id,
        service_type=service_type,
        provider=provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        thinking_tokens=thinking_tokens,
        audio_input_tokens=audio_input_tokens,
        audio_output_tokens=audio_output_tokens,
        audio_duration_seconds=audio_duration_seconds,
        character_count=character_count,
        pricing_version=pricing_version,
        usage_source="provider_exact",
    )
    return res["cost_usd"], res["is_estimated"]


def _split_gemini_modality_details(details: Any) -> Tuple[int, int]:
    """Returns strictly non-overlapping (text_tokens, audio_tokens) from ModalityTokenCount list."""
    text_t = 0
    audio_t = 0
    if not details:
        return 0, 0
    for d in details:
        mod = getattr(d, "modality", None) if not isinstance(d, dict) else d.get("modality")
        cnt = int((getattr(d, "token_count", 0) if not isinstance(d, dict) else d.get("token_count", 0)) or 0)
        mod_u = str(mod or "").upper()
        if "AUDIO" in mod_u:
            audio_t += cnt
        elif "TEXT" in mod_u:
            text_t += cnt
    return text_t, audio_t


def extract_gemini_usage(usage_metadata: Any) -> Dict[str, Any]:
    """Extracts strictly non-overlapping token metrics from Gemini generateContent or Live API UsageMetadata."""
    if not usage_metadata:
        return {
            "has_usage": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_tokens": 0,
            "thinking_tokens": 0,
            "audio_input_tokens": 0,
            "audio_output_tokens": 0,
            "raw_metadata": {},
        }

    meta = getattr(usage_metadata, "usage_metadata", usage_metadata)
    if isinstance(meta, dict) and "usage_metadata" in meta:
        meta = meta["usage_metadata"]

    if isinstance(meta, dict):
        p_tokens = int(meta.get("prompt_token_count") or 0)
        c_tokens = int(meta.get("candidates_token_count") or meta.get("response_token_count") or 0)
        cached = int(meta.get("cached_content_token_count") or 0)
        thoughts = int(meta.get("thoughts_token_count") or 0)
        p_details = meta.get("prompt_tokens_details") or []
        c_details = meta.get("candidates_tokens_details") or meta.get("response_tokens_details") or []
        cache_details = meta.get("cache_tokens_details") or []
        raw_dict = meta
    else:
        p_tokens = int(getattr(meta, "prompt_token_count", 0) or 0)
        c_tokens = int(
            getattr(meta, "candidates_token_count", None)
            or getattr(meta, "response_token_count", 0)
            or 0
        )
        cached = int(getattr(meta, "cached_content_token_count", 0) or 0)
        thoughts = int(getattr(meta, "thoughts_token_count", 0) or 0)
        p_details = getattr(meta, "prompt_tokens_details", []) or []
        c_details = (
            getattr(meta, "candidates_tokens_details", None)
            or getattr(meta, "response_tokens_details", [])
            or []
        )
        cache_details = getattr(meta, "cache_tokens_details", []) or []
        raw_dict = {}
        for attr in (
            "prompt_token_count",
            "candidates_token_count",
            "response_token_count",
            "thoughts_token_count",
            "total_token_count",
            "cached_content_token_count",
        ):
            val = getattr(meta, attr, None)
            if val is not None:
                raw_dict[attr] = val

    if cached == 0 and cache_details:
        c_text_cached, c_audio_cached = _split_gemini_modality_details(cache_details)
        cached = c_text_cached + c_audio_cached

    p_detail_text, audio_in = _split_gemini_modality_details(p_details)
    c_detail_text, audio_out = _split_gemini_modality_details(c_details)

    # Strictly text-only vs audio-only (non-overlapping)
    text_in = p_detail_text if p_detail_text > 0 else max(0, p_tokens - audio_in)
    text_out = c_detail_text if c_detail_text > 0 else max(0, c_tokens - audio_out)

    has_any = any(v > 0 for v in (p_tokens, c_tokens, cached, thoughts, audio_in, audio_out))
    return {
        "has_usage": has_any or bool(raw_dict),
        "input_tokens": text_in,
        "output_tokens": text_out,
        "cached_tokens": cached,
        "thinking_tokens": thoughts,
        "audio_input_tokens": audio_in,
        "audio_output_tokens": audio_out,
        "raw_metadata": raw_dict,
    }


def extract_openai_usage(usage_metadata: Any) -> Dict[str, Any]:
    """Extracts token metrics and optional provider cost (e.g. OpenRouter) from OpenAI/LangChain metadata."""
    if not usage_metadata:
        return {
            "has_usage": False,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_tokens": 0,
            "thinking_tokens": 0,
            "audio_input_tokens": 0,
            "audio_output_tokens": 0,
            "provider_cost_usd": None,
            "raw_metadata": {},
        }

    resp_meta = getattr(usage_metadata, "response_metadata", None) or {}
    token_usage_meta = resp_meta.get("token_usage") if isinstance(resp_meta, dict) else None
    meta = (
        getattr(usage_metadata, "usage_metadata", None)
        or token_usage_meta
        or getattr(usage_metadata, "usage", None)
        or usage_metadata
    )

    provider_cost_usd: Optional[float] = None
    if isinstance(meta, dict):
        raw_in = int(meta.get("input_tokens") or meta.get("prompt_tokens") or 0)
        raw_out = int(meta.get("output_tokens") or meta.get("completion_tokens") or 0)
        input_details = meta.get("input_token_details") or meta.get("prompt_tokens_details") or {}
        output_details = meta.get("output_token_details") or meta.get("completion_tokens_details") or {}
        cached = int(
            (input_details.get("cached_tokens") or input_details.get("cache_read") or 0)
            if isinstance(input_details, dict)
            else 0
        )
        audio_in = int(
            (input_details.get("audio") or input_details.get("audio_tokens") or 0)
            if isinstance(input_details, dict)
            else 0
        )
        audio_out = int(
            (output_details.get("audio") or output_details.get("audio_tokens") or 0)
            if isinstance(output_details, dict)
            else 0
        )
        thinking = int(
            (output_details.get("reasoning") or output_details.get("reasoning_tokens") or 0)
            if isinstance(output_details, dict)
            else 0
        )
        if meta.get("cost") is not None:
            try:
                provider_cost_usd = float(meta["cost"])
            except (TypeError, ValueError):
                provider_cost_usd = None
        raw_dict = meta
    else:
        raw_in = int(getattr(meta, "input_tokens", 0) or getattr(meta, "prompt_tokens", 0) or 0)
        raw_out = int(getattr(meta, "output_tokens", 0) or getattr(meta, "completion_tokens", 0) or 0)
        cached = int(getattr(meta, "cached_tokens", 0) or 0)
        audio_in = int(getattr(meta, "audio_input_tokens", 0) or 0)
        audio_out = int(getattr(meta, "audio_output_tokens", 0) or 0)
        thinking = int(getattr(meta, "reasoning_tokens", 0) or getattr(meta, "thinking_tokens", 0) or 0)
        cost_attr = getattr(meta, "cost", None)
        if cost_attr is not None:
            try:
                provider_cost_usd = float(cost_attr)
            except (TypeError, ValueError):
                provider_cost_usd = None
        raw_dict = {"input_tokens": raw_in, "output_tokens": raw_out}

    if provider_cost_usd is None and isinstance(token_usage_meta, dict) and token_usage_meta.get("cost") is not None:
        try:
            provider_cost_usd = float(token_usage_meta["cost"])
        except (TypeError, ValueError):
            pass

    text_in = max(0, raw_in - audio_in)
    text_out = max(0, raw_out - audio_out - thinking) if raw_out >= (audio_out + thinking) else max(0, raw_out - audio_out)

    return {
        "has_usage": any(v > 0 for v in (raw_in, raw_out, cached, audio_in, audio_out, thinking)) or provider_cost_usd is not None,
        "input_tokens": text_in,
        "output_tokens": text_out,
        "cached_tokens": cached,
        "thinking_tokens": thinking,
        "audio_input_tokens": audio_in,
        "audio_output_tokens": audio_out,
        "provider_cost_usd": provider_cost_usd,
        "raw_metadata": raw_dict,
    }
