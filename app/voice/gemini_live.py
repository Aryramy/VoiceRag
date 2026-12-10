import logging
from typing import Optional, Tuple

from app.config import settings
from app.core.persona_compiler import AgentPersona, compile_system_prompt
from app.voice.base import LiveVoiceAdapter

logger = logging.getLogger("voice.gemini_live")

try:
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    genai_types = None  # type: ignore
    _GENAI_AVAILABLE = False

try:
    from livekit.plugins.google import realtime as google_realtime
    _GEMINI_REALTIME_AVAILABLE = True
except ImportError:
    google_realtime = None  # type: ignore
    _GEMINI_REALTIME_AVAILABLE = False

from livekit.agents.types import NOT_GIVEN

GEMINI_LIVE_VOICES = {
    "charon": "Charon",
    "puck": "Puck",
    "kore": "Kore",
    "fenrir": "Fenrir",
    "aoede": "Aoede",
    "leda": "Leda",
}


class GeminiLiveAdapter(LiveVoiceAdapter):
    provider_name = "gemini"
    engine_mode = "gemini_live"
    supports_mid_session_voice_update = True
    max_session_seconds = None

    def resolve_model(self, requested: Optional[str] = None) -> str:
        return (requested or getattr(settings, "GEMINI_LIVE_MODEL", None) or "gemini-3.8-live").strip()

    def resolve_voice(self, requested: Optional[str] = None) -> str:
        raw = (requested or getattr(settings, "GEMINI_LIVE_VOICE", None) or "Charon").strip()
        return GEMINI_LIVE_VOICES.get(raw.lower(), "Charon")

    def build_instructions(self) -> str:
        persona = AgentPersona.from_settings(settings)
        return compile_system_prompt(persona, "live", live_engine="gemini_live")

    def create_realtime_model(
        self,
        *,
        voice: Optional[str] = None,
        instructions: Optional[str] = None,
    ):
        if not _GEMINI_REALTIME_AVAILABLE or not _GENAI_AVAILABLE:
            raise RuntimeError("livekit-plugins-google realtime or google-genai is not installed.")
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is required for Gemini Live RealtimeModel.")

        live_model = self.resolve_model()
        normalized_voice = self.resolve_voice(voice)

        is_extended_thinking = "thinking" in live_model.lower()
        thinking_cfg = NOT_GIVEN
        thinking_level_log = "none"
        if is_extended_thinking:
            raw_lvl = str(getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", None) or "LOW").upper().strip()
            validated_lvl = raw_lvl if raw_lvl in ("LOW", "MEDIUM", "HIGH") else "LOW"
            thinking_cfg = genai_types.ThinkingConfig(thinking_level=validated_lvl)
            thinking_level_log = validated_lvl

        realtime_input_cfg = genai_types.RealtimeInputConfig(
            automatic_activity_detection=genai_types.AutomaticActivityDetection(
                silence_duration_ms=700,
                prefix_padding_ms=300,
                start_of_speech_sensitivity=genai_types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=genai_types.EndSensitivity.END_SENSITIVITY_LOW,
            )
        )

        resolved_instructions = (instructions or self.build_instructions()).strip()
        logger.info(
            f"[GeminiLive] Instantiating RealtimeModel (model={live_model}, voice={normalized_voice}, "
            f"thinking_level={thinking_level_log}, tool_behavior=NON_BLOCKING, api_version=v1alpha)"
        )
        return google_realtime.RealtimeModel(
            model=live_model,
            api_key=settings.GEMINI_API_KEY,
            voice=normalized_voice,
            instructions=resolved_instructions,
            modalities=[genai_types.Modality.AUDIO],
            api_version="v1alpha",
            tool_behavior=genai_types.Behavior.NON_BLOCKING,
            realtime_input_config=realtime_input_cfg,
            thinking_config=thinking_cfg,
        )

    def apply_hot_reload(self, realtime_llm, *, has_emitted_audio: bool = False) -> Tuple[str, bool]:
        live_voice = self.resolve_voice()
        if hasattr(realtime_llm, "update_options"):
            realtime_llm.update_options(voice=live_voice)
            return live_voice, True
        return live_voice, False
