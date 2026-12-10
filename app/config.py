import os
from pathlib import Path
from typing import Optional, Tuple, List, Any, Dict
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def resolve_data_dir() -> Optional[Path]:
    """Return resolved VOICERAG_DATA_DIR when running in separated/portable data mode, else None."""
    raw = (os.environ.get("VOICERAG_DATA_DIR") or "").strip()
    return Path(raw).resolve() if raw else None


def resolve_env_file_path() -> str:
    """Resolve the active .env file path (VOICERAG_ENV_FILE > VOICERAG_DATA_DIR/.env > PROJECT_ROOT/.env)."""
    explicit = (os.environ.get("VOICERAG_ENV_FILE") or "").strip()
    if explicit:
        return str(Path(explicit).resolve())
    data_dir = resolve_data_dir()
    if data_dir is not None:
        return str(data_dir / ".env")
    return str(PROJECT_ROOT / ".env")


def resolve_config_version_path() -> str:
    """Resolve the active .config_version.json IPC marker path."""
    data_dir = resolve_data_dir()
    if data_dir is not None:
        return str(data_dir / ".config_version.json")
    return str(PROJECT_ROOT / ".config_version.json")


def _data_dir_sqlite_url(filename: str, dev_default: str) -> str:
    data_dir = resolve_data_dir()
    if data_dir is None:
        return dev_default
    db_path = (data_dir / "data" / filename).resolve()
    return f"sqlite:///{db_path.as_posix()}"


def _data_dir_subpath(rel_parts: Tuple[str, ...], dev_default: str) -> str:
    data_dir = resolve_data_dir()
    if data_dir is None:
        return dev_default
    return str(data_dir.joinpath(*rel_parts).resolve())


def _default_fastembed_cache_dir() -> Path:
    explicit = (os.environ.get("FASTEMBED_CACHE_DIR") or "").strip()
    if explicit:
        return Path(explicit).resolve()
    return PROJECT_ROOT / ".models_cache" / "fastembed"

# Canonical certified voices per family
GEMINI_VOICES: Dict[str, str] = {
    "kore": "Kore",
    "puck": "Puck",
    "leda": "Leda",
    "fenrir": "Fenrir",
    "aoede": "Aoede",
    "charon": "Charon",
}

OPENAI_VOICES: Dict[str, str] = {
    "alloy": "alloy",
    "echo": "echo",
    "fable": "fable",
    "onyx": "onyx",
    "nova": "nova",
    "shimmer": "shimmer",
    "ash": "ash",
    "sage": "sage",
    "coral": "coral",
}

ELEVENLABS_VOICES: Dict[str, str] = {
    "george": "george",
    "rachel": "rachel",
    "adam": "adam",
    "alice": "alice",
    "bella": "bella",
    "bill": "bill",
    "brian": "brian",
    "callum": "callum",
    "charlie": "charlie",
    "charlotte": "charlotte",
    "chris": "chris",
    "daniel": "daniel",
    "eric": "eric",
    "jessica": "jessica",
    "laura": "laura",
    "lauren": "lauren",
    "liam": "liam",
    "lily": "lily",
    "matilda": "matilda",
    "river": "river",
    "sarah": "sarah",
    "will": "will",
    "21m00tcm4tlvdq8ikwam": "rachel",
    "jbfqncbsd6rmkjvdrzzb": "george",
}

FAMILY_DEFAULTS: Dict[str, Dict[str, str]] = {
    "gemini": {"en": "Kore", "hi": "Puck", "ar": "Leda", "default": "Kore"},
    "openai": {"en": "alloy", "hi": "nova", "ar": "sage", "default": "alloy"},
    "elevenlabs": {"en": "george", "hi": "rachel", "ar": "george", "default": "george"},
    "openrouter_dynamic": {"en": "default", "hi": "default", "ar": "default", "default": "default"},
}


