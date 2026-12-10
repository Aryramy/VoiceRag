"""Dynamic Model Discovery & Provider Health Testing Router for VoiceRag.

Provides endpoints for capability-aware provider discovery, upstream model querying
with 1-hour in-memory TTL caching, fallback to curated registries, and live connection testing.
"""

import os
import io
import wave
import time
import base64
import hashlib
import logging
import uuid
from typing import Dict, List, Optional, Any, Tuple
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, Depends, Header, Query, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.dependencies import AuthenticatedUser, require_admin
from app.config import settings, resolve_tts_voice
from app.core.database import record_usage_background
from app.core.pricing import extract_gemini_usage, extract_openai_usage
from app.core.registry import registry, CapabilityType, ModelSpec, VoicePersona
from app.api.settings import mask_secret, load_env_raw, get_current_setting, is_masked_or_sentinel

logger = logging.getLogger("api_discovery")
router = APIRouter(prefix="/api/providers", tags=["Providers & Discovery"], dependencies=[Depends(require_admin)])

_ALLOWED_PROVIDER_HOSTS = {
    "openai": {"api.openai.com"},
    "openrouter": {"openrouter.ai", "api.openrouter.ai"},
    "cheaperinference": {"api.cheaperinference.com"},
    "gemini": {"generativelanguage.googleapis.com"},
}

# 1-hour in-memory cache: (cache_key) -> (expiry_timestamp, models_list)
_MODEL_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
CACHE_TTL_SECONDS = 3600.0

# In-memory store for model-specific voices for providers with rich dynamic catalogs (e.g. OpenRouter)
_OPENROUTER_TTS_VOICES: Dict[str, List[str]] = {}


def pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Wraps raw 16-bit PCM byte stream into standard RIFF WAV format for web browser audio playback."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def clear_model_cache() -> None:
    """Clears the cached dynamic model lists, called on settings/credential updates."""
    _MODEL_CACHE.clear()
    logger.info("Cleared provider model discovery cache.")


def _get_api_key_for_provider(provider_id: str, raw_env: Dict[str, str], override_key: Optional[Any] = None) -> str:
    """Resolves the active API key for a provider, honoring override if provided and unmasked."""
    if isinstance(override_key, str) and override_key.strip():
        clean_override = override_key.strip()
        if not is_masked_or_sentinel(clean_override):
            return clean_override
    
    prov = registry.get_provider(provider_id)
    if not prov or not prov.requires_key or not prov.auth_env:
        return ""
    
    return get_current_setting(prov.auth_env, raw_env)


def _get_base_url_for_provider(provider_id: str, raw_env: Dict[str, str], override_url: Optional[Any] = None) -> str:
    """Resolves base URL for a provider, preventing cross-provider contamination."""
    prov = registry.get_provider(provider_id)
    if not prov:
        return ""
    
    # Only honor override_url if it is appropriate and safe (no SSRF / key exfiltration)
    if isinstance(override_url, str) and override_url.strip():
        clean_override = override_url.strip().rstrip("/")
        parsed = urlparse(clean_override)
        host = (parsed.hostname or "").lower()
        allowed_hosts = _ALLOWED_PROVIDER_HOSTS.get(prov.id, set())
        if parsed.scheme in ("https", "http") and host in allowed_hosts:
            return clean_override
        if prov.id in ("openai", "cheaperinference") and host in ("127.0.0.1", "localhost"):
            return clean_override
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Disallowed base_url host '{host}' for provider '{prov.id}'.",
        )
    
    if prov.base_url_env:
        env_url = get_current_setting(prov.base_url_env, raw_env)
        if env_url:
            return env_url.strip().rstrip("/")
            
    return (prov.default_base_url or "").rstrip("/")


# --- Response / Request Schemas ---

class DiscoveredModelItem(BaseModel):
    id: str
    name: str
    capability: str
    context_window: Optional[int] = None
    supports_streaming: bool = True
    dimensions: Optional[int] = None
    supported_languages: List[str] = Field(default_factory=list)
    supported_voices: List[str] = Field(default_factory=list)
    recommended_tier: Optional[str] = None
    description: Optional[str] = None


class VoicePersonaItem(BaseModel):
    id: str
    name: str
    gender: Optional[str] = None
    description: Optional[str] = None
    supported_languages: List[str] = Field(default_factory=lambda: ["en", "hi", "ar"])


class VoicesDiscoveryResponse(BaseModel):
    provider: str
    voices: List[VoicePersonaItem]


class ProviderSummaryResponse(BaseModel):
    id: str
    name: str
    capabilities: List[str]
    requires_key: bool
    key_configured: bool
    masked_key: str
    auth_env: Optional[str] = None
    default_base_url: Optional[str] = None
    active_selection: Dict[str, Any] = Field(default_factory=dict)


class ProviderListResponse(BaseModel):
    providers: List[ProviderSummaryResponse]
    active_defaults: Dict[str, str]


class ModelDiscoveryResponse(BaseModel):
    provider: str
    capability: str
    cached: bool
    models: List[DiscoveredModelItem]


