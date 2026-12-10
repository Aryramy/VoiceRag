import logging
from typing import Any, Optional, Tuple

from app.config import settings
from app.core.persona_compiler import AgentPersona, compile_system_prompt
from app.voice.base import LiveVoiceAdapter

logger = logging.getLogger("voice.openai_realtime")

try:
    from livekit.plugins.openai import realtime as openai_realtime
    from openai.types import realtime as oai_rt_types
    _OPENAI_REALTIME_AVAILABLE = True
except ImportError:
    openai_realtime = None  # type: ignore
    oai_rt_types = None  # type: ignore
    _OPENAI_REALTIME_AVAILABLE = False

from livekit.agents.types import NOT_GIVEN

OPENAI_REALTIME_MODELS = ("gpt-realtime-2.1-mini", "gpt-realtime-2.1")
# Validated against openai.types.realtime.realtime_audio_config_output.Voice
OPENAI_REALTIME_VOICES = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "sage",
    "shimmer",
    "verse",
    "marin",
    "cedar",
)
OPENAI_REALTIME_VAD_MODES = ("semantic_vad", "server_vad")
OPENAI_REALTIME_EAGERNESS_LEVELS = ("auto", "low", "medium", "high")

# Reconnect at 55 minutes (3300s) proactively before OpenAI's 60-minute session cap
OPENAI_REALTIME_MAX_SESSION_SECONDS = 55 * 60


class OpenAIRealtimeAdapter(LiveVoiceAdapter):
    provider_name = "openai"
    engine_mode = "openai_realtime"
    supports_mid_session_voice_update = False  # OpenAI Realtime forbids changing voice after first audio output
    max_session_seconds = OPENAI_REALTIME_MAX_SESSION_SECONDS

    def resolve_model(self, requested: Optional[str] = None) -> str:
        cand = (requested or getattr(settings, "OPENAI_REALTIME_MODEL", None) or "gpt-realtime-2.1-mini").strip()
        return cand if cand in OPENAI_REALTIME_MODELS else "gpt-realtime-2.1-mini"

    def resolve_voice(self, requested: Optional[str] = None) -> str:
        raw = (requested or getattr(settings, "OPENAI_REALTIME_VOICE", None) or "marin").strip().lower()
        return raw if raw in OPENAI_REALTIME_VOICES else "marin"

    def build_turn_detection(self) -> Any:
        if not _OPENAI_REALTIME_AVAILABLE:
            return NOT_GIVEN
        vad_mode = (getattr(settings, "OPENAI_REALTIME_VAD_MODE", None) or "semantic_vad").strip().lower()
        eagerness = (getattr(settings, "OPENAI_REALTIME_VAD_EAGERNESS", None) or "auto").strip().lower()
        if eagerness not in OPENAI_REALTIME_EAGERNESS_LEVELS:
            eagerness = "auto"

        if vad_mode == "server_vad":
            return oai_rt_types.realtime_audio_input_turn_detection.ServerVad(
                type="server_vad",
                threshold=0.5,
                prefix_padding_ms=300,
                silence_duration_ms=500,
                create_response=True,
                interrupt_response=True,
            )
        return oai_rt_types.realtime_audio_input_turn_detection.SemanticVad(
            type="semantic_vad",
            create_response=True,
            eagerness=eagerness,  # type: ignore[arg-type]
            interrupt_response=True,
        )

    def build_instructions(self) -> str:
        persona = AgentPersona.from_settings(settings)
        return compile_system_prompt(persona, "live", live_engine="openai_realtime")

    def resolve_base_url(self) -> str:
        custom = (getattr(settings, "OPENAI_REALTIME_BASE_URL", None) or "").strip()
        if custom:
            return custom.rstrip("/")
        base = (getattr(settings, "OPENAI_BASE_URL", None) or "https://api.openai.com/v1").strip()
        return base.rstrip("/")

    def create_realtime_model(
        self,
        *,
        voice: Optional[str] = None,
        instructions: Optional[str] = None,
    ):
        """Instantiate livekit.plugins.openai.realtime.RealtimeModel for GA Realtime v1.

        Note: `openai_realtime.RealtimeModel.__init__` does not accept `instructions`;
        `Agent(instructions=...)` supplies instructions to `RealtimeSession.update_instructions()`
        when `AgentSession.start()` initializes the session.
        """
        del instructions
        if not _OPENAI_REALTIME_AVAILABLE:
            raise RuntimeError("livekit-plugins-openai realtime is not installed.")
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAI RealtimeModel.")

        rt_model = self.resolve_model()
        rt_voice = self.resolve_voice(voice)
        turn_detection = self.build_turn_detection()
        base_url = self.resolve_base_url()

        logger.info(
            f"[OpenAIRealtime] Instantiating RealtimeModel (model={rt_model}, voice={rt_voice}, "
            f"vad={getattr(turn_detection, 'type', 'semantic_vad')}, base_url={base_url})"
        )
        # RealtimeModel expects https:// base_url (process_base_url converts http->ws and appends /realtime)
        # and modalities=["audio"] maps cleanly to GA output_modalities=["audio"] (audio + transcript).
        return openai_realtime.RealtimeModel(
            model=rt_model,  # type: ignore[arg-type]
            voice=rt_voice,
            api_key=settings.OPENAI_API_KEY,
            base_url=base_url,
            modalities=["audio"],
            input_audio_transcription=oai_rt_types.AudioTranscription(model="gpt-4o-mini-transcribe"),
            input_audio_noise_reduction="near_field",
            turn_detection=turn_detection,
            max_session_duration=float(self.max_session_seconds),
        )

    def apply_hot_reload(self, realtime_llm, *, has_emitted_audio: bool = False) -> Tuple[str, bool]:
        """Updates turn_detection safely; avoids changing voice mid-session once audio has started."""
        active_voice = self.resolve_voice()
        if hasattr(realtime_llm, "update_options"):
            kwargs: dict[str, Any] = {"turn_detection": self.build_turn_detection()}
            if not has_emitted_audio:
                kwargs["voice"] = active_voice
                voice_updated = True
            else:
                logger.info(
                    "[OpenAIRealtime][ConfigSync] Skipping mid-session voice update after first audio output; "
                    "new voice will apply on next session."
                )
                voice_updated = False
            realtime_llm.update_options(**kwargs)
            return active_voice, voice_updated
        return active_voice, False