def resolve_tts_voice(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    language: Optional[str] = None,
    config: Optional[Any] = None,
    *,
    lang: Optional[str] = None,
    requested_voice: Optional[str] = None,
    **kwargs
) -> Tuple[str, str, bool]:
    """
    Canonical voice resolver for VoiceRag.
    Resolves (requested_voice_id, effective_voice_id, fallback_applied).

    Handles language mapping (EN, HI, AR) across Gemini, OpenAI, OpenRouter,
    and CheaperInference without split-brain ambiguity.
    """
    p_norm = (provider or "").lower().replace("-", "").replace("_", "")
    m_norm = (model or "").lower().strip()
    l_norm = (lang or language or "en").lower().strip()

    # 1. Determine target language category: en | hi | ar
    if any(h in l_norm for h in ("hi", "hin", "hinglish", "urdu")):
        lang_cat = "hi"
    elif any(a in l_norm for a in ("ar", "ara", "arabic", "gulf", "qatari")):
        lang_cat = "ar"
    else:
        lang_cat = "en"

    # 2. Determine voice family
    if p_norm == "openai":
        family = "openai"
        valid_map = OPENAI_VOICES
    elif p_norm == "gemini":
        family = "gemini"
        valid_map = GEMINI_VOICES
    elif p_norm == "openrouter":
        if "elevenlabs" in m_norm or "eleven" in m_norm:
            family = "elevenlabs"
            valid_map = ELEVENLABS_VOICES
        elif "openai" in m_norm or "tts-1" in m_norm:
            family = "openai"
            valid_map = OPENAI_VOICES
        elif "gemini" in m_norm:
            family = "gemini"
            valid_map = GEMINI_VOICES
        else:
            family = "openrouter_dynamic"
            valid_map = {}
    elif "elevenlabs" in m_norm or "eleven" in m_norm:
        family = "elevenlabs"
        valid_map = ELEVENLABS_VOICES
    elif "gemini" in m_norm:
        family = "gemini"
        valid_map = GEMINI_VOICES
    elif "tts" in m_norm or "openai" in m_norm:
        family = "openai"
        valid_map = OPENAI_VOICES
    else:
        family = "openai"
        valid_map = OPENAI_VOICES

    family_defs = FAMILY_DEFAULTS[family]
    canonical_default = family_defs.get(lang_cat, family_defs["default"])

    # 2.5. Dedicated handling for Gemini Multimodal Live API
    cfg_obj = config if (config is not None and not isinstance(config, str)) else settings
    def get_val(k: str) -> str:
        if isinstance(cfg_obj, dict):
            return str(cfg_obj.get(k, "") or "")
        return str(getattr(cfg_obj, k, "") or "")

    if "live" in m_norm:
        if lang_cat == "hi":
            cand_live = requested_voice or get_val("TTS_VOICE_HI") or get_val("GEMINI_TTS_VOICE_HI") or "Fenrir"
        elif lang_cat == "ar":
            cand_live = requested_voice or get_val("TTS_VOICE_AR") or get_val("GEMINI_TTS_VOICE_AR") or "Aoede"
        else:
            cand_live = requested_voice or (config if isinstance(config, str) and config.strip() else None) or get_val("GEMINI_LIVE_VOICE") or get_val("TTS_VOICE_EN") or get_val("GEMINI_TTS_VOICE_EN") or "Charon"
        eff_live = GEMINI_VOICES.get(cand_live.lower(), "Charon")
        return (cand_live, eff_live, cand_live.lower() not in GEMINI_VOICES)

    # 3. Determine requested voice candidate
    requested_voice_candidate = (requested_voice or "").strip()

    if not requested_voice_candidate:
        if isinstance(config, str) and config.strip():
            requested_voice_candidate = config.strip()
        else:

            if lang_cat == "hi":
                # 1. Canonical key: TTS_VOICE_HI
                requested_voice_candidate = get_val("TTS_VOICE_HI")
                # 2. Provider-specific legacy keys
                if not requested_voice_candidate:
                    if p_norm == "gemini" or family == "gemini":
                        requested_voice_candidate = get_val("GEMINI_TTS_VOICE_HI")
                    elif family == "elevenlabs":
                        requested_voice_candidate = get_val("TTS_HINGLISH_VOICE")

            elif lang_cat == "ar":
                # 1. Canonical key: TTS_VOICE_AR
                requested_voice_candidate = get_val("TTS_VOICE_AR")
                # 2. Provider-specific legacy keys
                if not requested_voice_candidate:
                    if p_norm == "gemini" or family == "gemini":
                        requested_voice_candidate = get_val("GEMINI_TTS_VOICE_AR")

            else:  # en
                cand_gen = get_val("TTS_VOICE")
                cand_en = get_val("TTS_VOICE_EN")
                gemini_en = get_val("GEMINI_TTS_VOICE_EN")
                openrouter_voice = get_val("OPENROUTER_TTS_VOICE")
                default_v = get_val("GEMINI_TTS_DEFAULT_VOICE") or canonical_default

                # Canonical key TTS_VOICE takes strict precedence over provider-specific / legacy keys
                if cand_gen:
                    requested_voice_candidate = cand_gen
                elif p_norm == "gemini" or family == "gemini":
                    requested_voice_candidate = gemini_en or cand_en or default_v
                elif p_norm == "openrouter" or family == "elevenlabs":
                    requested_voice_candidate = openrouter_voice or cand_en or default_v
                else:
                    requested_voice_candidate = cand_en or default_v

    # If no candidate was requested in config/env, default to canonical default
    if not requested_voice_candidate:
        requested_voice_candidate = canonical_default

    # 4. Check if requested voice is valid in this family
    req_clean = requested_voice_candidate.strip().lower()
    if req_clean in valid_map:
        effective_voice = valid_map[req_clean]
        fallback_applied = False
    elif p_norm == "openrouter" and req_clean:
        if family == "elevenlabs" and req_clean in OPENAI_VOICES:
            effective_voice = canonical_default
            fallback_applied = True
        elif family == "openai" and (req_clean in GEMINI_VOICES or req_clean in ELEVENLABS_VOICES):
            effective_voice = canonical_default
            fallback_applied = True
        elif family == "gemini" and (req_clean in OPENAI_VOICES or req_clean in ELEVENLABS_VOICES):
            effective_voice = canonical_default
            fallback_applied = True
        elif family in ("elevenlabs", "openai", "gemini"):
            # Known fixed voice set on OpenRouter model (e.g. ElevenLabs), unknown voice must fall back!
            effective_voice = canonical_default
            fallback_applied = True
        else:
            effective_voice = requested_voice_candidate.strip()
            fallback_applied = False
    elif family == "openrouter_dynamic" and req_clean:
        # OpenRouter supports diverse multi-provider model voices (qwen, kokoro, deepgram, heygen, mistral, mai, etc.)
        effective_voice = requested_voice_candidate.strip()
        fallback_applied = False
    else:
        effective_voice = canonical_default
        fallback_applied = True

    return requested_voice_candidate, effective_voice, fallback_applied


