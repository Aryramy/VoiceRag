import os
import re
import shutil
import logging
import threading
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from dotenv import dotenv_values
from app.auth.dependencies import AuthenticatedUser, require_admin
from app.config import settings, resolve_env_file_path, resolve_config_version_path

logger = logging.getLogger("api_settings")
router = APIRouter(prefix="/api/settings", tags=["Settings"], dependencies=[Depends(require_admin)])

ENV_FILE_PATH = resolve_env_file_path()
_ENV_WRITE_LOCK = threading.Lock()

FORBIDDEN_SETTINGS_KEYS = {
    "JWT_SECRET",
    "BOOTSTRAP_ADMIN_PASSWORD",
    "BOOTSTRAP_ADMIN_EMAIL",
    "AUTH_DB_URL",
    "ADMIN_PASSWORD",
    "ADMIN_SESSION_SECRET",
    "APP_ENV",
    "INTERNAL_SERVICE_SECRET",
}

SECRET_KEYS = {
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "CHEAPER_INFERENCE_API_KEY",
    "STT_API_KEY",
    "TTS_API_KEY",
    "LLM_API_KEY",
    "EMBEDDING_API_KEY",
    "LIVEKIT_API_SECRET",
    "LIVEKIT_API_KEY",
    "LOCAL_LLM_API_KEY",
    "QDRANT_API_KEY",
    "api_key"
}

CATEGORIES = {
    "providers": {
        "title": "Core Provider Selection",
        "description": "Primary providers for STT, TTS, Voice, and LLM orchestration",
        "keys": ["LLM_PROVIDER", "STT_PROVIDER", "TTS_PROVIDER", "VOICE_PROVIDER", "EMBEDDING_PROVIDER", "ROUTING_MODE"]
    },
    "gemini": {
        "title": "Google Gemini Configuration",
        "description": "API keys and model configurations for Google Gemini",
        "keys": [
            "GEMINI_API_KEY",
            "GEMINI_CHAT_MODEL",
            "GEMINI_FAST_MODEL",
            "GEMINI_STT_MODEL",
            "GEMINI_TTS_MODEL"
        ]
    },
    "gemini_voices": {
        "title": "Gemini Multilingual Voice Mapping",
        "description": "Prebuilt voices for Gemini TTS per language",
        "keys": [
            "GEMINI_TTS_VOICE_EN",
            "GEMINI_TTS_VOICE_HI",
            "GEMINI_TTS_VOICE_AR",
            "GEMINI_TTS_DEFAULT_VOICE"
        ]
    },
    "gemini_live": {
        "title": "Google Gemini Multimodal Live API",
        "description": "Real-time bidirectional WebSocket audio streaming and live reasoning engine",
        "keys": [
            "VOICE_ENGINE_MODE",
            "VOICE_MODE",
            "GEMINI_LIVE_MODEL",
            "GEMINI_LIVE_VOICE",
            "GEMINI_LIVE_THINKING_LEVEL",
            "GEMINI_LIVE_SYSTEM_INSTRUCTION",
            "GEMINI_LIVE_ENABLED"
        ]
    },
    "openai_realtime": {
        "title": "OpenAI Realtime Live API",
        "description": "Provider-independent OpenAI Realtime WebSocket voice engine",
        "keys": [
            "OPENAI_REALTIME_MODEL",
            "OPENAI_REALTIME_VOICE",
            "OPENAI_REALTIME_VAD_MODE",
            "OPENAI_REALTIME_VAD_EAGERNESS",
            "OPENAI_REALTIME_BASE_URL"
        ]
    },
    "openrouter": {
        "title": "OpenRouter Configuration",
        "description": "Upstream OpenRouter API routing and model fallbacks",
        "keys": [
            "OPENROUTER_API_KEY",
            "OPENROUTER_BASE_URL",
            "OPENROUTER_CHAT_MODEL",
            "OPENROUTER_FAST_MODEL",
            "OPENROUTER_EMBEDDING_MODEL",
            "OPENROUTER_STT_BASE_URL",
            "OPENROUTER_STT_MODEL",
            "OPENROUTER_TTS_BASE_URL",
            "OPENROUTER_TTS_MODEL",
            "OPENROUTER_TTS_VOICE"
        ]
    },
    "cheaper_inference": {
        "title": "CheaperInference Cascade",
        "description": "Alternative low-latency inference provider settings",
        "keys": [
            "CHEAPER_INFERENCE_API_KEY",
            "CHEAPER_INFERENCE_BASE_URL",
            "CHEAPER_INFERENCE_MODEL"
        ]
    },
    "stt_tts_overrides": {
        "title": "STT / TTS Custom Overrides",
        "description": "Direct OpenAI-compatible STT and TTS endpoint overrides",
        "keys": [
            "STT_API_KEY",
            "STT_BASE_URL",
            "STT_MODEL",
            "TTS_API_KEY",
            "TTS_BASE_URL",
            "TTS_MODEL",
            "TTS_VOICE",
            "TTS_VOICE_EN",
            "TTS_VOICE_HI",
            "TTS_VOICE_AR",
            "TTS_HINGLISH_MODEL",
            "TTS_HINGLISH_VOICE"
        ]
    },
    "llm_embedding_overrides": {
        "title": "LLM & Embedding Overrides",
        "description": "Direct OpenAI-compatible LLM and Embedding endpoints",
        "keys": [
            "OPENAI_API_KEY",
            "OPENAI_BASE_URL",
            "OPENAI_CHAT_MODEL",
            "OPENAI_FAST_MODEL",
            "LLM_API_KEY",
            "LLM_BASE_URL",
            "LLM_CHAT_MODEL",
            "LLM_FAST_MODEL",
            "EMBEDDING_API_KEY",
            "EMBEDDING_BASE_URL",
            "EMBEDDING_MODEL"
        ]
    },
    "livekit": {
        "title": "LiveKit WebRTC Settings",
        "description": "LiveKit server connection and authentication credentials",
        "keys": [
            "LIVEKIT_URL",
            "LIVEKIT_API_KEY",
            "LIVEKIT_API_SECRET"
        ]
    },
    "agent": {
        "title": "Agent Identity, Personality & Instructions",
        "description": "Custom agent persona, speaking style, behavior instructions, greeting, and system prompt",
        "keys": [
            "AGENT_NAME",
            "AGENT_DESCRIPTION",
            "SPEAKING_STYLE",
            "CUSTOM_SPEAKING_STYLE_DESC",
            "AGENT_BEHAVIOR_INSTRUCTIONS",
            "AGENT_GREETING",
            "CUSTOM_SYSTEM_PROMPT",
            "VOICE_DELIVERY_NOTES"
        ]
    },
    "qdrant_rag": {
        "title": "Qdrant Vector DB & RAG Strictness",
        "description": "Embedded vector database paths and retrieval fallback thresholds",
        "keys": [
            "QDRANT_STORAGE_PATH",
            "QDRANT_COLLECTION_NAME",
            "FALLBACK_SCORE_THRESHOLD",
            "FALLBACK_STRICT_RESPONSE"
        ]
    },
    "local_llm": {
        "title": "Local LLM Server (Ollama / LM Studio)",
        "description": "On-device private inference runtime and thinking controls",
        "keys": [
            "LOCAL_LLM_URL",
            "LOCAL_LLM_API_KEY",
            "LOCAL_LLM_MODEL",
            "LOCAL_CHAT_RUNTIME",
            "LOCAL_DISABLE_THINKING",
            "LOCAL_SCRUB_THINK_TAGS",
            "LOCAL_MAX_TOKENS",
            "LOCAL_NUM_CTX"
        ]
    },
    "offline_rag": {
        "title": "Offline RAG Pipeline",
        "description": "Local embedding model, reranker, and vector store",
        "keys": [
            "OFFLINE_EMBED_MODEL",
            "OFFLINE_RERANK_ENABLED",
            "OFFLINE_RERANK_MODEL",
            "OFFLINE_RERANK_THRESHOLD",
            "OFFLINE_QDRANT_PATH"
        ]
    },
    "quotas": {
        "title": "Default User Quotas",
        "description": "Default spend & token limits applied to newly invited standard users",
        "keys": [
            "DEFAULT_QUOTA_MODE",
            "DEFAULT_QUOTA_MAX_SPEND_USD",
            "DEFAULT_QUOTA_MAX_TOKENS",
            "DEFAULT_QUOTA_ENFORCEMENT",
            "DEFAULT_QUOTA_WARNING_PCT",
            "DEFAULT_QUOTA_COUNT_LOCAL_TOKENS",
            "VOICE_QUOTA_MIN_BUFFER_USD"
        ]
    }
}


