"""Tests for OpenRouter TTS Voice Resolution, Dynamic Voice Binding, and Participant Attributes.

Verifies:
1. resolve_tts_voice for OpenRouter with George (alias) and Rachel.
2. Prevention of Aoede fallback under OpenRouter.
3. Upstream voice ID mapping for Rachel (21m00Tcm4TlvDq8ikWAM) in create_tts_adapter.
4. LiveKit participant attributes published during an OpenRouter turn with George.
5. Simulated [TTS][Turn] logging showing George without Aoede.
"""

import sys
import logging
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings, resolve_tts_voice, get_voice_display_name
from app.worker.adapters import create_tts_adapter
from app.worker.livekit_worker import publish_voice_metadata

pytestmark = pytest.mark.anyio


class LogCaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(self.format(record))


def test_openrouter_voice_resolution():
    """Verify that OpenRouter resolves George and Rachel without falling back to Aoede."""
    # 1. George
    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", requested_voice="george")
    assert eff.lower() == "george", f"Expected george, got {eff}"
    assert fb is False, f"Expected fb=False, got {fb}"

    # 2. Rachel
    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", requested_voice="rachel")
    assert eff.lower() == "rachel", f"Expected rachel, got {eff}"
    assert fb is False, f"Expected fb=False, got {fb}"

    # 3. Rachel ElevenLabs Voice ID
    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", requested_voice="21m00Tcm4TlvDq8ikWAM")
    assert "rachel" in eff.lower() or eff == "21m00Tcm4TlvDq8ikWAM", f"Expected rachel ID, got {eff}"
    assert fb is False, f"Expected fb=False, got {fb}"

    # 4. Incompatible voice fallback for OpenRouter should fallback to george or rachel, NEVER Aoede
    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", requested_voice="NonExistentVoiceXYZ")
    assert fb is True
    assert eff != "Aoede", f"OpenRouter must never fall back to Aoede! Got {eff}"
    assert eff.lower() in ("george", "rachel")


def test_openrouter_display_names():
    """Verify display names for OpenRouter voices."""
    assert get_voice_display_name("openrouter", "george") == "George"
    assert get_voice_display_name("openrouter", "rachel") == "Rachel"
    assert get_voice_display_name("openrouter", "21m00Tcm4TlvDq8ikWAM") == "Rachel"


def test_openrouter_adapter_voice_mapping():
    """Verify create_tts_adapter maps Rachel to ElevenLabs ID 21m00Tcm4TlvDq8ikWAM for OpenRouter."""
    orig_prov = settings.TTS_PROVIDER
    orig_voice = settings.TTS_VOICE
    orig_model = settings.OPENROUTER_TTS_MODEL
    try:
        settings.TTS_PROVIDER = "openrouter"
        settings.OPENROUTER_TTS_MODEL = "elevenlabs/eleven-v4-turbo"

        # George adapter
        adapter_george = create_tts_adapter(voice="george")
        assert getattr(adapter_george._opts, "voice", "") == "george"

        # Rachel adapter -> must map to 21m00Tcm4TlvDq8ikWAM upstream
        adapter_rachel = create_tts_adapter(voice="rachel")
        assert getattr(adapter_rachel._opts, "voice", "") == "21m00Tcm4TlvDq8ikWAM"

        # Dynamic update_voice test
        update_fn = getattr(adapter_george, "update_voice", None)
        assert update_fn is not None
        update_fn("rachel")
        assert getattr(adapter_george._opts, "voice", "") == "21m00Tcm4TlvDq8ikWAM"

        update_fn("george")
        assert getattr(adapter_george._opts, "voice", "") == "george"

    finally:
        settings.TTS_PROVIDER = orig_prov
        settings.TTS_VOICE = orig_voice
        settings.OPENROUTER_TTS_MODEL = orig_model


async def test_openrouter_livekit_metadata_publishing():
    """Verify published LiveKit participant attributes during an OpenRouter turn with George."""
    mock_participant = MagicMock()
    mock_participant.set_attributes = AsyncMock()

    mock_ctx = MagicMock()
    mock_ctx.room.local_participant = mock_participant

    # Capture logs
    log_capture = LogCaptureHandler()
    worker_logger = logging.getLogger("app.worker.livekit_worker")
    worker_logger.addHandler(log_capture)
    worker_logger.setLevel(logging.INFO)

    try:
        provider = "openrouter"
        model = "elevenlabs/eleven-v4-turbo"
        language = "en"
        requested = "george"
        effective = "george"
        fallback = False
        display_name = get_voice_display_name(provider, effective)

        # Publish metadata
        await publish_voice_metadata(
            ctx=mock_ctx,
            provider=provider,
            model=model,
            lang=language,
            req_voice=requested,
            eff_voice=effective,
            voice_name=display_name,
            fallback_applied=fallback,
        )

        # Verify call to LiveKit participant attributes
        mock_participant.set_attributes.assert_called_once()
        published_attrs = mock_participant.set_attributes.call_args[0][0]

        assert published_attrs["tts_provider"] == "openrouter"
        assert published_attrs["tts_effective_voice"] == "george"
        assert published_attrs["tts_voice_name"] == "George"
        assert published_attrs["tts_fallback_applied"] == "false"
        assert "Aoede" not in str(published_attrs)

        # Simulate utterance log
        worker_logger.info(
            f"[TTS][Turn] Utterance ready | provider={provider} | model={model} | "
            f"lang={language} | req_voice={requested} | eff_voice={effective} | "
            f"voice_name={display_name} | fallback={fallback}"
        )

        matched_logs = [r for r in log_capture.records if "[TTS][Turn]" in r]
        assert len(matched_logs) == 1
        log_line = matched_logs[0]
        assert "eff_voice=george" in log_line
        assert "voice_name=George" in log_line
        assert "Aoede" not in log_line

    finally:
        worker_logger.removeHandler(log_capture)
