"""Regression test suite for CheaperInference Voice Precedence, Canonical Keys,
and Shadowing Discrepancy Prevention.

Verifies:
1. provider="cheaper_inference" + model="gemini-3.8-flash-lite-tts" with conflicting legacy
   GEMINI_TTS_VOICE_EN=Fenrir or TTS_VOICE_EN=Fenrir resolves Aoede (NOT Fenrir).
2. Canonical key precedence (TTS_VOICE, TTS_VOICE_HI, TTS_VOICE_AR).
3. Provider ID normalization to 'cheaperinference' across settings and LiveKit metadata.
4. Hot-reload / dynamic voice switching mid-session to 'Puck'.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock
from app.config import settings, resolve_tts_voice, get_voice_display_name
from app.worker.livekit_worker import publish_voice_metadata


def test_cheaper_inference_voice_precedence_over_legacy_gemini_key():
    """Verify that TTS_VOICE takes strict precedence over conflicting GEMINI_TTS_VOICE_EN."""
    conflicting_config = {
        "TTS_VOICE": "Aoede",
        "TTS_VOICE_HI": "Kore",
        "TTS_VOICE_AR": "Leda",
        "GEMINI_TTS_VOICE_EN": "Fenrir",  # Stale shadowing key
        "GEMINI_TTS_VOICE_HI": "Aoede",
        "GEMINI_TTS_VOICE_AR": "Fenrir",
        "GEMINI_TTS_DEFAULT_VOICE": "Kore",
    }

    # English
    req_v, eff_v, fb = resolve_tts_voice(
        provider="cheaper_inference",
        model="gemini-3.8-flash-lite-tts",
        language="en",
        config=conflicting_config,
    )
    assert req_v == "Aoede", f"Expected requested voice 'Aoede', got '{req_v}'"
    assert eff_v == "Aoede", f"Expected effective voice 'Aoede' (NOT 'Fenrir'), got '{eff_v}'"
    assert fb is False, f"Expected fallback_applied=False, got {fb}"

    # Hindi
    req_hi, eff_hi, fb_hi = resolve_tts_voice(
        provider="cheaper_inference",
        model="gemini-3.8-flash-lite-tts",
        language="hi",
        config=conflicting_config,
    )
    assert req_hi == "Kore"
    assert eff_hi == "Kore"
    assert fb_hi is False

    # Arabic
    req_ar, eff_ar, fb_ar = resolve_tts_voice(
        provider="cheaper_inference",
        model="gemini-3.8-flash-lite-tts",
        language="ar",
        config=conflicting_config,
    )
    assert req_ar == "Leda"
    assert eff_ar == "Leda"
    assert fb_ar is False


def test_cheaper_inference_voice_precedence_over_legacy_tts_voice_en():
    """Verify that canonical TTS_VOICE takes strict precedence over legacy TTS_VOICE_EN."""
    conflicting_config = {
        "TTS_VOICE": "Aoede",
        "TTS_VOICE_EN": "Fenrir",  # Conflicting legacy key
    }

    req_v, eff_v, fb = resolve_tts_voice(
        provider="cheaper_inference",
        model="gemini-3.8-flash-lite-tts",
        language="en",
        config=conflicting_config,
    )
    assert req_v == "Aoede", f"Expected 'Aoede', got '{req_v}'"
    assert eff_v == "Aoede", f"Expected 'Aoede' (NOT legacy 'Fenrir'), got '{eff_v}'"
    assert fb is False


def test_cheaper_inference_canonical_provider_id_normalization():
    """Verify provider IDs are normalized to canonical 'cheaperinference'."""
    orig_tts = settings.TTS_PROVIDER
    try:
        settings.TTS_PROVIDER = "cheaper_inference"
        assert settings.effective_tts_provider == "cheaperinference"

        settings.TTS_PROVIDER = "cheaperinference"
        assert settings.effective_tts_provider == "cheaperinference"
    finally:
        settings.TTS_PROVIDER = orig_tts


@pytest.mark.anyio
async def test_livekit_metadata_publishing_cheaper_inference():
    """Verify that participant metadata publishes canonical provider 'cheaperinference' and selected Aoede."""
    mock_participant = MagicMock()
    mock_participant.set_attributes = AsyncMock()

    mock_ctx = MagicMock()
    mock_ctx.room.local_participant = mock_participant

    provider = "cheaperinference"
    model = "gemini-3.8-flash-lite-tts"
    req_v, eff_v, fb = resolve_tts_voice(provider, model, "en", requested_voice="Aoede")
    vname = get_voice_display_name(provider, eff_v)

    await publish_voice_metadata(
        ctx=mock_ctx,
        provider=provider,
        model=model,
        lang="en",
        req_voice=req_v,
        eff_voice=eff_v,
        voice_name=vname,
        fallback_applied=fb,
    )

    mock_participant.set_attributes.assert_called_once()
    attrs = mock_participant.set_attributes.call_args[0][0]

    assert attrs["tts_provider"] == "cheaperinference"
    assert attrs["tts_model"] == "gemini-3.8-flash-lite-tts"
    assert attrs["tts_requested_voice"] == "Aoede"
    assert attrs["tts_effective_voice"] == "Aoede"
    assert attrs["tts_voice_name"] == "Aoede"
    assert attrs["tts_fallback_applied"] == "false"


def test_dynamic_voice_switching_to_puck():
    """Verify dynamically switching to Puck resolves immediately with zero fallback."""
    req_v, eff_v, fb = resolve_tts_voice(
        provider="cheaper_inference",
        model="gemini-3.8-flash-lite-tts",
        language="en",
        requested_voice="Puck",
    )
    assert req_v == "Puck"
    assert eff_v == "Puck"
    assert fb is False