def mask_secret(value: str) -> str:
    """Mask sensitive keys: show prefix and last 4 chars, mask middle with asterisks."""
    if not value:
        return ""
    if len(value) <= 8:
        return "********"
    prefix_len = min(6, len(value) // 3)
    suffix_len = 4
    return f"{value[:prefix_len]}...{value[-suffix_len:]}"


def is_masked_or_sentinel(value: str) -> bool:
    """Check if the value is a masked placeholder, sentinel, or asterisks."""
    if not value:
        return False
    v = value.strip()
    if re.fullmatch(r"\*+", v):
        return True
    if "..." in v and ("*" in v or len(v) < 16):
        return True
    return False


def load_env_raw() -> Dict[str, str]:
    """Load key-value pairs directly from .env file, fallback to os.environ / config.settings."""
    if os.path.exists(ENV_FILE_PATH):
        try:
            return dotenv_values(ENV_FILE_PATH)
        except Exception as e:
            logger.warning(f"Failed to read .env with dotenv_values: {e}")
    return {}


def get_current_setting(key: str, env_dict: Dict[str, str]) -> str:
    """Get the current setting value checking env file, environment, or settings object."""
    if key in env_dict and env_dict[key] is not None:
        return str(env_dict[key])
    env_val = os.getenv(key)
    if env_val is not None:
        return str(env_val)
    if hasattr(settings, key):
        return str(getattr(settings, key))
    return ""


def _sanitize_env_value(val: str) -> str:
    """Prevent newline injection into .env files."""
    s = str(val if val is not None else "")
    return s.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def write_env_safely(updates: Dict[str, str]) -> None:
    """
    Safely update keys in the .env file while preserving comments, blank lines,
    ordering, and formatting. Creates a temporary atomic file before replacing.
    """
    for k in updates.keys():
        if k in FORBIDDEN_SETTINGS_KEYS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Modification of security key '{k}' via settings API is forbidden.",
            )

    with _ENV_WRITE_LOCK:
        lines: List[str] = []
        if os.path.exists(ENV_FILE_PATH):
            with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
                lines = f.readlines()

        updated_keys = set()
        new_lines = []

        # Regex matching variable assignment: optional export, KEY = VALUE
        var_pattern = re.compile(r"^(\s*(?:export\s+)?)([A-Za-z_0-9]+)\s*=\s*(.*)$")

        for line in lines:
            match = var_pattern.match(line)
            if match:
                prefix = match.group(1)
                var_name = match.group(2)
                if var_name in updates:
                    new_val = _sanitize_env_value(updates[var_name])
                    new_lines.append(f"{prefix}{var_name}={new_val}\n")
                    updated_keys.add(var_name)
                    continue
            new_lines.append(line)

        # Any new keys that weren't present in the existing file
        missing_keys = [k for k in updates.keys() if k not in updated_keys]
        if missing_keys:
            if new_lines and not new_lines[-1].endswith("\n"):
                new_lines[-1] += "\n"
            new_lines.append("\n# Custom / Appended Settings\n")
            for k in missing_keys:
                new_lines.append(f"{k}={_sanitize_env_value(updates[k])}\n")

        # Atomic write via temp file
        os.makedirs(os.path.dirname(ENV_FILE_PATH) or ".", exist_ok=True)
        temp_path = f"{ENV_FILE_PATH}.tmp"
        backup_path = f"{ENV_FILE_PATH}.bak"
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                f.writelines(new_lines)

            # Create backup of current .env if it exists
            if os.path.exists(ENV_FILE_PATH):
                shutil.copy2(ENV_FILE_PATH, backup_path)

            os.replace(temp_path, ENV_FILE_PATH)
            logger.info(f"Successfully updated {len(updates)} keys in {ENV_FILE_PATH}")
        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            logger.error(f"Failed to write to .env safely: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update environment file: {str(e)}"
            )