async def _fetch_openrouter_speech_models_data(api_key: str = "", base_url: str = "") -> List[DiscoveredModelItem]:
    """Fetches full catalog of OpenRouter speech/TTS models (~42 models) with model-specific voices."""
    base = (base_url or "https://openrouter.ai/api/v1").rstrip("/")
    headers = {
        "HTTP-Referer": "https://voicerag.local",
        "X-Title": "VoiceRag"
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    speech_models_data: List[Dict[str, Any]] = []
    all_speech_data: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=10.0) as client:
        # 1. Dedicated speech endpoint with voice definitions
        try:
            r1 = await client.get(f"{base}/audio/speech/models", headers=headers)
            if r1.status_code == 200:
                speech_models_data = r1.json().get("data", [])
        except Exception as e:
            logger.debug(f"OpenRouter audio/speech/models fetch note: {e}")

        # 2. General models endpoint filtered by speech modality (adds any free/extra models)
        try:
            r2 = await client.get(f"{base}/models?output_modalities=speech", headers=headers)
            if r2.status_code == 200:
                all_speech_data = r2.json().get("data", [])
        except Exception as e:
            logger.debug(f"OpenRouter models?output_modalities=speech fetch note: {e}")

    # Merge models
    models_by_id: Dict[str, Dict[str, Any]] = {}
    for m in speech_models_data:
        mid = str(m.get("id", ""))
        if mid:
            models_by_id[mid] = m

    for m in all_speech_data:
        mid = str(m.get("id", ""))
        if mid and mid not in models_by_id:
            models_by_id[mid] = m

    discovered: List[DiscoveredModelItem] = []
    for mid, item in models_by_id.items():
        name = str(item.get("name") or mid)
        desc = str(item.get("description") or f"OpenRouter speech model: {name}")
        ctx = item.get("context_length") or 4096

        # Extract supported voices
        om_list = item.get("output_modalities") or []
        voices: List[str] = []
        if om_list and isinstance(om_list, list) and isinstance(om_list[0], dict):
            v_param = om_list[0].get("supported_parameters", {}).get("voice", {})
            if isinstance(v_param, dict) and isinstance(v_param.get("values"), list):
                voices = [str(v) for v in v_param.get("values", [])]

        if not voices:
            if "eleven" in mid.lower():
                voices = ["george", "rachel", "adam", "alice", "sarah"]
            elif "gemini" in mid.lower():
                voices = ["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"]
            elif any(k in mid.lower() for k in ("tts-1", "openai")):
                voices = ["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"]

        # Cache in memory
        _OPENROUTER_TTS_VOICES[mid.lower()] = voices

        # Register with core registry
        registry.register_dynamic_tts_model("openrouter", mid, name, voices, description=desc)

        rec_tier = "primary" if any(k in mid.lower() for k in ("eleven-v4", "qwen3-tts", "kokoro", "gemini-2.5-flash-tts")) else None
        discovered.append(
            DiscoveredModelItem(
                id=mid,
                name=name,
                capability="tts",
                context_window=int(ctx),
                supports_streaming=True,
                supported_languages=["en", "hi", "ar"],
                supported_voices=voices,
                description=desc,
                recommended_tier=rec_tier
            )
        )

    return discovered


class ConnectionTestRequest(BaseModel):
    provider: str = Field(..., description="gemini | openai | openrouter | cheaperinference | local")
    capability: str = Field(..., description="llm | stt | tts | embedding | live")
    model: Optional[str] = None
    voice_id: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    thinking_level: Optional[str] = "HIGH"
    system_instruction: Optional[str] = ""


class ConnectionTestResponse(BaseModel):
    success: bool
    latency_ms: int
    message: str
    audio_preview: Optional[str] = None
    capabilities_verified: Dict[str, Any] = Field(default_factory=dict)


# --- Endpoints ---

@router.get("", response_model=ProviderListResponse)
async def list_registered_providers(capability: Optional[str] = Query(None, description="llm | stt | tts | embedding")):
    """
    Returns the capability-filtered provider list, whether each provider's API key
    is already configured in .env (boolean key_configured + masked preview),
    and current active selections per capability.
    """
    env_dict = load_env_raw()
    cap_enum = None
    if capability:
        try:
            cap_enum = CapabilityType(capability.lower().strip())
        except ValueError:
            pass

    providers_meta = registry.list_providers(cap_enum)
    result_list = []

    # Map current active selections
    active_defaults = {
        "llm_provider": settings.effective_llm_provider,
        "llm_chat_model": settings.effective_chat_model,
        "llm_fast_model": settings.effective_fast_model,
        "stt_provider": settings.effective_stt_provider,
        "stt_model": settings.effective_stt_model,
        "tts_provider": settings.effective_tts_provider,
        "tts_model": settings.effective_tts_model,
        "embedding_provider": getattr(settings, "effective_embedding_provider", "local"),
        "embedding_model": settings.effective_embedding_model,
    }

    for p in providers_meta:
        raw_key = _get_api_key_for_provider(p.id, env_dict)
        key_configured = bool(raw_key and raw_key.strip())
        masked = mask_secret(raw_key) if key_configured else ""

        # Determine active choices for this provider if currently selected
        active_for_provider = {}
        if p.id == active_defaults["llm_provider"]:
            active_for_provider["llm"] = {
                "chat_model": active_defaults["llm_chat_model"],
                "fast_model": active_defaults["llm_fast_model"]
            }
        if p.id == active_defaults["stt_provider"]:
            active_for_provider["stt"] = {
                "model": active_defaults["stt_model"]
            }
        if p.id == active_defaults["tts_provider"]:
            active_for_provider["tts"] = {
                "model": active_defaults["tts_model"]
            }
        if p.id == active_defaults["embedding_provider"]:
            active_for_provider["embedding"] = {
                "model": active_defaults["embedding_model"]
            }

        result_list.append(
            ProviderSummaryResponse(
                id=p.id,
                name=p.name,
                capabilities=[c.value for c in p.capabilities],
                requires_key=p.requires_key,
                key_configured=key_configured,
                masked_key=masked,
                auth_env=p.auth_env,
                default_base_url=p.default_base_url,
                active_selection=active_for_provider
            )
        )

    return ProviderListResponse(
        providers=result_list,
        active_defaults=active_defaults
    )


