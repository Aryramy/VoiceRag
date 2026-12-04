"""Verification test suite for Model-Aware Voice Discovery, Canonical Voice Resolution,
and TTS Audio Preview Generation.
"""

import base64
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from fastapi.testclient import TestClient

from app.main import app
from app.config import settings, resolve_tts_voice
from app.core.registry import registry, VoicePersona


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_registry_get_voices_per_model():
    """Verify registry.get_voices filters voices strictly for BOTH provider AND model."""
    # 1. Gemini
    gemini_voices = registry.get_voices("gemini", model_id="gemini-3.8-flash-lite-tts")
    gemini_voice_ids = [v.id for v in gemini_voices]
    assert set(gemini_voice_ids) == {"Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"}
    for v in gemini_voices:
        assert v.provider == "gemini"

    # 2. OpenAI
    openai_voices = registry.get_voices("openai", model_id="tts-1")
    openai_voice_ids = [v.id for v in openai_voices]
    expected_openai = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
    assert set(openai_voice_ids) == expected_openai
    for v in openai_voices:
        assert v.provider == "openai"

    # 3. OpenRouter - ElevenLabs model
    openrouter_eleven_voices = registry.get_voices("openrouter", model_id="elevenlabs/eleven-v4-turbo")
    openrouter_eleven_ids = [v.id for v in openrouter_eleven_voices]
    assert set(openrouter_eleven_ids) == {"george", "rachel"}
    assert "zT03pEAEi0VHKciJODfn" not in openrouter_eleven_ids

    # 4. OpenRouter - OpenAI model
    openrouter_openai_voices = registry.get_voices("openrouter", model_id="openai/tts-1")
    openrouter_openai_ids = [v.id for v in openrouter_openai_voices]
    assert set(openrouter_openai_ids) == expected_openai

    # 5. CheaperInference - Gemini model
    ci_gemini_voices = registry.get_voices("cheaperinference", model_id="gemini-3.8-flash-lite-tts")
    ci_gemini_ids = [v.id for v in ci_gemini_voices]
    assert set(ci_gemini_ids) == {"Puck", "Kore", "Leda", "Fenrir", "Aoede", "Charon"}

    # 6. CheaperInference - OpenAI model (tts-1)
    ci_openai_voices = registry.get_voices("cheaperinference", model_id="tts-1")
    ci_openai_ids = [v.id for v in ci_openai_voices]
    assert set(ci_openai_ids) == expected_openai


def test_api_provider_voices_endpoints(client):
    """Verify GET /api/providers/{provider}/voices?model=... endpoint responses."""
    # 1. GET /api/providers/gemini/voices?model=gemini-3.8-flash-lite-tts
    res = client.get("/api/providers/gemini/voices?model=gemini-3.8-flash-lite-tts")
    assert res.status_code == 200
    voices = res.json()
    ids = [v["id"] for v in voices]
    assert set(ids) == {"Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"}

    # 2. GET /api/providers/openai/voices?model=tts-1
    res = client.get("/api/providers/openai/voices?model=tts-1")
    assert res.status_code == 200
    voices = res.json()
    ids = [v["id"] for v in voices]
    assert set(ids) == {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}

    # 3. GET /api/providers/openrouter/voices?model=elevenlabs/eleven-v4-turbo
    res = client.get("/api/providers/openrouter/voices?model=elevenlabs/eleven-v4-turbo")
    assert res.status_code == 200
    voices = res.json()
    ids = [v["id"] for v in voices]
    assert "george" in ids
    assert len(ids) >= 2

    # 4. GET /api/providers/openrouter/voices?model=qwen/qwen3-tts-1.7b
    res_qwen = client.get("/api/providers/openrouter/voices?model=qwen/qwen3-tts-1.7b")
    assert res_qwen.status_code == 200
    qwen_voices = res_qwen.json()
    qwen_ids = [v["id"] for v in qwen_voices]
    assert "vivian" in qwen_ids or len(qwen_ids) > 0

    # 4. GET /api/providers/cheaperinference/voices?model=gemini-3.8-flash-lite-tts
    res = client.get("/api/providers/cheaperinference/voices?model=gemini-3.8-flash-lite-tts")
    assert res.status_code == 200
    voices = res.json()
    ids = [v["id"] for v in voices]
    assert set(ids) == {"Puck", "Kore", "Leda", "Fenrir", "Aoede", "Charon"}

    # 5. GET /api/providers/cheaperinference/voices?model=tts-1
    res = client.get("/api/providers/cheaperinference/voices?model=tts-1")
    assert res.status_code == 200
    voices = res.json()
    ids = [v["id"] for v in voices]
    assert set(ids) == {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}


def test_canonical_voice_resolver():
    """Verify resolve_tts_voice accurately resolves voices and handles fallbacks."""
    # Gemini: valid voices
    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "en", config="Kore")
    assert req == "Kore" and eff == "Kore" and fb is False

    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "hi", config="Puck")
    assert req == "Puck" and eff == "Puck" and fb is False

    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "ar", config="Leda")
    assert req == "Leda" and eff == "Leda" and fb is False

    # Gemini: invalid voice fallback to language default
    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "en", config="invalid_voice")
    assert req == "invalid_voice" and eff == "Kore" and fb is True

    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "hi", config="invalid_voice")
    assert req == "invalid_voice" and eff == "Puck" and fb is True

    # OpenAI: valid voices
    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", config="alloy")
    assert req == "alloy" and eff == "alloy" and fb is False

    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", config="nova")
    assert req == "nova" and eff == "nova" and fb is False

    # OpenAI: cross-provider voice (Gemini's Puck) fallback
    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", config="Puck")
    assert req == "Puck" and eff == "alloy" and fb is True

    # OpenRouter ElevenLabs
    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", config="george")
    assert req == "george" and eff == "george" and fb is False

    req, eff, fb = resolve_tts_voice("openrouter", "elevenlabs/eleven-v4-turbo", "en", config="alloy")
    assert req == "alloy" and eff == "george" and fb is True

    # CheaperInference Gemini vs OpenAI
    req, eff, fb = resolve_tts_voice("cheaperinference", "gemini-3.8-flash-lite-tts", "en", config="Kore")
    assert req == "Kore" and eff == "Kore" and fb is False

    req, eff, fb = resolve_tts_voice("cheaperinference", "tts-1", "en", config="onyx")
    assert req == "onyx" and eff == "onyx" and fb is False