CONFIG_VERSION_FILE = resolve_config_version_path()


def write_config_version_atomic(updated_keys: List[str]) -> None:
    """Writes an atomic timestamp/version payload to .config_version.json."""
    import json
    import time
    version = int(time.time() * 1000)
    payload = {
        "version": version,
        "timestamp": time.time(),
        "updated_keys": updated_keys,
        "providers": {
            "stt": settings.effective_stt_provider,
            "tts": settings.effective_tts_provider,
            "voice": settings.effective_voice_provider,
            "llm": settings.effective_llm_provider,
            "embedding": getattr(settings, "effective_embedding_provider", "local"),
            "local_llm": {
                "url": settings.LOCAL_LLM_URL,
                "model": settings.LOCAL_LLM_MODEL,
                "runtime": settings.LOCAL_CHAT_RUNTIME,
                "disable_thinking": settings.LOCAL_DISABLE_THINKING,
            }
        }
    }
    tmp_path = f"{CONFIG_VERSION_FILE}.tmp"
    try:
        os.makedirs(os.path.dirname(CONFIG_VERSION_FILE) or ".", exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, CONFIG_VERSION_FILE)
        logger.info(f"[ConfigSync] Wrote version {version} to {CONFIG_VERSION_FILE}")
    except Exception as e:
        logger.warning(f"[ConfigSync] Failed to write .config_version.json: {e}")


# --- Pydantic Models ---

class SettingItem(BaseModel):
    key: str
    value: str
    is_secret: bool
    is_set: bool
    masked_value: Optional[str] = None


class CategoryGroup(BaseModel):
    category_id: str
    title: str
    description: str
    settings: List[SettingItem]


class SettingsResponse(BaseModel):
    categories: List[CategoryGroup]
    effective: Dict[str, Any]


class SettingsUpdateRequest(BaseModel):
    settings: Dict[str, str] = Field(
        ...,
        description="Key-value pairs to update in .env. Masked values or asterisks are ignored."
    )
    confirm_migration: bool = Field(
        default=False,
        description="Explicit confirmation flag for embedding model/dimension migrations."
    )


class SettingsUpdateResponse(BaseModel):
    status: str
    updated_keys: List[str]
    ignored_keys: List[str]
    message: str


# --- Endpoints ---