@router.get("/{provider}/models", response_model=ModelDiscoveryResponse)
async def get_provider_models(
    provider: str,
    capability: str = Query("llm", description="llm | stt | tts | embedding"),
    x_api_key: Optional[str] = Header(None, alias="x-api-key"),
):
    """
    Dynamically fetches available models from the upstream provider's /v1/models or native
    catalog endpoint using the stored API key (or optional header key for unsaved testing),
    caches results in memory with a 1-hour TTL, and falls back to the curated metadata catalog
    in app/core/registry.py if offline or unauthenticated.
    """
    prov = registry.get_provider(provider)
    if not prov:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Provider '{provider}' is not registered."
        )

    try:
        cap_enum = CapabilityType(capability.lower().strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid capability '{capability}'. Must be llm, stt, tts, or embedding."
        )

    env_dict = load_env_raw()
    api_key = _get_api_key_for_provider(prov.id, env_dict, override_key=x_api_key)
    base_url = _get_base_url_for_provider(prov.id, env_dict)

    # Cache key based on provider, capability, and key hash
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:10] if api_key else "nokey"
    cache_key = f"{prov.id}:{cap_enum.value}:{key_hash}"

    now = time.time()
    if cache_key in _MODEL_CACHE:
        expiry, cached_models = _MODEL_CACHE[cache_key]
        if now < expiry:
            return ModelDiscoveryResponse(
                provider=prov.id,
                capability=cap_enum.value,
                cached=True,
                models=[DiscoveredModelItem(**m) for m in cached_models]
            )

    # Dynamic fetching attempt if provider supports dynamic API
    models_to_return: List[DiscoveredModelItem] = []
    spec = prov.specs.get(cap_enum)
    is_dynamic = spec and spec.discovery_mode == "dynamic_api"

    if prov.id == "gemini" and is_dynamic and api_key:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": api_key}
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw_models = data.get("models", [])
                    if isinstance(raw_models, list) and raw_models:
                        for item in raw_models:
                            mid = str(item.get("name", "")).replace("models/", "")
                            disp_name = str(item.get("displayName") or mid)
                            methods = item.get("supportedGenerationMethods", [])
                            ctx = item.get("inputTokenLimit")
                            desc = item.get("description")

                            if cap_enum == CapabilityType.LLM:
                                is_tts = "tts" in mid.lower() or "transcribe" in mid.lower()
                                is_image_only = any(img in mid.lower() for img in ("nano-banana", "image", "clip", "lyria", "robotics", "computer-use", "embedding"))
                                if ("generateContent" in methods or "batchGenerateContent" in methods) and not is_tts and not is_image_only:
                                    tier = "primary" if "3.1-flash-lite" in mid.lower() else ("fast" if "flash" in mid.lower() else None)
                                    models_to_return.append(
                                        DiscoveredModelItem(
                                            id=mid,
                                            name=disp_name,
                                            capability="llm",
                                            context_window=int(ctx) if ctx else 1048576,
                                            supports_streaming=True,
                                            recommended_tier=tier,
                                            description=desc,
                                        )
                                    )
                            elif cap_enum == CapabilityType.TTS:
                                is_tts = any(k in mid.lower() for k in ("tts", "live", "speech", "audio"))
                                if is_tts:
                                    models_to_return.append(
                                        DiscoveredModelItem(
                                            id=mid,
                                            name=disp_name,
                                            capability="tts",
                                            supports_streaming=True,
                                            supported_languages=["en", "hi", "ar"],
                                            supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                                            description=desc or "Google Gemini dynamic speech synthesis model",
                                        )
                                    )
                        if cap_enum == CapabilityType.TTS:
                            # Filter out non-TTS models (e.g. live bidi websocket models)
                            models_to_return = [m for m in models_to_return if "live" not in m.id.lower()]
                            known_tts = {m.id for m in models_to_return}
                            for req_tts, disp_title, desc in (
                                ("gemini-3.8-flash-lite-tts", "Gemini 3.8 Flash-Lite TTS (Default)", "Ultra-low latency conversational speech synthesis"),
                                ("gemini-3.8-flash-tts", "Gemini 3.8 Flash TTS (High Fidelity)", "High-fidelity conversational speech synthesis"),
                                ("gemini-2.5-flash-preview-tts", "Gemini 2.5 Flash Preview TTS", "Gemini 2.5 flash conversational speech synthesis"),
                                ("gemini-2.5-pro-preview-tts", "Gemini 2.5 Pro Preview TTS", "High-fidelity Pro speech synthesis"),
                            ):
                                if req_tts not in known_tts:
                                    models_to_return.append(
                                        DiscoveredModelItem(
                                            id=req_tts,
                                            name=disp_title,
                                            capability="tts",
                                            supports_streaming=True,
                                            supported_languages=["en", "hi", "ar"],
                                            supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                                            description=desc,
                                        )
                                    )
        except Exception as e:
            logger.warning(f"Dynamic discovery for Gemini failed ({e}), using curated catalog fallback.")

    elif is_dynamic and prov.id in ("cheaperinference", "cheaper_inference") and cap_enum == CapabilityType.TTS:
        # CheaperInference supports 4 dedicated speech models (/v1/audio/speech)
        ci_tts_specs = [
            DiscoveredModelItem(
                id="gemini-3.8-flash-lite-tts",
                name="Gemini 3.8 Flash-Lite TTS",
                capability="tts",
                supports_streaming=False,
                supported_languages=["en", "hi", "ar"],
                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                recommended_tier="primary",
                description="Google Gemini 3.8 Flash-Lite dynamic speech synthesis model",
            ),
            DiscoveredModelItem(
                id="gemini-3.8-flash-tts",
                name="Gemini 3.8 Flash TTS",
                capability="tts",
                supports_streaming=False,
                supported_languages=["en", "hi", "ar"],
                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                description="Google Gemini 3.8 Flash dynamic speech synthesis model",
            ),
            DiscoveredModelItem(
                id="tts-1",
                name="OpenAI TTS-1 (CheaperInference)",
                capability="tts",
                supports_streaming=False,
                supported_languages=["en", "hi", "ar"],
                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                recommended_tier="fast",
                description="Standard OpenAI text-to-speech audio model",
            ),
            DiscoveredModelItem(
                id="tts-1-hd",
                name="OpenAI TTS-1 HD (CheaperInference)",
                capability="tts",
                supports_streaming=False,
                supported_languages=["en", "hi", "ar"],
                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                description="High-definition OpenAI text-to-speech audio model",
            ),
        ]
        models_to_return.extend(ci_tts_specs)

    elif is_dynamic and prov.id == "openrouter" and cap_enum == CapabilityType.TTS:
        try:
            or_tts_models = await _fetch_openrouter_speech_models_data(api_key, base_url)
            if or_tts_models:
                models_to_return.extend(or_tts_models)
        except Exception as e:
            logger.warning(f"Dynamic discovery for OpenRouter TTS failed ({e}), using curated catalog fallback.")

    elif is_dynamic and api_key and base_url and cap_enum == CapabilityType.LLM:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                headers = {"Authorization": f"Bearer {api_key}"}
                if "openrouter" in prov.id:
                    headers["HTTP-Referer"] = "https://voicerag.local"
                    headers["X-Title"] = "VoiceRag"
                
                resp = await client.get(f"{base_url}/models", headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    raw_list = data.get("data", [])
                    if isinstance(raw_list, list) and raw_list:
                        for item in raw_list:
                            mid = str(item.get("id", ""))
                            mid_l = mid.lower()
                            endpoint = str(item.get("endpoint", "")).lower()
                            mtype = str(item.get("type", "")).lower()

                            # Exclude non-LLM models (TTS, image generation, audio transcription, live realtime, embeddings)
                            is_non_llm = any(k in mid_l for k in ("image", "transcribe", "embedding", "tts", "speech", "live", "realtime", "nano-banana"))
                            if is_non_llm:
                                continue

                            # Check endpoint/type compatibility if available
                            if mtype and mtype not in ("text", "chat", ""):
                                continue
                            if endpoint and endpoint not in ("/v1/chat/completions", "/v4/ai/batch", ""):
                                continue

                            # Filter sensible chat/instruction models
                            if any(k in mid_l for k in ("gpt-", "llama", "claude", "gemini", "mistral", "deepseek", "qwen", "command", "gemma")):
                                name = str(item.get("name") or mid)
                                ctx = item.get("context_length")
                                tier = None
                                if "3.1-flash-lite" in mid_l:
                                    tier = "primary"
                                elif "mini" in mid_l or "8b" in mid_l or "flash" in mid_l:
                                    tier = "fast"
                                models_to_return.append(
                                    DiscoveredModelItem(
                                        id=mid,
                                        name=name,
                                        capability=cap_enum.value,
                                        context_window=int(ctx) if ctx else 128000,
                                        supports_streaming=True,
                                        recommended_tier=tier
                                    )
                                )
        except Exception as e:
            logger.warning(f"Dynamic discovery for {prov.id} failed ({e}), using curated catalog fallback.")

    # Fallback to curated catalog
    if not models_to_return:
        curated = registry.get_models(prov.id, cap_enum)
        for m in curated:
            models_to_return.append(
                DiscoveredModelItem(
                    id=m.id,
                    name=m.name,
                    capability=m.capability.value,
                    context_window=m.context_window,
                    supports_streaming=m.supports_streaming,
                    dimensions=m.dimensions,
                    supported_languages=m.supported_languages,
                    supported_voices=m.supported_voices,
                    recommended_tier=m.recommended_tier,
                    description=m.description
                )
            )

    # Store in memory cache
    _MODEL_CACHE[cache_key] = (now + CACHE_TTL_SECONDS, [m.model_dump() for m in models_to_return])

    return ModelDiscoveryResponse(
        provider=prov.id,
        capability=cap_enum.value,
        cached=False,
        models=models_to_return
    )


@router.get("/{provider}/voices", response_model=List[VoicePersona])
async def get_provider_voices(
    provider: str,
    model: Optional[str] = Query(None, description="Model ID to filter voices strictly for this model"),
    x_api_key: Optional[str] = Header(None, alias="x-api-key"),
):
    """
    Returns available voice personas for TTS synthesis for the requested provider and model.
    """
    prov = registry.get_provider(provider)
    if not prov:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Provider '{provider}' is not registered."
        )

    # Check if provider has TTS capability
    if CapabilityType.TTS not in prov.capabilities:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Provider '{provider}' does not support TTS capability."
        )

    if prov.id == "openrouter" and model:
        m_clean = model.strip().lower()
        if m_clean not in _OPENROUTER_TTS_VOICES:
            env_dict = load_env_raw()
            api_key = _get_api_key_for_provider("openrouter", env_dict, override_key=x_api_key)
            base_url = _get_base_url_for_provider("openrouter", env_dict)
            try:
                await _fetch_openrouter_speech_models_data(api_key, base_url)
            except Exception as e:
                logger.debug(f"On-demand OpenRouter voice fetch note: {e}")

        cached_voices = _OPENROUTER_TTS_VOICES.get(m_clean)
        if cached_voices:
            personas: List[VoicePersona] = []
            for v in cached_voices:
                vl = v.lower()
                is_female = any(w in vl for w in ("female", "woman", "girl", "sarah", "rachel", "alice", "vivian", "serena", "eve", "ara", "nadine", "tabitha", "kore", "leda", "aoede", "nova", "shimmer", "sage", "thalia", "agathe", "agustina", "valeria", "soleil", "harper", "audrey", "carrie", "constanza", "alicia", "bree", "brittany", "brooke"))
                disp_v = v.split(":", 1)[0] if ":" in v else v
                disp_name = disp_v.replace("_", " ").replace("-", " ").title()
                personas.append(
                    VoicePersona(
                        id=v,
                        name=f"{disp_name} ({v})",
                        description=f"{model} voice: {v}",
                        gender="female" if is_female else "male",
                        language="en",
                        provider="openrouter",
                        supported_languages=["en", "hi", "ar"],
                    )
                )
            return personas

    return registry.get_voices(prov.id, model_id=model)