def test_post_providers_test_tts_audio_preview_mock(client):
    """Verify POST /api/providers/test returns valid audio_preview data URL."""
    fake_audio_bytes = b"ID3FakeMp3AudioDataForPreviewTesting"

    class FakeHttpxResponse:
        status_code = 200
        content = fake_audio_bytes
        headers = {"content-type": "audio/mpeg"}
        text = "ok"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = FakeHttpxResponse()

        payload = {
            "provider": "openai",
            "capability": "tts",
            "model": "tts-1",
            "voice_id": "alloy",
            "api_key": "test-key-mock"
        }
        res = client.post("/api/providers/test", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert "audio_preview" in data
        assert data["audio_preview"].startswith("data:audio/mp3;base64,") or data["audio_preview"].startswith("data:audio/mpeg;base64,")

        # Verify synthesized phrase format in HTTP payload call
        call_kwargs = mock_post.call_args[1]
        req_json = call_kwargs.get("json", {})
        assert req_json["input"] == "Hello! This is alloy on openai."
        assert req_json["voice"] == "alloy"
        assert req_json["model"] == "tts-1"
        assert req_json.get("response_format") == "mp3"

        # Verify capabilities_verified contains audio_preview
        assert data["capabilities_verified"]["audio_preview"] == data["audio_preview"]
        assert data["capabilities_verified"]["voice_id"] == "alloy"


def test_post_providers_test_gemini_tts_mock(client):
    """Verify POST /api/providers/test returns valid audio/wav preview for Gemini."""
    mock_audio_data = "UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA="

    class FakeOutputAudio:
        data = mock_audio_data

    class FakeInteraction:
        output_audio = FakeOutputAudio()

    fake_client = MagicMock()
    fake_client.aio.interactions.create = AsyncMock(return_value=FakeInteraction())

    with patch("google.genai.Client", return_value=fake_client):
        payload = {
            "provider": "gemini",
            "capability": "tts",
            "model": "gemini-3.8-flash-lite-tts",
            "voice_id": "Kore",
            "api_key": "test-gemini-key"
        }
        res = client.post("/api/providers/test", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["audio_preview"] == f"data:audio/wav;base64,{mock_audio_data}"
        assert data["capabilities_verified"]["audio_preview"] == data["audio_preview"]
        assert data["capabilities_verified"]["voice_id"] == "Kore"
        assert data["capabilities_verified"]["provider"] == "gemini"

        # Verify call arguments to Gemini
        call_kwargs = fake_client.aio.interactions.create.call_args[1]
        assert call_kwargs["model"] == "gemini-3.8-flash-lite-tts"
        assert call_kwargs["generation_config"]["speech_config"][0]["voice"] == "Kore"
        input_data = call_kwargs["input"]
        assert "Hello! This is Kore on gemini." in str(input_data)


def test_post_providers_test_openrouter_pcm_conversion(client):
    """Verify raw PCM bytes from OpenRouter are wrapped into a valid playable RIFF WAV data URI."""
    raw_pcm_bytes = b"\x00\x00" * 4800  # 4800 samples of 16-bit silence

    class FakePcmResponse:
        status_code = 200
        content = raw_pcm_bytes
        headers = {"content-type": "audio/pcm;rate=24000;channels=1"}
        text = "ok"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = FakePcmResponse()

        payload = {
            "provider": "openrouter",
            "capability": "tts",
            "model": "qwen/qwen3-tts-1.7b",
            "voice_id": "vivian",
            "api_key": "test-key-mock"
        }
        res = client.post("/api/providers/test", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["audio_preview"].startswith("data:audio/wav;base64,")

        # Decode base64 to verify RIFF and WAVE header
        raw_b64 = data["audio_preview"].replace("data:audio/wav;base64,", "")
        decoded = base64.b64decode(raw_b64)
        assert decoded.startswith(b"RIFF")
        assert decoded[8:12] == b"WAVE"


def test_post_providers_test_cheaperinference_tts_mock(client):
    """Verify CheaperInference TTS preview correctly maps Gemini vs OpenAI voices without fallback mismatch."""
    fake_wav_bytes = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"

    class FakeWavResponse:
        status_code = 200
        content = fake_wav_bytes
        headers = {"content-type": "audio/wav"}
        text = "ok"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = FakeWavResponse()

        payload = {
            "provider": "cheaperinference",
            "capability": "tts",
            "model": "gemini-3.8-flash-lite-tts",
            "voice_id": "Kore",
            "api_key": "ci-test-key"
        }
        res = client.post("/api/providers/test", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["audio_preview"].startswith("data:audio/wav;base64,")

        call_kwargs = mock_post.call_args[1]
        req_json = call_kwargs.get("json", {})
        assert req_json["model"] == "gemini-3.8-flash-lite-tts"
        assert req_json["voice"] == "Kore"
        assert req_json["input"] == "Hello! This is Kore on cheaperinference."