@router.get("", response_model=SettingsResponse)
async def get_settings():
    """
    Retrieve all current environment settings structured into the 9 categories.
    Sensitive keys are masked. Includes effective runtime properties.
    """
    env_dict = load_env_raw()
    result_categories = []

    for cat_id, cat_info in CATEGORIES.items():
        items = []
        for key in cat_info["keys"]:
            raw_val = get_current_setting(key, env_dict)
            is_sec = key in SECRET_KEYS
            is_set = bool(raw_val and raw_val.strip())
            masked = mask_secret(raw_val) if is_sec else None

            items.append(SettingItem(
                key=key,
                value=masked if is_sec else raw_val,
                is_secret=is_sec,
                is_set=is_set,
                masked_value=masked
            ))

        result_categories.append(CategoryGroup(
            category_id=cat_id,
            title=cat_info["title"],
            description=cat_info["description"],
            settings=items
        ))

    effective_dict = {
        "effective_stt_provider": settings.effective_stt_provider,
        "effective_tts_provider": settings.effective_tts_provider,
        "effective_voice_provider": settings.effective_voice_provider,
        "effective_llm_provider": settings.effective_llm_provider,
        "effective_chat_model": settings.effective_chat_model,
        "effective_fast_model": settings.effective_fast_model,
        "effective_stt_model": settings.effective_stt_model,
        "effective_tts_model": settings.effective_tts_model,
        "effective_tts_voice_en": settings.get_tts_voice("en"),
        "effective_tts_voice_hi": settings.get_tts_voice("hi"),
        "effective_tts_voice_ar": settings.get_tts_voice("ar"),
        "effective_embedding_provider": getattr(settings, "effective_embedding_provider", "local"),
        "effective_embedding_model": settings.effective_embedding_model,
        "local_llm_url": settings.LOCAL_LLM_URL,
        "local_llm_model": settings.LOCAL_LLM_MODEL,
        "local_chat_runtime": settings.LOCAL_CHAT_RUNTIME,
        "local_disable_thinking": settings.LOCAL_DISABLE_THINKING,
        "local_scrub_think_tags": settings.LOCAL_SCRUB_THINK_TAGS,
        "local_max_tokens": settings.LOCAL_MAX_TOKENS,
        "local_num_ctx": settings.LOCAL_NUM_CTX,
        "offline_embed_model": settings.OFFLINE_EMBED_MODEL,
        "offline_rerank_enabled": settings.OFFLINE_RERANK_ENABLED,
        "offline_rerank_model": settings.OFFLINE_RERANK_MODEL,
        "offline_rerank_threshold": settings.OFFLINE_RERANK_THRESHOLD,
        "offline_qdrant_path": settings.OFFLINE_QDRANT_PATH,
        "routing_mode": getattr(settings, "ROUTING_MODE", "smart_router"),
        "livekit_url": settings.LIVEKIT_URL,
        "qdrant_storage_path": settings.QDRANT_STORAGE_PATH,
        "qdrant_collection_name": settings.QDRANT_COLLECTION_NAME,
        "fallback_score_threshold": settings.FALLBACK_SCORE_THRESHOLD,
        "agent_name": getattr(settings, "AGENT_NAME", "VoiceRag Assistant"),
        "agent_description": getattr(settings, "AGENT_DESCRIPTION", ""),
        "speaking_style": getattr(settings, "SPEAKING_STYLE", "professional"),
        "custom_speaking_style_desc": getattr(settings, "CUSTOM_SPEAKING_STYLE_DESC", ""),
        "agent_behavior_instructions": getattr(settings, "AGENT_BEHAVIOR_INSTRUCTIONS", ""),
        "agent_greeting": getattr(settings, "AGENT_GREETING", "Hello! How can I help you today?"),
        "custom_system_prompt": getattr(settings, "CUSTOM_SYSTEM_PROMPT", ""),
        "voice_delivery_notes": settings.effective_voice_delivery_notes,
        "voice_engine_mode": settings.effective_voice_engine_mode,
        "voice_mode": getattr(settings, "VOICE_MODE", "standard"),
        "gemini_live_model": getattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live"),
        "gemini_live_voice": getattr(settings, "GEMINI_LIVE_VOICE", "Charon"),
        "gemini_live_thinking_level": getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", "LOW"),
        "gemini_live_system_instruction": getattr(settings, "GEMINI_LIVE_SYSTEM_INSTRUCTION", ""),
        "gemini_live_enabled": settings.effective_voice_engine_mode == "gemini_live",
        "openai_realtime_model": getattr(settings, "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1-mini"),
        "openai_realtime_voice": getattr(settings, "OPENAI_REALTIME_VOICE", "marin"),
        "openai_realtime_vad_mode": getattr(settings, "OPENAI_REALTIME_VAD_MODE", "semantic_vad"),
        "openai_realtime_vad_eagerness": getattr(settings, "OPENAI_REALTIME_VAD_EAGERNESS", "auto"),
        "openai_realtime_base_url": getattr(settings, "OPENAI_REALTIME_BASE_URL", ""),
        "gemini_key_configured": bool(get_current_setting("GEMINI_API_KEY", env_dict).strip()),
        "openai_key_configured": bool(get_current_setting("OPENAI_API_KEY", env_dict).strip()),
        "default_quota_mode": getattr(settings, "DEFAULT_QUOTA_MODE", "monthly"),
        "default_quota_max_spend_usd": getattr(settings, "DEFAULT_QUOTA_MAX_SPEND_USD", ""),
        "default_quota_max_tokens": getattr(settings, "DEFAULT_QUOTA_MAX_TOKENS", ""),
        "default_quota_enforcement": getattr(settings, "DEFAULT_QUOTA_ENFORCEMENT", "hard_block"),
        "default_quota_warning_pct": getattr(settings, "DEFAULT_QUOTA_WARNING_PCT", 80),
        "default_quota_count_local_tokens": getattr(settings, "DEFAULT_QUOTA_COUNT_LOCAL_TOKENS", False),
        "voice_quota_min_buffer_usd": getattr(settings, "VOICE_QUOTA_MIN_BUFFER_USD", 0.02),
    }

    return SettingsResponse(
        categories=result_categories,
        effective=effective_dict
    )


