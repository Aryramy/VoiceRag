from typing import Mapping, Optional

from app.config import settings
from app.voice.base import LiveVoiceAdapter, VoiceEngineMode
from app.voice.gemini_live import GeminiLiveAdapter
from app.voice.openai_realtime import OpenAIRealtimeAdapter


def validate_voice_engine_requirements(
    engine_mode: str,
    env_lookup: Optional[Mapping[str, str]] = None,
) -> None:
    """Validate independent Vault API key availability for the target voice engine.

    When env_lookup is provided and contains the key name (including an explicit empty string ''),
    that value is authoritative and never falls back to in-memory settings.
    Never fails because of a mismatched Text/RAG LLM provider.
    """
    mode = (engine_mode or "modular_tts").strip().lower()
    if mode == "standard":
        mode = "modular_tts"

    if mode == "gemini_live":
        if env_lookup is not None and "GEMINI_API_KEY" in env_lookup:
            key = env_lookup["GEMINI_API_KEY"]
        else:
            key = settings.GEMINI_API_KEY
        if not str(key or "").strip():
            raise ValueError(
                "Gemini Multimodal Live requires a configured Google Gemini API key (GEMINI_API_KEY) in the Vault."
            )
    elif mode == "openai_realtime":
        if env_lookup is not None and "OPENAI_API_KEY" in env_lookup:
            key = env_lookup["OPENAI_API_KEY"]
        else:
            key = settings.OPENAI_API_KEY
        if not str(key or "").strip():
            raise ValueError(
                "OpenAI Realtime Live requires a configured OpenAI API key (OPENAI_API_KEY) in the Vault."
            )
    elif mode != "modular_tts":
        raise ValueError(
            f"Unsupported voice_engine_mode '{engine_mode}'. Must be modular_tts, gemini_live, or openai_realtime."
        )


class VoiceEngineFactory:
    @staticmethod
    def get_live_adapter(mode: Optional[str] = None) -> Optional[LiveVoiceAdapter]:
        eff_mode: VoiceEngineMode = (mode or settings.effective_voice_engine_mode)  # type: ignore[assignment]
        if eff_mode == "gemini_live":
            return GeminiLiveAdapter()
        if eff_mode == "openai_realtime":
            return OpenAIRealtimeAdapter()
        return None


def build_live_instructions(mode: Optional[str] = None) -> str:
    adapter = VoiceEngineFactory.get_live_adapter(mode)
    if adapter is None:
        return GeminiLiveAdapter().build_instructions()
    return adapter.build_instructions()
