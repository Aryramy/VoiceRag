from abc import ABC, abstractmethod
from typing import Any, Literal, Optional, Tuple

VoiceEngineMode = Literal["modular_tts", "gemini_live", "openai_realtime"]


class LiveVoiceAdapter(ABC):
    """Provider-agnostic interface for Live bidirectional Realtime Voice engines."""

    provider_name: str
    engine_mode: VoiceEngineMode
    supports_mid_session_voice_update: bool = True
    max_session_seconds: Optional[int] = None

    @abstractmethod
    def build_instructions(self) -> str:
        """Compile persona + channel + RAG grounding instructions."""

    @abstractmethod
    def create_realtime_model(
        self,
        *,
        voice: Optional[str] = None,
        instructions: Optional[str] = None,
    ) -> Any:
        """Instantiate the LiveKit RealtimeModel for AgentSession(llm=...)."""

    @abstractmethod
    def resolve_voice(self, requested: Optional[str] = None) -> str:
        """Validate and normalize the active voice ID."""

    @abstractmethod
    def resolve_model(self, requested: Optional[str] = None) -> str:
        """Validate and normalize the active model ID."""

    def apply_hot_reload(
        self,
        realtime_llm: Any,
        *,
        has_emitted_audio: bool = False,
    ) -> Tuple[str, bool]:
        """Update options safely on config hot-reload. Returns (active_voice, voice_updated)."""
        return (self.resolve_voice(), False)