def normalize_and_validate_settings_updates(
    updates: Dict[str, str],
    env_dict: Dict[str, str],
) -> Dict[str, str]:
    """Normalize canonical <-> legacy voice/persona keys and validate Vault prerequisites.

    - Prevents deleted VOICE_DELIVERY_NOTES from resurrecting via GEMINI_LIVE_SYSTEM_INSTRUCTION.
    - Maps VOICE_ENGINE_MODE <-> VOICE_MODE & GEMINI_LIVE_ENABLED bidirectionally.
    - Validates resulting voice_engine_mode against resulting Vault keys (400 if missing/cleared).
    - Validates OpenAI Realtime model/voice/VAD options.
    """
    from app.voice import (
        OPENAI_REALTIME_EAGERNESS_LEVELS,
        OPENAI_REALTIME_MODELS,
        OPENAI_REALTIME_VAD_MODES,
        OPENAI_REALTIME_VOICES,
        validate_voice_engine_requirements,
    )

    normalized = dict(updates)

    # 1. Sync VOICE_DELIVERY_NOTES <-> GEMINI_LIVE_SYSTEM_INSTRUCTION so clearing persists
    if "VOICE_DELIVERY_NOTES" in normalized:
        normalized["GEMINI_LIVE_SYSTEM_INSTRUCTION"] = normalized["VOICE_DELIVERY_NOTES"]
    elif "GEMINI_LIVE_SYSTEM_INSTRUCTION" in normalized:
        normalized["VOICE_DELIVERY_NOTES"] = normalized["GEMINI_LIVE_SYSTEM_INSTRUCTION"]

    # 2. Validate OpenAI Realtime options when explicitly supplied
    if "OPENAI_REALTIME_MODEL" in normalized and normalized["OPENAI_REALTIME_MODEL"]:
        if normalized["OPENAI_REALTIME_MODEL"] not in OPENAI_REALTIME_MODELS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported OPENAI_REALTIME_MODEL '{normalized['OPENAI_REALTIME_MODEL']}'. Allowed: {', '.join(OPENAI_REALTIME_MODELS)}.",
            )
    if "OPENAI_REALTIME_VOICE" in normalized and normalized["OPENAI_REALTIME_VOICE"]:
        v_low = normalized["OPENAI_REALTIME_VOICE"].lower()
        if v_low not in OPENAI_REALTIME_VOICES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported OPENAI_REALTIME_VOICE '{normalized['OPENAI_REALTIME_VOICE']}'. Allowed: {', '.join(OPENAI_REALTIME_VOICES)}.",
            )
        normalized["OPENAI_REALTIME_VOICE"] = v_low
    if "OPENAI_REALTIME_VAD_MODE" in normalized and normalized["OPENAI_REALTIME_VAD_MODE"]:
        vad_low = normalized["OPENAI_REALTIME_VAD_MODE"].lower()
        if vad_low not in OPENAI_REALTIME_VAD_MODES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported OPENAI_REALTIME_VAD_MODE '{normalized['OPENAI_REALTIME_VAD_MODE']}'. Allowed: {', '.join(OPENAI_REALTIME_VAD_MODES)}.",
            )
        normalized["OPENAI_REALTIME_VAD_MODE"] = vad_low
    if "OPENAI_REALTIME_VAD_EAGERNESS" in normalized and normalized["OPENAI_REALTIME_VAD_EAGERNESS"]:
        eag_low = normalized["OPENAI_REALTIME_VAD_EAGERNESS"].lower()
        if eag_low not in OPENAI_REALTIME_EAGERNESS_LEVELS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported OPENAI_REALTIME_VAD_EAGERNESS '{normalized['OPENAI_REALTIME_VAD_EAGERNESS']}'. Allowed: {', '.join(OPENAI_REALTIME_EAGERNESS_LEVELS)}.",
            )
        normalized["OPENAI_REALTIME_VAD_EAGERNESS"] = eag_low

    # 3. Map VOICE_ENGINE_MODE <-> VOICE_MODE / GEMINI_LIVE_ENABLED
    if "VOICE_ENGINE_MODE" in normalized:
        mode = normalized["VOICE_ENGINE_MODE"].lower().strip()
        if mode == "standard":
            mode = "modular_tts"
        normalized["VOICE_ENGINE_MODE"] = mode
        normalized["VOICE_MODE"] = "gemini_live" if mode == "gemini_live" else "standard"
        normalized["GEMINI_LIVE_ENABLED"] = "true" if mode == "gemini_live" else "false"
    elif "VOICE_MODE" in normalized or "GEMINI_LIVE_ENABLED" in normalized:
        raw_vm = (
            normalized.get("VOICE_MODE")
            if "VOICE_MODE" in normalized
            else get_current_setting("VOICE_MODE", env_dict)
        ).lower().strip()
        raw_en = (
            normalized.get("GEMINI_LIVE_ENABLED")
            if "GEMINI_LIVE_ENABLED" in normalized
            else get_current_setting("GEMINI_LIVE_ENABLED", env_dict)
        ).lower().strip()
        if raw_vm == "openai_realtime":
            mapped_mode = "openai_realtime"
        elif raw_vm == "gemini_live":
            mapped_mode = "gemini_live"
        elif "GEMINI_LIVE_ENABLED" in normalized:
            mapped_mode = "gemini_live" if raw_en in ("true", "1", "yes", "on") else "modular_tts"
        elif "VOICE_MODE" in normalized:
            mapped_mode = "modular_tts"
        elif raw_en in ("true", "1", "yes", "on"):
            mapped_mode = "gemini_live"
        else:
            mapped_mode = "modular_tts"
        normalized["VOICE_ENGINE_MODE"] = mapped_mode
        if "VOICE_MODE" not in normalized:
            normalized["VOICE_MODE"] = "gemini_live" if mapped_mode == "gemini_live" else "standard"
        if "GEMINI_LIVE_ENABLED" not in normalized:
            normalized["GEMINI_LIVE_ENABLED"] = "true" if mapped_mode == "gemini_live" else "false"

    # 4. Validate resulting effective voice engine mode whenever engine or Vault keys change
    guard_keys = {"VOICE_ENGINE_MODE", "VOICE_MODE", "GEMINI_LIVE_ENABLED", "GEMINI_API_KEY", "OPENAI_API_KEY"}
    if any(k in normalized for k in guard_keys):
        merged_vault = {
            "GEMINI_API_KEY": get_current_setting("GEMINI_API_KEY", env_dict),
            "OPENAI_API_KEY": get_current_setting("OPENAI_API_KEY", env_dict),
        }
        if "GEMINI_API_KEY" in normalized:
            merged_vault["GEMINI_API_KEY"] = normalized["GEMINI_API_KEY"]
        if "OPENAI_API_KEY" in normalized:
            merged_vault["OPENAI_API_KEY"] = normalized["OPENAI_API_KEY"]

        if "VOICE_ENGINE_MODE" in normalized:
            resulting_mode = normalized["VOICE_ENGINE_MODE"]
        else:
            env_mode = (get_current_setting("VOICE_ENGINE_MODE", env_dict) or "").lower().strip()
            if env_mode in ("modular_tts", "gemini_live", "openai_realtime"):
                resulting_mode = env_mode
            elif env_mode == "standard":
                resulting_mode = "modular_tts"
            else:
                env_vm = (get_current_setting("VOICE_MODE", env_dict) or "").lower().strip()
                env_en = (get_current_setting("GEMINI_LIVE_ENABLED", env_dict) or "").lower().strip()
                if env_vm == "openai_realtime":
                    resulting_mode = "openai_realtime"
                elif env_vm == "gemini_live" or env_en in ("true", "1", "yes", "on"):
                    resulting_mode = "gemini_live"
                elif env_vm == "standard":
                    resulting_mode = "modular_tts"
                else:
                    resulting_mode = settings.effective_voice_engine_mode
        try:
            validate_voice_engine_requirements(resulting_mode, merged_vault)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if "DEFAULT_QUOTA_MODE" in normalized:
        qm = normalized["DEFAULT_QUOTA_MODE"].lower().strip() or "monthly"
        if qm not in ("daily", "weekly", "monthly", "lifetime"):
            raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_MODE must be daily, weekly, monthly, or lifetime.")
        normalized["DEFAULT_QUOTA_MODE"] = qm
    if "DEFAULT_QUOTA_ENFORCEMENT" in normalized:
        qe = normalized["DEFAULT_QUOTA_ENFORCEMENT"].lower().strip() or "hard_block"
        if qe not in ("hard_block", "soft_warn"):
            raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_ENFORCEMENT must be hard_block or soft_warn.")
        normalized["DEFAULT_QUOTA_ENFORCEMENT"] = qe
    if "DEFAULT_QUOTA_WARNING_PCT" in normalized:
        try:
            wp = int(normalized["DEFAULT_QUOTA_WARNING_PCT"] or 80)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_WARNING_PCT must be an integer 1..99.") from exc
        if not (1 <= wp <= 99):
            raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_WARNING_PCT must be between 1 and 99.")
        normalized["DEFAULT_QUOTA_WARNING_PCT"] = str(wp)
    if "DEFAULT_QUOTA_MAX_SPEND_USD" in normalized:
        raw_usd = normalized["DEFAULT_QUOTA_MAX_SPEND_USD"].strip()
        if raw_usd:
            try:
                if float(raw_usd) < 0:
                    raise ValueError("negative")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_MAX_SPEND_USD must be blank or >= 0.") from exc
    if "DEFAULT_QUOTA_MAX_TOKENS" in normalized:
        raw_tok = normalized["DEFAULT_QUOTA_MAX_TOKENS"].strip()
        if raw_tok:
            try:
                if int(raw_tok) < 0:
                    raise ValueError("negative")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="DEFAULT_QUOTA_MAX_TOKENS must be blank or >= 0 integer.") from exc

    return normalized