class Settings(BaseSettings):
    # Admin Control Plane & RBAC
    ADMIN_PASSWORD: str = "admin123"
    ADMIN_SESSION_SECRET: str = "voicerag_secret_admin_session_key_2026"

    # Production RBAC V3 Configuration
    APP_ENV: str = "development"
    AUTH_DB_URL: str = Field(
        default_factory=lambda: _data_dir_sqlite_url("voicerag_auth.db", "sqlite:///./data/voicerag_auth.db")
    )
    JWT_SECRET: str = ""
    COOKIE_SECURE: bool = False
    APP_BASE_URL: str = "http://127.0.0.1:3000"
    ALLOWED_ORIGINS: str = "http://127.0.0.1:3000,http://localhost:3000"
    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    CSRF_PROTECTION_ENABLED: bool = True

    @property
    def is_production(self) -> bool:
        return (self.APP_ENV or "development").strip().lower() in ("prod", "production")

    @property
    def allowed_origins_list(self) -> List[str]:
        raw = (self.ALLOWED_ORIGINS or "").strip()
        if not raw:
            return []
        return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]

    def validate_security_config(self) -> None:
        """Validate critical security settings at startup. Never silently allow insecure production defaults."""
        origins = self.allowed_origins_list
        if "*" in origins:
            raise RuntimeError("ALLOWED_ORIGINS must never contain wildcard '*' when credentialed cookies are enabled.")

        jwt_secret = (self.JWT_SECRET or "").strip()
        weak_secrets = {
            "",
            "secret",
            "changeme",
            "voicerag_secret_admin_session_key_2026",
            "<GENERATE_64_CHARACTER_RANDOM_HEX_SECRET>",
        }
        if self.is_production:
            if jwt_secret in weak_secrets or len(jwt_secret) < 32:
                raise RuntimeError("Production startup blocked: JWT_SECRET must be at least 32 characters and cryptographically random.")
            if not self.COOKIE_SECURE:
                raise RuntimeError("Production startup blocked: COOKIE_SECURE must be true over HTTPS.")
            if not origins:
                raise RuntimeError("Production startup blocked: ALLOWED_ORIGINS must explicitly list allowed browser origins.")
        else:
            if not jwt_secret or jwt_secret in weak_secrets:
                raise RuntimeError("JWT_SECRET is missing or uses a forbidden placeholder. Generate one with secrets.token_hex(32).")

    # OpenRouter LLM / Embedding configuration (Primary upstream routing)
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_CHAT_MODEL: str = "meta-llama/llama-3.1-8b-instruct"
    OPENROUTER_FAST_MODEL: str = "meta-llama/llama-3.1-8b-instruct"
    OPENROUTER_EMBEDDING_MODEL: str = "text-embedding-3-small"

    # OpenAI API Configuration
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_CHAT_MODEL: str = "gpt-4o-mini"
    OPENAI_FAST_MODEL: str = "gpt-4o-mini"

    # Routing Mode: "manual" | "smart_router" | "openrouter_auto"
    ROUTING_MODE: str = "smart_router"

    # Embedding Provider: "local" | "gemini" | "openai"
    EMBEDDING_PROVIDER: str = "local"

    # Voice Provider override ("disabled" | "gemini" | "openrouter" | "openai" | None)
    VOICE_PROVIDER: Optional[str] = None

    # Local LLM & Offline RAG Configuration
    LOCAL_LLM_URL: str = "http://127.0.0.1:11434"
    LOCAL_LLM_API_KEY: str = ""
    LOCAL_LLM_MODEL: str = ""
    LOCAL_CHAT_RUNTIME: str = "ollama"
    LOCAL_DISABLE_THINKING: bool = True
    LOCAL_SCRUB_THINK_TAGS: bool = True
    LOCAL_MAX_TOKENS: int = 200
    LOCAL_NUM_CTX: int = 4096

    OFFLINE_EMBED_MODEL: str = "qwen3-embedding:0.6b"
    OFFLINE_RERANK_ENABLED: bool = True
    OFFLINE_RERANK_MODEL: str = "BAAI/bge-reranker-v2-m3"
    OFFLINE_RERANK_THRESHOLD: float = 0.35
    OFFLINE_QDRANT_PATH: str = Field(
        default_factory=lambda: _data_dir_subpath(("qdrant_local_db",), "./qdrant_local_db")
    )

    # Provider Selection: "gemini" | "openai" | "openrouter" | "cheaper_inference"
    STT_PROVIDER: str = "gemini"
    TTS_PROVIDER: str = "openai"

    # Google Gemini API configuration
    GEMINI_API_KEY: str = ""
    GEMINI_STT_MODEL: str = "gemini-3.5-transcribe-live"
    GEMINI_TTS_MODEL: str = "gemini-3.8-flash-lite-tts"

    # Gemini Configurable Voice Mapping System (Verified prebuilt voices)
    GEMINI_TTS_VOICE_EN: str = "Kore"
    GEMINI_TTS_VOICE_HI: str = "Puck"
    GEMINI_TTS_VOICE_AR: str = "Leda"
    GEMINI_TTS_DEFAULT_VOICE: str = "Kore"

    # Canonical Voice Engine Architecture ("modular_tts" | "gemini_live" | "openai_realtime")
    VOICE_ENGINE_MODE: str = ""

    # Legacy Gemini Live flags (mapped automatically to VOICE_ENGINE_MODE when unset)
    VOICE_MODE: str = "standard"  # "standard" | "gemini_live"
    GEMINI_LIVE_MODEL: str = "gemini-3.8-live"
    GEMINI_LIVE_VOICE: str = "Charon"
    GEMINI_LIVE_THINKING_LEVEL: str = "LOW"
    GEMINI_LIVE_SYSTEM_INSTRUCTION: str = ""
    GEMINI_LIVE_ENABLED: bool = False

    # OpenAI Realtime Live API Configuration (Provider-independent of LLM_PROVIDER)
    OPENAI_REALTIME_MODEL: str = "gpt-realtime-2.1-mini"
    OPENAI_REALTIME_VOICE: str = "marin"
    OPENAI_REALTIME_VAD_MODE: str = "semantic_vad"
    OPENAI_REALTIME_VAD_EAGERNESS: str = "auto"
    OPENAI_REALTIME_BASE_URL: str = ""

    # LLM Provider selection: "gemini" | "openrouter" | "openai"
    LLM_PROVIDER: str = "gemini"
    GEMINI_CHAT_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_FAST_MODEL: str = "gemini-3.1-flash-lite"

    # CheaperInference & Audio Cascade configuration
    CHEAPER_INFERENCE_API_KEY: str = ""
    CHEAPER_INFERENCE_BASE_URL: str = "https://api.cheaperinference.com/v1"
    CHEAPER_INFERENCE_MODEL: str = "deepseek-v4-flash-0731"

    # STT / TTS configuration (Used as secondary fallback or custom override)
    STT_API_KEY: str = ""
    STT_BASE_URL: str = ""
    STT_MODEL: str = "whisper-1"

    TTS_API_KEY: str = ""
    TTS_BASE_URL: str = ""
    TTS_MODEL: str = "gemini-3.8-flash-lite-tts"
    TTS_VOICE: str = "Kore"
    TTS_VOICE_EN: str = ""
    TTS_VOICE_HI: str = ""
    TTS_VOICE_AR: str = ""
    TTS_HINGLISH_MODEL: str = "eleven-multilingual-v2"
    TTS_HINGLISH_VOICE: str = "rachel"

    # LLM / Embedding provider overrides (Secondary fallback when OpenRouter key is absent)
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    LLM_CHAT_MODEL: str = "meta-llama/llama-3.1-8b-instruct"
    LLM_FAST_MODEL: str = "meta-llama/llama-3.1-8b-instruct"

    EMBEDDING_API_KEY: str = ""
    EMBEDDING_BASE_URL: str = ""
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"

    OPENROUTER_STT_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_STT_MODEL: str = "openai/gpt-4o-mini-transcribe"
    OPENROUTER_TTS_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_TTS_MODEL: str = "elevenlabs/eleven-v4-turbo"
    OPENROUTER_TTS_VOICE: str = "george"

    OPENAI_TTS_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_TTS_MODEL: str = "tts-1"
    OPENAI_TTS_VOICE: str = "alloy"

    @property
    def effective_stt_provider(self) -> str:
        prov = (self.STT_PROVIDER or "gemini").lower().strip()
        if prov == "gemini" and self.GEMINI_API_KEY:
            return "gemini"
        elif prov in ("cheaper_inference", "cheaperinference") and (self.CHEAPER_INFERENCE_API_KEY or self.STT_API_KEY):
            return "cheaperinference"
        elif prov == "openrouter" and self.OPENROUTER_API_KEY:
            return "openrouter"
        elif prov == "openai" and (self.OPENAI_API_KEY or self.STT_API_KEY):
            return "openai"
        # Fallback to configured keys
        if self.GEMINI_API_KEY:
            return "gemini"
        if self.OPENAI_API_KEY:
            return "openai"
        if self.OPENROUTER_API_KEY:
            return "openrouter"
        if self.CHEAPER_INFERENCE_API_KEY:
            return "cheaperinference"
        return "cheaperinference" if prov in ("cheaper_inference", "cheaperinference") else prov

    @property
    def effective_stt_api_key(self) -> str:
        if self.STT_API_KEY:
            return self.STT_API_KEY
        prov = self.effective_stt_provider
        if prov == "gemini":
            return self.GEMINI_API_KEY
        if prov in ("cheaperinference", "cheaper_inference"):
            return self.CHEAPER_INFERENCE_API_KEY
        if prov == "openai":
            return self.OPENAI_API_KEY or self.CHEAPER_INFERENCE_API_KEY
        if prov == "openrouter":
            return self.OPENROUTER_API_KEY
        return self.OPENAI_API_KEY or self.OPENROUTER_API_KEY or self.CHEAPER_INFERENCE_API_KEY

    @property
    def effective_stt_base_url(self) -> str:
        if self.STT_BASE_URL:
            return self.STT_BASE_URL
        prov = self.effective_stt_provider
        if prov in ("cheaperinference", "cheaper_inference"):
            return self.CHEAPER_INFERENCE_BASE_URL
        if prov == "openrouter":
            if self.OPENROUTER_STT_BASE_URL and "cheaperinference" not in self.OPENROUTER_STT_BASE_URL.lower():
                return self.OPENROUTER_STT_BASE_URL
            return self.OPENROUTER_BASE_URL
        if prov == "openai":
            return self.OPENAI_BASE_URL
        return ""

    @property
    def is_openrouter_stt(self) -> bool:
        return "openrouter.ai" in self.effective_stt_base_url.lower()

    @property
    def effective_stt_model(self) -> str:
        if self.effective_stt_provider == "gemini":
            return self.GEMINI_STT_MODEL or "gemini-3.5-transcribe-live"
        if self.is_openrouter_stt:
            if self.OPENROUTER_STT_MODEL and self.OPENROUTER_STT_MODEL != "whisper-1":
                return self.OPENROUTER_STT_MODEL
            return "openai/gpt-4o-mini-transcribe"
        return self.STT_MODEL or "whisper-1"

    @property
    def effective_tts_provider(self) -> str:
        prov = (self.TTS_PROVIDER or "openai").lower().strip()
        if prov == "gemini" and self.GEMINI_API_KEY:
            return "gemini"
        elif prov in ("cheaper_inference", "cheaperinference") and (self.CHEAPER_INFERENCE_API_KEY or self.TTS_API_KEY):
            return "cheaperinference"
        elif prov == "openrouter" and self.OPENROUTER_API_KEY:
            return "openrouter"
        elif prov == "openai" and (self.OPENAI_API_KEY or self.TTS_API_KEY):
            return "openai"
        # Fallback to configured keys
        if self.GEMINI_API_KEY:
            return "gemini"
        if self.OPENAI_API_KEY:
            return "openai"
        if self.OPENROUTER_API_KEY:
            return "openrouter"
        if self.CHEAPER_INFERENCE_API_KEY:
            return "cheaperinference"
        return "cheaperinference" if prov in ("cheaper_inference", "cheaperinference") else prov

    @property
    def effective_tts_api_key(self) -> str:
        prov = self.effective_tts_provider
        if prov == "gemini":
            return self.GEMINI_API_KEY
        if prov == "openrouter":
            return self.OPENROUTER_API_KEY
        if prov in ("cheaperinference", "cheaper_inference"):
            return self.CHEAPER_INFERENCE_API_KEY or self.TTS_API_KEY
        if prov == "openai":
            if self.OPENAI_API_KEY:
                return self.OPENAI_API_KEY
            if self.TTS_API_KEY and not self.TTS_API_KEY.startswith("ci_") and not self.TTS_API_KEY.startswith("sk-or-"):
                return self.TTS_API_KEY
            return self.OPENAI_API_KEY
        return self.OPENROUTER_API_KEY or self.CHEAPER_INFERENCE_API_KEY or self.OPENAI_API_KEY

    @property
    def effective_tts_base_url(self) -> str:
        prov = self.effective_tts_provider
        if prov == "openrouter":
            return self.OPENROUTER_TTS_BASE_URL or self.OPENROUTER_BASE_URL or "https://openrouter.ai/api/v1"
        if prov in ("cheaperinference", "cheaper_inference"):
            return self.CHEAPER_INFERENCE_BASE_URL or self.TTS_BASE_URL or "https://api.cheaperinference.com/v1"
        if prov == "openai":
            if self.OPENAI_TTS_BASE_URL and "cheaperinference" not in self.OPENAI_TTS_BASE_URL.lower():
                return self.OPENAI_TTS_BASE_URL
            if self.OPENAI_BASE_URL and "cheaperinference" not in self.OPENAI_BASE_URL.lower():
                return self.OPENAI_BASE_URL
            return "https://api.openai.com/v1"
        return self.TTS_BASE_URL or ""

    @property
    def effective_voice_engine_mode(self) -> str:
        explicit = (getattr(self, "VOICE_ENGINE_MODE", "") or "").lower().strip()
        if explicit in ("modular_tts", "gemini_live", "openai_realtime"):
            return explicit
        if explicit == "standard":
            return "modular_tts"
        legacy_mode = (getattr(self, "VOICE_MODE", "standard") or "standard").lower().strip()
        if legacy_mode == "openai_realtime":
            return "openai_realtime"
        if legacy_mode == "gemini_live":
            return "gemini_live"
        enabled = getattr(self, "GEMINI_LIVE_ENABLED", False)
        if enabled is True or str(enabled).lower().strip() in ("true", "1", "yes", "on"):
            return "gemini_live"
        return "modular_tts"

    @property
    def is_gemini_live_active(self) -> bool:
        return self.effective_voice_engine_mode == "gemini_live" and bool(self.GEMINI_API_KEY)

    @property
    def is_openai_realtime_active(self) -> bool:
        return self.effective_voice_engine_mode == "openai_realtime" and bool(self.OPENAI_API_KEY)

    @property
    def is_live_voice_active(self) -> bool:
        return self.is_gemini_live_active or self.is_openai_realtime_active

    @property
    def is_openrouter_tts(self) -> bool:
        return self.effective_tts_provider == "openrouter" or "openrouter.ai" in self.effective_tts_base_url.lower()

    @property
    def effective_tts_model(self) -> str:
        prov = self.effective_tts_provider
        if prov == "gemini":
            if self.is_gemini_live_active:
                return self.GEMINI_LIVE_MODEL or "gemini-3.8-live"
            for cand in (self.TTS_MODEL, self.GEMINI_TTS_MODEL):
                if cand and "gemini" in cand.lower() and "eleven" not in cand.lower() and "openai" not in cand.lower() and "live" not in cand.lower():
                    return cand
            if self.GEMINI_TTS_MODEL and "eleven" not in self.GEMINI_TTS_MODEL.lower() and "openai" not in self.GEMINI_TTS_MODEL.lower() and "live" not in self.GEMINI_TTS_MODEL.lower():
                return self.GEMINI_TTS_MODEL
            return "gemini-3.8-flash-lite-tts"
        if prov == "openrouter":
            if self.OPENROUTER_TTS_MODEL:
                return self.OPENROUTER_TTS_MODEL
            if self.TTS_MODEL and ("/" in self.TTS_MODEL or "eleven" in self.TTS_MODEL.lower() or "tts" in self.TTS_MODEL.lower()):
                return self.TTS_MODEL
            return "elevenlabs/eleven-v4-turbo"
        if prov in ("cheaperinference", "cheaper_inference"):
            if self.TTS_MODEL and ("gemini" in self.TTS_MODEL.lower() or "tts-1" in self.TTS_MODEL.lower()) and "live" not in self.TTS_MODEL.lower():
                return self.TTS_MODEL
            return "gemini-3.8-flash-lite-tts"
        if prov == "openai":
            if self.OPENAI_TTS_MODEL and "gemini" not in self.OPENAI_TTS_MODEL.lower() and "eleven" not in self.OPENAI_TTS_MODEL.lower():
                return self.OPENAI_TTS_MODEL
            if self.TTS_MODEL and "gemini" not in self.TTS_MODEL.lower() and "eleven" not in self.TTS_MODEL.lower():
                return self.TTS_MODEL
            return "tts-1"
        return self.TTS_MODEL or "elevenlabs/eleven-v4-turbo"

    @property
    def effective_tts_voice(self) -> str:
        _, eff, _ = resolve_tts_voice(
            provider=self.effective_tts_provider,
            model=self.effective_tts_model,
            language="en",
            config=self
        )
        return eff

    @property
    def effective_tts_hinglish_voice(self) -> str:
        return self.TTS_HINGLISH_VOICE or "rachel"

    def get_tts_voice(self, lang: str = "en") -> str:
        """Returns the appropriate voice for the detected language and active TTS provider."""
        _, eff, _ = resolve_tts_voice(
            provider=self.effective_tts_provider,
            model=self.effective_tts_model,
            language=lang,
            config=self
        )
        return eff

    @property
    def effective_voice_provider(self) -> str:
        if self.VOICE_PROVIDER:
            return self.VOICE_PROVIDER.lower().strip()
        llm_p = self.effective_llm_provider
        if llm_p in ("gemini", "cheaperinference", "cheaper_inference"):
            return "gemini"
        elif llm_p == "openrouter":
            return "openrouter"
        elif llm_p == "openai":
            return "openai"
        return self.effective_tts_provider or "gemini"

    @property
    def effective_llm_provider(self) -> str:
        prov = (self.LLM_PROVIDER or "gemini").lower().strip()
        if prov in ("local", "ollama", "lmstudio", "llamacpp", "vllm"):
            return "local"
        if prov == "gemini" and self.GEMINI_API_KEY:
            return "gemini"
        elif prov == "openai" and (self.OPENAI_API_KEY or self.LLM_API_KEY):
            return "openai"
        elif prov == "openrouter" and self.OPENROUTER_API_KEY:
            return "openrouter"
        elif prov in ("cheaper_inference", "cheaperinference") and (self.CHEAPER_INFERENCE_API_KEY or self.LLM_API_KEY):
            return "cheaperinference"
        # Fallback to configured keys
        if self.GEMINI_API_KEY:
            return "gemini"
        if self.OPENAI_API_KEY:
            return "openai"
        if self.OPENROUTER_API_KEY:
            return "openrouter"
        if self.CHEAPER_INFERENCE_API_KEY:
            return "cheaperinference"
        return "cheaperinference" if prov in ("cheaper_inference", "cheaperinference") else prov

    @property
    def effective_llm_api_key(self) -> str:
        prov = self.effective_llm_provider
        if prov == "local":
            return self.LOCAL_LLM_API_KEY or ""
        elif prov == "gemini":
            return self.GEMINI_API_KEY
        elif prov == "openai":
            if self.OPENAI_API_KEY:
                return self.OPENAI_API_KEY
            if self.LLM_API_KEY and self.LLM_API_KEY.startswith("sk-") and not self.LLM_API_KEY.startswith("sk-or-"):
                return self.LLM_API_KEY
            return ""
        elif prov == "openrouter":
            if self.OPENROUTER_API_KEY:
                return self.OPENROUTER_API_KEY
            if self.LLM_API_KEY and self.LLM_API_KEY.startswith("sk-or-"):
                return self.LLM_API_KEY
            return ""
        elif prov in ("cheaperinference", "cheaper_inference"):
            if self.CHEAPER_INFERENCE_API_KEY:
                return self.CHEAPER_INFERENCE_API_KEY
            if self.LLM_API_KEY and (self.LLM_API_KEY.startswith("ci_") or not self.LLM_API_KEY.startswith("sk-")):
                return self.LLM_API_KEY
            return ""
        return self.LLM_API_KEY or self.OPENAI_API_KEY or self.OPENROUTER_API_KEY or self.CHEAPER_INFERENCE_API_KEY

    @property
    def effective_llm_base_url(self) -> str:
        prov = self.effective_llm_provider
        if prov == "local":
            return self.LOCAL_LLM_URL or "http://127.0.0.1:11434"
        elif prov == "openrouter":
            if self.OPENROUTER_BASE_URL:
                return self.OPENROUTER_BASE_URL
            if self.LLM_BASE_URL and "openrouter" in self.LLM_BASE_URL.lower():
                return self.LLM_BASE_URL
            return "https://openrouter.ai/api/v1"
        elif prov in ("cheaperinference", "cheaper_inference"):
            if self.CHEAPER_INFERENCE_BASE_URL:
                return self.CHEAPER_INFERENCE_BASE_URL
            if self.LLM_BASE_URL and "cheaperinference" in self.LLM_BASE_URL.lower():
                return self.LLM_BASE_URL
            return "https://api.cheaperinference.com/v1"
        elif prov == "openai":
            if self.OPENAI_BASE_URL and "cheaperinference" not in self.OPENAI_BASE_URL.lower() and "openrouter" not in self.OPENAI_BASE_URL.lower():
                return self.OPENAI_BASE_URL
            if self.LLM_BASE_URL and "cheaperinference" not in self.LLM_BASE_URL.lower() and "openrouter" not in self.LLM_BASE_URL.lower():
                return self.LLM_BASE_URL
            return "https://api.openai.com/v1"
        return self.LLM_BASE_URL or ""

    @property
    def effective_chat_model(self) -> str:
        prov = self.effective_llm_provider
        if prov == "local":
            return self.LOCAL_LLM_MODEL or self.LLM_CHAT_MODEL or "qwen3.5:4b"
        if prov == "gemini":
            for cand in (self.GEMINI_CHAT_MODEL, self.LLM_CHAT_MODEL):
                if cand and ("gemini" in cand.lower() or "gemma" in cand.lower()):
                    return cand
            return "gemini-3.1-flash-lite"
        if prov in ("cheaperinference", "cheaper_inference"):
            for cand in (self.CHEAPER_INFERENCE_MODEL, self.LLM_CHAT_MODEL):
                if cand and not cand.startswith("openai/") and not cand.startswith("anthropic/") and "eleven" not in cand.lower() and "whisper" not in cand.lower() and "tts" not in cand.lower():
                    return cand
            return "deepseek-v4-flash-0731"
        if prov == "openai":
            for cand in (self.OPENAI_CHAT_MODEL, self.LLM_CHAT_MODEL):
                if cand and ("gpt-" in cand.lower() or "o1" in cand.lower() or "o3" in cand.lower() or "chatgpt" in cand.lower()):
                    return cand.replace("openai/", "") if cand.startswith("openai/") else cand
            return "gpt-4o-mini"
        if prov == "openrouter":
            for cand in (self.OPENROUTER_CHAT_MODEL, self.LLM_CHAT_MODEL):
                if cand and "/" in cand:
                    return cand
            return "openai/gpt-4o-mini"
        return self.LLM_CHAT_MODEL or "gpt-4o-mini"

    @property
    def effective_fast_model(self) -> str:
        prov = self.effective_llm_provider
        if prov == "local":
            return self.LOCAL_LLM_MODEL or self.LLM_FAST_MODEL or "qwen3.5:4b"
        if prov == "gemini":
            return self.GEMINI_FAST_MODEL or "gemini-3.1-flash-lite"
        if prov in ("cheaperinference", "cheaper_inference"):
            for cand in (self.LLM_FAST_MODEL, self.CHEAPER_INFERENCE_MODEL, self.LLM_CHAT_MODEL):
                if cand and not cand.startswith("openai/") and not cand.startswith("anthropic/") and "eleven" not in cand.lower() and "tts" not in cand.lower():
                    return cand
            return "gemini-3.1-flash-lite"
        if prov == "openai":
            return self.OPENAI_FAST_MODEL or self.LLM_FAST_MODEL or "gpt-4o-mini"
        if prov == "openrouter":
            return self.OPENROUTER_FAST_MODEL or "openai/gpt-4o-mini"
        return self.LLM_FAST_MODEL or "gpt-4o-mini"

    @property
    def effective_embedding_provider(self) -> str:
        prov = (self.EMBEDDING_PROVIDER or "local").lower().strip()
        if prov in ("local", "fastembed"):
            return "local"
        if prov == "gemini" and self.GEMINI_API_KEY:
            return "gemini"
        if prov == "openai" and (self.OPENAI_API_KEY or self.EMBEDDING_API_KEY):
            return "openai"
        return "local"

    @property
    def effective_embedding_api_key(self) -> str:
        prov = self.effective_embedding_provider
        if prov == "gemini":
            return self.GEMINI_API_KEY
        if prov == "openai":
            return self.OPENAI_API_KEY or self.EMBEDDING_API_KEY or self.OPENROUTER_API_KEY
        return self.EMBEDDING_API_KEY

    @property
    def effective_embedding_base_url(self) -> str:
        if self.EMBEDDING_BASE_URL:
            return self.EMBEDDING_BASE_URL
        prov = self.effective_embedding_provider
        if prov == "openai":
            return self.OPENAI_BASE_URL
        return ""

    @property
    def effective_embedding_model(self) -> str:
        prov = self.effective_embedding_provider
        if prov == "local":
            return "BAAI/bge-small-en-v1.5"
        if prov == "gemini":
            return "text-embedding-004"
        if prov == "openai":
            return self.EMBEDDING_MODEL or "text-embedding-3-small"
        return "BAAI/bge-small-en-v1.5"

    # LiveKit configuration
    LIVEKIT_URL: str = "ws://127.0.0.1:7880"
    LIVEKIT_API_KEY: str = "devkey"
    LIVEKIT_API_SECRET: str = "secret"

    # Qdrant configuration: embedded local storage by default, or optional remote Qdrant server
    QDRANT_URL: str = ""
    QDRANT_API_KEY: str = ""
    QDRANT_STORAGE_PATH: str = Field(
        default_factory=lambda: _data_dir_subpath(("qdrant_storage",), "./qdrant_storage")
    )
    QDRANT_COLLECTION_NAME: str = "enterprise_kb"
    FALLBACK_SCORE_THRESHOLD: float = 0.30
    RERANKER_GATE_THRESHOLD: float = 0.28
    RERANKER_CHUNK_FLOOR: float = 0.15
    FALLBACK_STRICT_RESPONSE: str = (
        "I'm sorry, but I couldn't find specific information regarding that in my knowledge base."
    )

    # FastEmbed & Cross-Encoder cache configuration
    FASTEMBED_CACHE_DIR: Path = Field(default_factory=_default_fastembed_cache_dir)
    OFFLINE_MODELS_ONLY: bool = False
    ENABLE_RERANKER: bool = False

    # Conversational Turn & Noise Filtering Feature Toggles (Hot-Reloadable)
    ENABLE_GATE1_NOISE_FILTER: bool = True
    ENABLE_GATE2_SOCIAL_FASTPATH: bool = True
    ENABLE_SEMANTIC_SOCIAL_ROUTER: bool = True
    SEMANTIC_ROUTER_THRESHOLD: float = 0.78

    # Agent Identity, Personality, & Custom Behavior Instructions
    AGENT_NAME: str = "VoiceRag Assistant"
    AGENT_DESCRIPTION: str = "Enterprise multilingual voice & RAG assistant"
    SPEAKING_STYLE: str = "friendly"  # friendly, professional, formal, casual, enthusiastic, custom
    CUSTOM_SPEAKING_STYLE_DESC: str = ""
    AGENT_BEHAVIOR_INSTRUCTIONS: str = ""
    AGENT_GREETING: str = "Hello! How can I help you today?"
    CUSTOM_SYSTEM_PROMPT: str = ""
    VOICE_DELIVERY_NOTES: str = ""

    @property
    def effective_voice_delivery_notes(self) -> str:
        return (self.VOICE_DELIVERY_NOTES or self.GEMINI_LIVE_SYSTEM_INSTRUCTION or "").strip()

    def get_agent_persona_prompt(self) -> str:
        from app.core.persona_compiler import AgentPersona, compile_layer1_persona
        return compile_layer1_persona(AgentPersona.from_settings(self))

    # Silero VAD Runtime Parameters (Requires Worker Restart)
    SILERO_VAD_MIN_SPEECH_DURATION: float = 0.12
    SILERO_VAD_ACTIVATION_THRESHOLD: float = 0.60
    SILERO_VAD_DEACTIVATION_THRESHOLD: float = 0.45

    # Per-User Usage & Spend Quota Defaults (applied to new non-admin invites when omitted)
    DEFAULT_QUOTA_MODE: str = "monthly"
    DEFAULT_QUOTA_MAX_SPEND_USD: str = ""
    DEFAULT_QUOTA_MAX_TOKENS: str = ""
    DEFAULT_QUOTA_ENFORCEMENT: str = "hard_block"
    DEFAULT_QUOTA_WARNING_PCT: int = 80
    DEFAULT_QUOTA_COUNT_LOCAL_TOKENS: bool = False
    VOICE_QUOTA_MIN_BUFFER_USD: float = 0.02
    TEXT_QUOTA_MAX_CONCURRENT_STREAMS: int = 2

    # Enterprise Branding & White-Labeling asset storage directory
    VOICERAG_BRANDING_DIR: str = Field(
        default_factory=lambda: _data_dir_subpath(("data", "branding"), "./data/branding")
    )

    # Multi-format Document Ingestion, OCR & Chunk-Hash Delta Sync
    ENABLE_DOCUMENT_OCR: bool = True
    DOCUMENT_OCR_MAX_PAGES: int = 25
    DOC_ZIP_MAX_UNCOMPRESSED_MB: int = 200
    CHUNK_EMBED_BATCH_SIZE: int = 48

    @property
    def is_local_text_runtime(self) -> bool:
        return self.effective_llm_provider == "local"

    @property
    def is_local_voice_runtime(self) -> bool:
        if self.is_live_voice_active:
            return False
        return self.effective_llm_provider == "local" and self.effective_tts_provider == "local"

    def resolve_tts_voice(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        language: str = "en",
        config: Optional[Any] = None,
        *,
        requested_voice: Optional[str] = None,
        **kwargs
    ) -> Tuple[str, str, bool]:
        return resolve_tts_voice(
            provider=provider or self.effective_tts_provider,
            model=model or self.effective_tts_model,
            language=language,
            config=config or self,
            requested_voice=requested_voice,
            **kwargs
        )

    model_config = SettingsConfigDict(
        env_file=resolve_env_file_path(),
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()


def get_voice_display_name(provider: str, voice_id: str) -> str:
    """Returns human-friendly voice name (e.g. Kore, Puck, George, Rachel)."""
    try:
        from app.core.registry import registry
        for v in registry.get_voices(provider):
            if v.id.lower() == str(voice_id).lower():
                return v.name.split(" (")[0] if " (" in v.name else v.name
    except Exception:
        pass
    vid = str(voice_id).lower().strip()
    if vid in ("21m00tcm4tlvdq8ikwam", "rachel"):
        return "Rachel"
    if vid in ("jbfqncbsd6rmkjvdrzzb", "george"):
        return "George"
    return voice_id or ""