@router.post("/test", response_model=ConnectionTestResponse)
async def test_provider_connection(
    payload: ConnectionTestRequest,
    current_user: Optional[AuthenticatedUser] = Depends(require_admin),
):
    """
    Performs a lightweight, non-mutating health check against the provider for that specific
    capability, returning latency_ms, status message, and capability verification details.
    """
    t0 = time.perf_counter()
    acting_user_id = getattr(current_user, "id", None)
    prov = registry.get_provider(payload.provider)
    if not prov:
        return ConnectionTestResponse(
            success=False,
            latency_ms=0,
            message=f"Provider '{payload.provider}' is not supported in the registry."
        )

    raw_cap = payload.capability.lower().strip()
    is_live_cap = raw_cap in ("live", "websocket", "bidi", "gemini_live")
    cap_enum = None
    if not is_live_cap:
        try:
            cap_enum = CapabilityType(raw_cap)
        except ValueError:
            return ConnectionTestResponse(
                success=False,
                latency_ms=0,
                message=f"Invalid capability '{payload.capability}'. Must be llm, stt, tts, embedding, or live."
            )

    env_dict = load_env_raw()
    api_key = _get_api_key_for_provider(prov.id, env_dict, override_key=payload.api_key)
    base_url = _get_base_url_for_provider(prov.id, env_dict, override_url=payload.base_url)
    default_live_model = "gpt-realtime-2.1-mini" if prov.id == "openai" else "gemini-3.8-live"
    model = payload.model or ((prov.specs[cap_enum].default_model if cap_enum and cap_enum in prov.specs else "") if not is_live_cap else default_live_model)

    if prov.requires_key and not api_key:
        return ConnectionTestResponse(
            success=False,
            latency_ms=0,
            message=f"Missing API key for {prov.name}. Please enter a key or configure {prov.auth_env}."
        )

    try:
        # 1. Local Offline Embeddings
        if prov.id == "local":
            from app.core.qdrant_client import get_dense_embeddings
            dense_client = get_dense_embeddings()
            _ = dense_client.embed_query("ping")
            latency_ms = int((time.perf_counter() - t0) * 1000)
            record_usage_background(
                request_id=str(uuid.uuid4()),
                user_id=acting_user_id,
                channel="system",
                capability="embedding",
                operation="connection_test",
                provider="local",
                model_id=model or "BAAI/bge-small-en-v1.5",
                input_tokens=1,
                usage_source="estimated_chars",
                latency_ms=float(latency_ms),
                status="success",
            )
            return ConnectionTestResponse(
                success=True,
                latency_ms=latency_ms,
                message=f"Local FastEmbed operational ({model}, 384 dimensions).",
                capabilities_verified={"dimensions": 384, "mode": "offline"}
            )

        # 2. Google Gemini
        if prov.id == "gemini":
            if is_live_cap or "live" in str(model).lower():
                from google import genai
                client = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
                live_model = payload.model or getattr(settings, "GEMINI_LIVE_MODEL", None) or "gemini-3.8-live"
                valid_gemini = {"kore": "Kore", "puck": "Puck", "leda": "Leda", "fenrir": "Fenrir", "aoede": "Aoede", "charon": "Charon"}
                raw_voice = (payload.voice_id or getattr(settings, "GEMINI_LIVE_VOICE", None) or "Charon").strip()
                live_voice = valid_gemini.get(raw_voice.lower(), "Charon")
                raw_level = str(payload.thinking_level or getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", None) or "LOW").upper().strip()
                thinking_level = raw_level if raw_level in ("LOW", "MEDIUM", "HIGH") else "LOW"

                cfg: Dict[str, Any] = {
                    "response_modalities": ["AUDIO"],
                    "speech_config": {
                        "voice_config": {
                            "prebuilt_voice_config": {
                                "voice_name": live_voice
                            }
                        }
                    }
                }
                if "thinking" in live_model.lower():
                    cfg["thinking_config"] = {"thinking_level": thinking_level}
                live_sys_instr = (getattr(settings, "GEMINI_LIVE_SYSTEM_INSTRUCTION", "") or "").strip()
                if live_sys_instr:
                    cfg["system_instruction"] = live_sys_instr

                pcm_chunks = []
                live_usage: Dict[str, Any] = {}
                test_phrase = f"Hello! This is {live_voice} testing Gemini Live."
                try:
                    async with client.aio.live.connect(model=live_model, config=cfg) as session:
                        await session.send_client_content(
                            turns=[{"role": "user", "parts": [{"text": test_phrase}]}],
                            turn_complete=True
                        )
                        async for response in session.receive():
                            u_meta = getattr(response, "usage_metadata", None)
                            if u_meta:
                                parsed_u = extract_gemini_usage(u_meta)
                                if parsed_u.get("has_usage"):
                                    live_usage = parsed_u
                            server_content = response.server_content
                            if server_content and server_content.model_turn:
                                for part in server_content.model_turn.parts:
                                    if getattr(part, "inline_data", None) and part.inline_data.data:
                                        pcm_chunks.append(part.inline_data.data)
                            if server_content and server_content.turn_complete:
                                break

                    all_pcm = b"".join(pcm_chunks)
                    if all_pcm:
                        wav_bytes = pcm_to_wav(all_pcm, sample_rate=24000)
                        b64_audio = base64.b64encode(wav_bytes).decode("ascii")
                        audio_preview_url = f"data:audio/wav;base64,{b64_audio}"
                    else:
                        audio_preview_url = None

                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    audio_secs = len(all_pcm) / (24000 * 2) if all_pcm else 0.0
                    has_exact = bool(live_usage.get("has_usage"))
                    record_usage_background(
                        request_id=str(uuid.uuid4()),
                        user_id=acting_user_id,
                        channel="system",
                        capability="live_model",
                        operation="voice_preview",
                        provider="gemini",
                        model_id=live_model,
                        input_tokens=int(live_usage.get("input_tokens") or (0 if has_exact else max(1, len(test_phrase) // 4))),
                        output_tokens=int(live_usage.get("output_tokens") or 0),
                        cached_tokens=int(live_usage.get("cached_tokens") or 0),
                        thinking_tokens=int(live_usage.get("thinking_tokens") or 0),
                        audio_input_tokens=int(live_usage.get("audio_input_tokens") or 0),
                        audio_output_tokens=int(live_usage.get("audio_output_tokens") or (0 if has_exact else int(round(audio_secs * 25)))),
                        audio_duration_seconds=round(audio_secs, 3),
                        usage_source="provider_exact" if has_exact else "estimated_chars",
                        latency_ms=float(latency_ms),
                        status="success",
                    )
                    return ConnectionTestResponse(
                        success=True,
                        latency_ms=latency_ms,
                        message=f"Gemini Live WebSocket session active with voice '{live_voice}' ({live_model}).",
                        audio_preview=audio_preview_url,
                        capabilities_verified={
                            "provider": "gemini",
                            "mode": "live_websocket",
                            "model": live_model,
                            "voice_id": live_voice,
                            "thinking_level": thinking_level if "thinking" in live_model.lower() else "N/A",
                            "audio_preview": audio_preview_url
                        }
                    )
                except Exception as live_err:
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    logger.warning(f"Gemini Live connection test failed: {live_err}")
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=latency_ms,
                        message=f"Gemini Live WebSocket test error: {live_err}"
                    )
            elif cap_enum == CapabilityType.LLM:
                from google import genai
                client = genai.Client(api_key=api_key)
                # Non-mutating lightweight ping
                used_llm_model = model or "gemini-3.1-flash-lite"
                gen_res = await client.aio.models.generate_content(
                    model=used_llm_model,
                    contents="ping",
                    config={"max_output_tokens": 1}
                )
                u_meta = extract_gemini_usage(getattr(gen_res, "usage_metadata", None))
                has_exact = bool(u_meta.get("has_usage"))
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=acting_user_id,
                    channel="system",
                    capability="llm",
                    operation="connection_test",
                    provider="gemini",
                    model_id=used_llm_model,
                    input_tokens=int(u_meta.get("input_tokens") or (0 if has_exact else 1)),
                    output_tokens=int(u_meta.get("output_tokens") or (0 if has_exact else 1)),
                    cached_tokens=int(u_meta.get("cached_tokens") or 0),
                    thinking_tokens=int(u_meta.get("thinking_tokens") or 0),
                    usage_source="provider_exact" if has_exact else "estimated_chars",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                )
            elif cap_enum == CapabilityType.EMBEDDING:
                from google import genai
                client = genai.Client(api_key=api_key)
                used_emb_model = model or "text-embedding-004"
                _ = await client.aio.models.embed_content(
                    model=used_emb_model,
                    contents="ping"
                )
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=acting_user_id,
                    channel="system",
                    capability="embedding",
                    operation="connection_test",
                    provider="gemini",
                    model_id=used_emb_model,
                    input_tokens=1,
                    usage_source="estimated_chars",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                )
            elif cap_enum == CapabilityType.TTS:
                from google import genai
                client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
                raw_model = model or getattr(settings, "GEMINI_TTS_MODEL", None) or "gemini-3.8-flash-lite-tts"
                # Filter out non-TTS models (such as gemini-3.8-live-extended-thinking which only supports WebSocket bidiGenerateContent)
                if "live" in raw_model.lower():
                    logger.warning(f"Non-TTS Gemini model '{raw_model}' passed to TTS test. Auto-routing to 'gemini-3.8-flash-lite-tts'.")
                    tts_model = "gemini-3.8-flash-lite-tts"
                else:
                    tts_model = raw_model
                valid_gemini = {"kore", "puck", "leda", "fenrir", "aoede", "charon"}
                raw_voice = (payload.voice_id or "").strip()
                if raw_voice.lower() in valid_gemini:
                    tts_voice = next(v for v in ["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"] if v.lower() == raw_voice.lower())
                else:
                    tts_voice = resolve_tts_voice("gemini", tts_model, "en")[1]
                voice_name = tts_voice
                test_phrase = f"Hello! This is {voice_name} on {payload.provider}."
                try:
                    try:
                        res = await client.aio.interactions.create(
                            model=tts_model,
                            input=[{
                                "type": "user_input",
                                "content": [{
                                    "type": "text",
                                    "text": test_phrase,
                                    "annotations": [{
                                        "type": "speech_metadata",
                                        "style": "natural and conversational",
                                    }],
                                }],
                            }],
                            response_format={"type": "audio"},
                            generation_config={
                                "speech_config": [
                                    {"voice": tts_voice}
                                ]
                            },
                        )
                    except Exception as first_err:
                        # Some models (like 2.5-preview) don't support speech_metadata annotations
                        if "annotation" in str(first_err).lower() or "metadata" in str(first_err).lower() or "400" in str(first_err):
                            res = await client.aio.interactions.create(
                                model=tts_model,
                                input=[{
                                    "type": "user_input",
                                    "content": [{
                                        "type": "text",
                                        "text": test_phrase,
                                    }],
                                }],
                                response_format={"type": "audio"},
                                generation_config={
                                    "speech_config": [
                                        {"voice": tts_voice}
                                    ]
                                },
                            )
                        else:
                            raise
                    audio_data = getattr(getattr(res, "output_audio", None), "data", None)
                    if not audio_data:
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        return ConnectionTestResponse(
                            success=False,
                            latency_ms=latency_ms,
                            message=f"Gemini TTS returned no audio data for voice '{tts_voice}'."
                        )
                    if isinstance(audio_data, bytes):
                        b64_str = base64.b64encode(audio_data).decode("ascii")
                    else:
                        b64_str = str(audio_data)
                    audio_preview_url = f"data:audio/wav;base64,{b64_str}"
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    tts_u = extract_gemini_usage(getattr(res, "usage", None) or getattr(res, "usage_metadata", None))
                    has_exact = bool(tts_u.get("has_usage"))
                    raw_len = len(audio_data) if isinstance(audio_data, bytes) else int(len(str(audio_data)) * 0.75)
                    est_secs = raw_len / (24000 * 2) if raw_len > 0 else 0.0
                    record_usage_background(
                        request_id=str(uuid.uuid4()),
                        user_id=acting_user_id,
                        channel="system",
                        capability="tts",
                        operation="voice_preview",
                        provider="gemini",
                        model_id=tts_model,
                        input_tokens=int(tts_u.get("input_tokens") or (0 if has_exact else max(1, len(test_phrase) // 4))),
                        output_tokens=int(tts_u.get("output_tokens") or 0),
                        cached_tokens=int(tts_u.get("cached_tokens") or 0),
                        thinking_tokens=int(tts_u.get("thinking_tokens") or 0),
                        audio_output_tokens=int(tts_u.get("audio_output_tokens") or (0 if has_exact else int(round(est_secs * 25)))),
                        character_count=len(test_phrase),
                        audio_duration_seconds=round(est_secs, 3),
                        usage_source="provider_exact" if has_exact else "estimated_chars",
                        latency_ms=float(latency_ms),
                        status="success",
                    )
                    return ConnectionTestResponse(
                        success=True,
                        latency_ms=latency_ms,
                        message=f"Google Gemini TTS operational with voice '{tts_voice}' ({tts_model}).",
                        audio_preview=audio_preview_url,
                        capabilities_verified={
                            "provider": "gemini",
                            "model": tts_model,
                            "voice_id": tts_voice,
                            "audio_preview": audio_preview_url,
                        }
                    )
                except Exception as e:
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    error_msg = str(e)
                    logger.warning(f"Gemini TTS test failed for voice '{tts_voice}': {error_msg}")
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=latency_ms,
                        message=f"Gemini TTS error with voice '{tts_voice}': {error_msg}"
                    )
            else:
                # STT check: verify auth by checking live model endpoint
                from google import genai
                client = genai.Client(api_key=api_key)
                try:
                    _ = await client.aio.models.get(model="gemini-2.5-flash")
                except Exception:
                    _ = await client.aio.models.list(config={"page_size": 1})

            latency_ms = int((time.perf_counter() - t0) * 1000)
            return ConnectionTestResponse(
                success=True,
                latency_ms=latency_ms,
                message=f"Google Gemini connection verified successfully ({model or 'default'}).",
                capabilities_verified={"provider": "gemini", "model": model}
            )

        # 3. OpenAI, OpenRouter, CheaperInference
        if prov.id == "openai" and is_live_cap:
            return await test_openai_realtime_stream(
                api_key=api_key,
                base_url=base_url or getattr(settings, "OPENAI_REALTIME_BASE_URL", "") or settings.OPENAI_BASE_URL,
                model=model,
                voice_id=payload.voice_id,
                acting_user_id=acting_user_id,
            )

        async with httpx.AsyncClient(timeout=8.0) as client:
            headers = {"Authorization": f"Bearer {api_key}"}
            if prov.id == "openrouter":
                headers["HTTP-Referer"] = "https://voicerag.local"
                headers["X-Title"] = "VoiceRag"

            if cap_enum == CapabilityType.LLM:
                # Test minimal chat completion
                used_llm_model = model or "gpt-4o-mini"
                payload_json = {
                    "model": used_llm_model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1
                }
                resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload_json)
                if resp.status_code != 200:
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                        message=f"{prov.name} API returned error {resp.status_code}: {resp.text[:180]}"
                    )
                u_llm = extract_openai_usage(resp.json())
                has_exact = bool(u_llm.get("has_usage"))
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=acting_user_id,
                    channel="system",
                    capability="llm",
                    operation="connection_test",
                    provider=prov.id,
                    model_id=used_llm_model,
                    input_tokens=int(u_llm.get("input_tokens") or (0 if has_exact else 1)),
                    output_tokens=int(u_llm.get("output_tokens") or (0 if has_exact else 1)),
                    cached_tokens=int(u_llm.get("cached_tokens") or 0),
                    thinking_tokens=int(u_llm.get("thinking_tokens") or 0),
                    provider_cost_usd=u_llm.get("provider_cost_usd"),
                    usage_source="provider_exact" if has_exact else "estimated_chars",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                )
            elif cap_enum == CapabilityType.EMBEDDING:
                used_emb_model = model or "text-embedding-3-small"
                payload_json = {
                    "model": used_emb_model,
                    "input": "ping"
                }
                resp = await client.post(f"{base_url}/embeddings", headers=headers, json=payload_json)
                if resp.status_code != 200:
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                        message=f"{prov.name} API returned error {resp.status_code}: {resp.text[:180]}"
                    )
                resp_json = resp.json()
                usage = resp_json.get("usage") if isinstance(resp_json.get("usage"), dict) else {}
                in_tok = int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
                raw_cost = usage.get("cost")
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=acting_user_id,
                    channel="system",
                    capability="embedding",
                    operation="connection_test",
                    provider=prov.id,
                    model_id=used_emb_model,
                    input_tokens=in_tok if in_tok > 0 else 1,
                    provider_cost_usd=float(raw_cost) if isinstance(raw_cost, (int, float)) else None,
                    usage_source="provider_exact" if in_tok > 0 else "estimated_chars",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                )
            elif cap_enum == CapabilityType.TTS:
                tts_model = model or (prov.specs[CapabilityType.TTS].default_model if CapabilityType.TTS in prov.specs else "tts-1")
                raw_voice = (payload.voice_id or "").strip()

                if prov.id == "openai":
                    valid_openai = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
                    tts_voice = raw_voice.lower() if raw_voice.lower() in valid_openai else "alloy"
                    upstream_voice = tts_voice
                elif prov.id in ("cheaperinference", "cheaper_inference"):
                    if "gemini" in tts_model.lower():
                        valid_ci_gemini = {"kore", "puck", "leda", "fenrir", "aoede", "charon"}
                        tts_voice = next((v for v in ["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"] if v.lower() == raw_voice.lower()), "Kore")
                        upstream_voice = tts_voice
                    else:
                        valid_ci_openai = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
                        tts_voice = raw_voice.lower() if raw_voice.lower() in valid_ci_openai else "alloy"
                        upstream_voice = tts_voice
                elif prov.id == "openrouter":
                    m_key = tts_model.lower()
                    avail = _OPENROUTER_TTS_VOICES.get(m_key, [])
                    if raw_voice and raw_voice.strip():
                        tts_voice = raw_voice.strip()
                    elif avail:
                        tts_voice = avail[0]
                    elif "eleven" in m_key:
                        tts_voice = "george"
                    else:
                        tts_voice = "alloy"
                    upstream_voice = tts_voice
                else:
                    tts_voice = resolve_tts_voice(prov.id, tts_model, "en")[1]
                    upstream_voice = tts_voice

                voice_name = tts_voice
                test_phrase = f"Hello! This is {voice_name} on {payload.provider}."
                payload_json = {
                    "model": tts_model,
                    "input": test_phrase,
                    "voice": upstream_voice,
                    "response_format": "mp3",
                }
                resp = await client.post(f"{base_url}/audio/speech", headers=headers, json=payload_json)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 200:
                    content_bytes = resp.content
                    ctype = resp.headers.get("content-type", "").lower()
                    if "mpeg" in ctype or "mp3" in ctype or content_bytes.startswith(b"ID3") or (len(content_bytes) > 2 and content_bytes[0] == 0xFF and (content_bytes[1] & 0xE0) == 0xE0):
                        mime_prefix = "data:audio/mpeg;base64,"
                        b64_str = base64.b64encode(content_bytes).decode("ascii")
                    elif "wav" in ctype or content_bytes.startswith(b"RIFF"):
                        mime_prefix = "data:audio/wav;base64,"
                        b64_str = base64.b64encode(content_bytes).decode("ascii")
                    elif "ogg" in ctype or content_bytes.startswith(b"OggS"):
                        mime_prefix = "data:audio/ogg;base64,"
                        b64_str = base64.b64encode(content_bytes).decode("ascii")
                    else:
                        wav_bytes = pcm_to_wav(content_bytes, sample_rate=24000, channels=1, sample_width=2)
                        mime_prefix = "data:audio/wav;base64,"
                        b64_str = base64.b64encode(wav_bytes).decode("ascii")
                    audio_preview_url = f"{mime_prefix}{b64_str}"
                    record_usage_background(
                        request_id=str(uuid.uuid4()),
                        user_id=acting_user_id,
                        channel="system",
                        capability="tts",
                        operation="voice_preview",
                        provider=prov.id,
                        model_id=tts_model,
                        character_count=len(test_phrase),
                        usage_source="provider_exact",
                        latency_ms=float(latency_ms),
                        status="success",
                    )
                    return ConnectionTestResponse(
                        success=True,
                        latency_ms=latency_ms,
                        message=f"{prov.name} TTS operational with voice '{tts_voice}' ({tts_model}).",
                        audio_preview=audio_preview_url,
                        capabilities_verified={
                            "provider": prov.id,
                            "model": tts_model,
                            "voice_id": tts_voice,
                            "audio_preview": audio_preview_url,
                        }
                    )
                else:
                    error_detail = resp.text
                    try:
                        err_json = resp.json()
                        if "error" in err_json:
                            if isinstance(err_json["error"], dict) and "message" in err_json["error"]:
                                error_detail = err_json["error"]["message"]
                            elif isinstance(err_json["error"], str):
                                error_detail = err_json["error"]
                    except Exception:
                        pass
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=latency_ms,
                        message=f"{prov.name} TTS error ({resp.status_code}): {error_detail}"
                    )
            else:
                # STT: check /models endpoint authentication
                resp = await client.get(f"{base_url}/models", headers=headers)
                if resp.status_code not in (200, 201):
                    return ConnectionTestResponse(
                        success=False,
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                        message=f"{prov.name} Auth check failed with status {resp.status_code}: {resp.text[:180]}"
                    )

        latency_ms = int((time.perf_counter() - t0) * 1000)
        return ConnectionTestResponse(
            success=True,
            latency_ms=latency_ms,
            message=f"{prov.name} connection successful ({model or 'default'}).",
            capabilities_verified={"provider": prov.id, "model": model}
        )

    except Exception as e:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        logger.error(f"Connection test failed for {prov.id}/{payload.capability}: {e}")
        return ConnectionTestResponse(
            success=False,
            latency_ms=latency_ms,
            message=f"Connection test failed: {str(e)}"
        )