@router.post("", response_model=SettingsUpdateResponse)
async def update_settings(payload: SettingsUpdateRequest):
    """
    Safely update environment settings in the .env file.
    Preserves comments, ordering, and existing file structure.
    Masked strings, placeholders, or unchanged asterisks are discarded to prevent overwriting secrets.
    """
    env_dict = load_env_raw()

    # Embedding dimension mismatch inspection & migration guard
    new_emb_model = payload.settings.get("EMBEDDING_MODEL")
    new_emb_prov = payload.settings.get("EMBEDDING_PROVIDER")
    if new_emb_model or new_emb_prov:
        from app.core.qdrant_client import get_active_collection_info, resolve_embedding_specs
        coll_info = await get_active_collection_info()
        current_dim = coll_info.get("dense_dim", 384)
        current_model = settings.effective_embedding_model

        target_model = new_emb_model or current_model
        target_prov = new_emb_prov or getattr(settings, "effective_embedding_provider", "local")
        _, target_dim, _ = resolve_embedding_specs(target_model, target_prov)

        if current_dim != target_dim and not payload.confirm_migration:
            # Fetch total indexed documents from SQLite
            doc_count = coll_info.get("points_count", 0)
            try:
                from app.core.database import list_documents
                docs = await list_documents()
                doc_count = len(docs)
            except Exception:
                pass

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "migration_required": True,
                    "current_model": current_model,
                    "current_dim": current_dim,
                    "target_model": target_model,
                    "target_dim": target_dim,
                    "document_count": doc_count,
                    "message": f"Embedding change requires migrating knowledge base ({current_dim}d -> {target_dim}d). Confirm migration to proceed."
                }
            )

    to_update: Dict[str, str] = {}
    ignored_keys: List[str] = []

    for key, value in payload.settings.items():
        if key in FORBIDDEN_SETTINGS_KEYS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Modification of security key '{key}' via settings API is forbidden.",
            )
        clean_val = str(value).strip() if value is not None else ""

        # Check if secret and masked/sentinel
        if key in SECRET_KEYS:
            if is_masked_or_sentinel(clean_val):
                ignored_keys.append(key)
                continue
            # If unchanged from current masked representation
            current_raw = get_current_setting(key, env_dict)
            if clean_val == mask_secret(current_raw):
                ignored_keys.append(key)
                continue

        # If value matches what's currently in .env, ignore write
        current_env_val = env_dict.get(key, "")
        if clean_val == current_env_val:
            ignored_keys.append(key)
            continue

        to_update[key] = clean_val

    to_update = normalize_and_validate_settings_updates(to_update, env_dict)

    for key, clean_val in to_update.items():
        # Update in-memory os.environ so current process sees it immediately
        os.environ[key] = clean_val
        if hasattr(settings, key):
            try:
                cur_attr = getattr(settings, key)
                if isinstance(cur_attr, bool):
                    setattr(settings, key, clean_val.lower() in ("true", "1", "yes", "on"))
                elif isinstance(cur_attr, int):
                    setattr(settings, key, int(clean_val))
                elif isinstance(cur_attr, float):
                    setattr(settings, key, float(clean_val))
                else:
                    setattr(settings, key, clean_val or None if cur_attr is None else clean_val)
            except Exception:
                setattr(settings, key, clean_val)

    if to_update:
        write_env_safely(to_update)
        write_config_version_atomic(list(to_update.keys()))
        try:
            from app.api.discovery import clear_model_cache
            clear_model_cache()
        except Exception:
            pass

    return SettingsUpdateResponse(
        status="success",
        updated_keys=list(to_update.keys()),
        ignored_keys=ignored_keys,
        message=f"Updated {len(to_update)} environment settings successfully."
    )


