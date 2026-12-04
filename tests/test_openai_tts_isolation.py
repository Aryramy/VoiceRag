"""Regression tests for OpenAI TTS provider isolation, model matching, and voice resolution.

Verifies:
1. GET /api/providers/openai/voices returns full OpenAI voice catalog for:
   - model=tts-1
   - model=tts-1-hd
   - model=gpt-4o-mini-tts
   - model=gemini-3.8-flash-lite-tts (foreign fallback)
   - omitted model
2. Conflicting CheaperInference and Gemini keys in environment:
   - TTS_MODEL="gemini-3.8-flash-lite-tts"
   - TTS_BASE_URL="https://api.cheaperinference.com/v1"
   - TTS_VOICE="Aoede"
   - STT_API_KEY / TTS_API_KEY = "ci_live_..."
   When TTS_PROVIDER="openai":
   - effective_tts_model resolves to "tts-1" (never gemini)
   - effective_tts_base_url resolves to "https://api.openai.com/v1" (never cheaperinference)
   - resolve_tts_voice resolves an OpenAI voice (alloy), NEVER Aoede or []
"""

import sys
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import app
from app.config import settings, resolve_tts_voice, get_voice_display_name
from app.core.registry import registry


def test_openai_voices_endpoint_models():
    """Verify GET /api/providers/openai/voices returns 9 voices across all model variants."""
    client = TestClient(app)
    models_to_test = [
        "tts-1",
        "tts-1-hd",
        "gpt-4o-mini-tts",
        "gemini-3.8-flash-lite-tts",
        None,
    ]
    expected_ids = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}

    for model in models_to_test:
        url = f"/api/providers/openai/voices?model={model}" if model else "/api/providers/openai/voices"
        resp = client.get(url)
        assert resp.status_code == 200, f"Expected 200 for model {model}, got {resp.status_code}"
        data = resp.json()
        assert len(data) == 9, f"Expected 9 voices for model {model}, got {len(data)}"
        voice_ids = {v["id"] for v in data}
        assert voice_ids == expected_ids, f"Mismatch in voice IDs for model {model}: {voice_ids}"


def test_openai_tts_strict_config_isolation_with_conflicting_env():
    """Verify OpenAI TTS properties remain isolated when conflicting CheaperInference/Gemini keys are present."""
    orig_provider = settings.TTS_PROVIDER
    orig_tts_model = settings.TTS_MODEL
    orig_tts_base_url = settings.TTS_BASE_URL
    orig_tts_voice = settings.TTS_VOICE
    orig_openai_tts_model = settings.OPENAI_TTS_MODEL

    try:
        # Simulate conflicting env settings
        settings.TTS_PROVIDER = "openai"
        settings.TTS_MODEL = "gemini-3.8-flash-lite-tts"
        settings.TTS_BASE_URL = "https://api.cheaperinference.com/v1"
        settings.TTS_VOICE = "Aoede"
        settings.OPENAI_TTS_MODEL = ""

        # 1. effective_tts_provider
        assert settings.effective_tts_provider == "openai"

        # 2. effective_tts_model must be tts-1 (rejecting gemini model)
        assert settings.effective_tts_model == "tts-1", f"Expected tts-1, got {settings.effective_tts_model}"

        # 3. effective_tts_base_url must be OpenAI URL (rejecting CheaperInference)
        assert "api.openai.com" in settings.effective_tts_base_url
        assert "cheaperinference" not in settings.effective_tts_base_url

        # 4. resolve_tts_voice must resolve to an OpenAI voice and NEVER Aoede
        req, eff, fb = resolve_tts_voice("openai", settings.effective_tts_model, "en", config=settings)
        assert eff in {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
        assert eff != "Aoede", "OpenAI voice resolver must NEVER return Aoede!"
        assert fb is True  # Aoede is invalid for OpenAI, so fallback applied
        assert eff == "alloy"

        # 5. Direct resolve_tts_voice even with model="gemini-3.8-flash-lite-tts" explicitly passed
        req2, eff2, fb2 = resolve_tts_voice(provider="openai", model="gemini-3.8-flash-lite-tts", language="en")
        assert eff2 in {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
        assert eff2 != "Aoede"

    finally:
        settings.TTS_PROVIDER = orig_provider
        settings.TTS_MODEL = orig_tts_model
        settings.TTS_BASE_URL = orig_tts_base_url
        settings.TTS_VOICE = orig_tts_voice
        settings.OPENAI_TTS_MODEL = orig_openai_tts_model


def test_openai_voice_display_names():
    """Verify human-readable display names for OpenAI voices."""
    assert get_voice_display_name("openai", "alloy") == "Alloy"
    assert get_voice_display_name("openai", "nova") == "Nova"
    assert get_voice_display_name("openai", "shimmer") == "Shimmer"