async def test_openai_realtime_stream(
    *,
    api_key: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    voice_id: Optional[str] = None,
    acting_user_id: Optional[str] = None,
) -> ConnectionTestResponse:
    """Tests OpenAI Realtime GA WebSocket handshake + short audio synthesis."""
    import asyncio
    import json
    import aiohttp
    from livekit.agents.llm._realtime.openai import process_base_url
    from app.voice.openai_realtime import OPENAI_REALTIME_MODELS, OPENAI_REALTIME_VOICES

    t0 = time.perf_counter()
    rt_model = (model or getattr(settings, "OPENAI_REALTIME_MODEL", None) or "gpt-realtime-2.1-mini").strip()
    if rt_model not in OPENAI_REALTIME_MODELS:
        rt_model = "gpt-realtime-2.1-mini"
    raw_voice = (voice_id or getattr(settings, "OPENAI_REALTIME_VOICE", None) or "marin").strip().lower()
    rt_voice = raw_voice if raw_voice in OPENAI_REALTIME_VOICES else "marin"

    eff_base = (base_url or getattr(settings, "OPENAI_REALTIME_BASE_URL", None) or settings.OPENAI_BASE_URL or "https://api.openai.com/v1").strip()
    ws_url = process_base_url(eff_base, rt_model)
    test_phrase = f"Hello! This is {rt_voice} testing OpenAI Realtime."

    pcm_chunks: List[bytes] = []
    usage_obj: Dict[str, Any] = {}
    headers = {"Authorization": f"Bearer {api_key}"}

    try:
        timeout = aiohttp.ClientTimeout(total=20.0)
        async with aiohttp.ClientSession(timeout=timeout) as http_sess:
            async with http_sess.ws_connect(ws_url, headers=headers) as ws:
                await ws.send_json(
                    {
                        "type": "session.update",
                        "session": {
                            "type": "realtime",
                            "model": rt_model,
                            "output_modalities": ["audio"],
                            "audio": {
                                "output": {
                                    "format": {"type": "audio/pcm", "rate": 24000},
                                    "voice": rt_voice,
                                }
                            },
                        },
                    }
                )
                await ws.send_json(
                    {
                        "type": "response.create",
                        "response": {
                            "output_modalities": ["audio"],
                            "instructions": f"Say exactly: {test_phrase}",
                        },
                    }
                )
                while True:
                    msg = await asyncio.wait_for(ws.receive(), timeout=15.0)
                    if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        continue
                    ev = json.loads(msg.data)
                    ev_type = ev.get("type", "")
                    if ev_type in ("response.output_audio.delta", "response.audio.delta"):
                        delta_b64 = ev.get("delta")
                        if delta_b64:
                            pcm_chunks.append(base64.b64decode(delta_b64))
                    elif ev_type == "error":
                        err = ev.get("error") or {}
                        err_msg = err.get("message") if isinstance(err, dict) else str(err)
                        return ConnectionTestResponse(
                            success=False,
                            latency_ms=int((time.perf_counter() - t0) * 1000),
                            message=f"OpenAI Realtime error: {err_msg or 'Unknown error'}",
                        )
                    elif ev_type == "response.done":
                        resp = ev.get("response") or {}
                        if resp.get("status") == "failed":
                            err_det = ((resp.get("status_details") or {}).get("error") or {}).get("message")
                            return ConnectionTestResponse(
                                success=False,
                                latency_ms=int((time.perf_counter() - t0) * 1000),
                                message=f"OpenAI Realtime response failed: {err_det or 'unknown'}",
                            )
                        usage_obj = resp.get("usage") or {}
                        break

        all_pcm = b"".join(pcm_chunks)
        audio_preview_url = (
            f"data:audio/wav;base64,{base64.b64encode(pcm_to_wav(all_pcm, sample_rate=24000)).decode('ascii')}"
            if all_pcm
            else None
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        audio_secs = len(all_pcm) / (24000 * 2) if all_pcm else 0.0

        in_det = usage_obj.get("input_token_details") or {}
        out_det = usage_obj.get("output_token_details") or {}
        cached_det = in_det.get("cached_tokens_details") or {}
        raw_in = int(usage_obj.get("input_tokens") or 0)
        raw_out = int(usage_obj.get("output_tokens") or 0)
        audio_in = int(in_det.get("audio_tokens") or 0)
        text_in = int(in_det.get("text_tokens") or max(0, raw_in - audio_in))
        audio_out = int(out_det.get("audio_tokens") or 0)
        text_out = int(out_det.get("text_tokens") or max(0, raw_out - audio_out))
        cached_in = int(in_det.get("cached_tokens") or 0)
        cached_text_in = int(cached_det.get("text_tokens") or 0) if cached_det else None
        cached_audio_in = int(cached_det.get("audio_tokens") or 0) if cached_det else None
        has_exact = bool(usage_obj)

        record_usage_background(
            request_id=str(uuid.uuid4()),
            user_id=acting_user_id,
            channel="system",
            capability="live_model",
            operation="voice_preview",
            provider="openai",
            model_id=rt_model,
            input_tokens=text_in if has_exact else max(1, len(test_phrase) // 4),
            output_tokens=text_out,
            cached_tokens=cached_in,
            cached_text_tokens=cached_text_in,
            cached_audio_tokens=cached_audio_in,
            audio_input_tokens=audio_in,
            audio_output_tokens=audio_out if has_exact else int(round(audio_secs * 25)),
            audio_duration_seconds=round(audio_secs, 3),
            usage_source="provider_exact" if has_exact else "estimated_chars",
            latency_ms=float(latency_ms),
            status="success",
            metadata_json=usage_obj,
        )
        return ConnectionTestResponse(
            success=True,
            latency_ms=latency_ms,
            message=f"OpenAI Realtime WebSocket session active with voice '{rt_voice}' ({rt_model}).",
            audio_preview=audio_preview_url,
            capabilities_verified={
                "provider": "openai",
                "mode": "realtime_websocket",
                "model": rt_model,
                "voice_id": rt_voice,
                "audio_preview": audio_preview_url,
            },
        )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        logger.warning(f"OpenAI Realtime connection test failed: {exc}")
        return ConnectionTestResponse(
            success=False,
            latency_ms=latency_ms,
            message=f"OpenAI Realtime WebSocket test error: {exc}",
        )