@router.post("/test")
async def test_connection(
    payload: Dict[str, Any],
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """Compatibility bridge for connection testing from settings UI."""
    from app.api.discovery import ConnectionTestRequest, test_provider_connection
    req = ConnectionTestRequest(**payload)
    return await test_provider_connection(req, current_user=current_user)


class AgentSettingsPayload(BaseModel):
    agent_name: Optional[str] = "Apex"
    agent_description: Optional[str] = "an enterprise AI voice assistant"
    speaking_style: Optional[str] = "Friendly"
    custom_speaking_style_desc: Optional[str] = ""
    agent_behavior_instructions: Optional[str] = ""
    agent_greeting: Optional[str] = "Hello! How can I help you today?"
    custom_system_prompt: Optional[str] = ""
    voice_delivery_notes: Optional[str] = ""


@router.get("/agent")
async def get_agent_settings():
    """Returns the current agent identity, personality, greeting, and custom system prompt."""
    return {
        "agent_name": getattr(settings, "AGENT_NAME", "Apex"),
        "agent_description": getattr(settings, "AGENT_DESCRIPTION", "an enterprise AI voice assistant"),
        "speaking_style": getattr(settings, "SPEAKING_STYLE", "Friendly"),
        "custom_speaking_style_desc": getattr(settings, "CUSTOM_SPEAKING_STYLE_DESC", ""),
        "agent_behavior_instructions": getattr(settings, "AGENT_BEHAVIOR_INSTRUCTIONS", ""),
        "agent_greeting": getattr(settings, "AGENT_GREETING", "Hello! How can I help you today?"),
        "custom_system_prompt": getattr(settings, "CUSTOM_SYSTEM_PROMPT", ""),
        "voice_delivery_notes": settings.effective_voice_delivery_notes,
    }


@router.post("/agent")
async def update_agent_settings(payload: AgentSettingsPayload):
    """Updates agent identity, speaking style, behavior instructions, and custom prompt."""
    delivery_notes = (payload.voice_delivery_notes or "").strip()
    updates = {
        "AGENT_NAME": (payload.agent_name or "Apex").strip(),
        "AGENT_DESCRIPTION": (payload.agent_description or "").strip(),
        "SPEAKING_STYLE": (payload.speaking_style or "Friendly").strip(),
        "CUSTOM_SPEAKING_STYLE_DESC": (payload.custom_speaking_style_desc or "").strip(),
        "AGENT_BEHAVIOR_INSTRUCTIONS": (payload.agent_behavior_instructions or "").strip(),
        "AGENT_GREETING": (payload.agent_greeting or "Hello! How can I help you today?").strip(),
        "CUSTOM_SYSTEM_PROMPT": (payload.custom_system_prompt or "").strip(),
        "VOICE_DELIVERY_NOTES": delivery_notes,
        "GEMINI_LIVE_SYSTEM_INSTRUCTION": delivery_notes,
    }
    for k, v in updates.items():
        os.environ[k] = v
        if hasattr(settings, k):
            setattr(settings, k, v)
    write_env_safely(updates)
    write_config_version_atomic(list(updates.keys()))
    return {
        "status": "success",
        "settings": updates,
        "message": "Agent personality, style, and instructions saved successfully."
    }


@router.post("/agent/reset")
async def reset_agent_settings():
    """Resets agent identity and instructions to factory defaults."""
    defaults = {
        "AGENT_NAME": "Apex",
        "AGENT_DESCRIPTION": "an enterprise AI voice assistant",
        "SPEAKING_STYLE": "Friendly",
        "CUSTOM_SPEAKING_STYLE_DESC": "",
        "AGENT_BEHAVIOR_INSTRUCTIONS": "",
        "AGENT_GREETING": "Hello! How can I help you today?",
        "CUSTOM_SYSTEM_PROMPT": "",
        "VOICE_DELIVERY_NOTES": "",
        "GEMINI_LIVE_SYSTEM_INSTRUCTION": "",
    }
    for k, v in defaults.items():
        os.environ[k] = v
        if hasattr(settings, k):
            setattr(settings, k, v)
    write_env_safely(defaults)
    write_config_version_atomic(list(defaults.keys()))
    return {
        "status": "success",
        "settings": defaults,
        "message": "Agent personality and instructions reset to factory defaults."
    }


@router.post("/reset-prompt")
async def reset_system_prompt():
    """Resets the custom system prompt and agent behavior back to clean defaults."""
    updates = {
        "CUSTOM_SYSTEM_PROMPT": "",
        "AGENT_BEHAVIOR_INSTRUCTIONS": "",
        "SPEAKING_STYLE": "professional"
    }
    for k, v in updates.items():
        os.environ[k] = v
        if hasattr(settings, k):
            setattr(settings, k, v)
    write_env_safely(updates)
    write_config_version_atomic(list(updates.keys()))
    return {
        "status": "success",
        "message": "Agent system prompt and behavior reset to default successfully."
    }


@router.get("/diagnostic")
async def get_settings_diagnostic():
    """
    Diagnostic health check endpoint verifying LiveKit credentials and Qdrant readiness.
    """
    livekit_configured = bool(settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET and settings.LIVEKIT_URL)
    qdrant_configured = bool(settings.QDRANT_STORAGE_PATH and settings.QDRANT_COLLECTION_NAME)
    gemini_configured = bool(settings.GEMINI_API_KEY)
    openrouter_configured = bool(settings.OPENROUTER_API_KEY)

    return {
        "status": "ok",
        "env_file_exists": os.path.exists(ENV_FILE_PATH),
        "livekit": {
            "configured": livekit_configured,
            "url": settings.LIVEKIT_URL,
            "api_key_set": bool(settings.LIVEKIT_API_KEY),
            "api_secret_set": bool(settings.LIVEKIT_API_SECRET)
        },
        "qdrant": {
            "configured": qdrant_configured,
            "storage_path": settings.QDRANT_STORAGE_PATH,
            "collection_name": settings.QDRANT_COLLECTION_NAME,
            "fallback_score_threshold": settings.FALLBACK_SCORE_THRESHOLD
        },
        "providers": {
            "active_stt": settings.effective_stt_provider,
            "active_tts": settings.effective_tts_provider,
            "active_llm": settings.effective_llm_provider,
            "gemini_api_key_set": gemini_configured,
            "openrouter_api_key_set": openrouter_configured
        }
    }
