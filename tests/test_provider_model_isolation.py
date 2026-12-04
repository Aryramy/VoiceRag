"""Unit and regression tests verifying strict cross-provider model and voice isolation
across all 4 supported providers: Gemini, OpenAI, OpenRouter, and CheaperInference.
"""

import sys
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import app
from app.config import settings, resolve_tts_voice, Settings
from app.core.registry import registry, CapabilityType


def test_discovery_endpoints_for_all_four_providers():
    """Verify discovery endpoint returns strictly isolated, capability-matching models for all 4 providers."""
    client = TestClient(app)

    # 1. Gemini
    res_gemini_tts = client.get("/api/providers/gemini/models?capability=tts")
    assert res_gemini_tts.status_code == 200
    gemini_tts_ids = {m["id"] for m in res_gemini_tts.json()["models"]}
    assert "gemini-3.8-flash-lite-tts" in gemini_tts_ids
    assert not any("tts-1" in m for m in gemini_tts_ids)
    assert not any("eleven" in m for m in gemini_tts_ids)

    # 2. OpenAI
    res_openai_tts = client.get("/api/providers/openai/models?capability=tts")
    assert res_openai_tts.status_code == 200
    openai_tts_ids = {m["id"] for m in res_openai_tts.json()["models"]}
    assert "tts-1" in openai_tts_ids
    assert "tts-1-hd" in openai_tts_ids
    assert "gpt-4o-mini-tts" in openai_tts_ids
    assert not any("gemini" in m for m in openai_tts_ids)
    assert not any("eleven" in m for m in openai_tts_ids)

    # 3. OpenRouter
    res_openrouter_tts = client.get("/api/providers/openrouter/models?capability=tts")
    assert res_openrouter_tts.status_code == 200
    openrouter_tts_ids = {m["id"] for m in res_openrouter_tts.json()["models"]}
    assert "elevenlabs/eleven-v4-turbo" in openrouter_tts_ids
    assert "gemini-3.8-flash-lite-tts" not in openrouter_tts_ids
    assert not any("tts-1" == m for m in openrouter_tts_ids)
    assert all("/" in m for m in openrouter_tts_ids)

    # 4. CheaperInference
    res_ci_tts = client.get("/api/providers/cheaperinference/models?capability=tts")
    assert res_ci_tts.status_code == 200
    ci_tts_ids = {m["id"] for m in res_ci_tts.json()["models"]}
    assert "gemini-3.8-flash-lite-tts" in ci_tts_ids
    assert "tts-1" in ci_tts_ids
    assert not any("eleven" in m for m in ci_tts_ids)


def test_effective_model_cross_contamination_prevention():
    """Verify settings properties reject cross-contaminated env values."""
    s = Settings()

    # OpenAI with contaminated Gemini values in env
    s.LLM_PROVIDER = "openai"
    s.TTS_PROVIDER = "openai"
    s.OPENAI_CHAT_MODEL = "gemini-3.6-flash"  # Stale contaminated value
    s.OPENAI_TTS_MODEL = "gemini-2.5-flash-preview-tts"  # Stale contaminated value
    s.TTS_MODEL = "gemini-2.5-flash-preview-tts"  # Stale contaminated value

    assert s.effective_chat_model == "gpt-4o-mini", f"Expected gpt-4o-mini fallback, got {s.effective_chat_model}"
    assert s.effective_tts_model == "tts-1", f"Expected tts-1 fallback, got {s.effective_tts_model}"

    # CheaperInference with contaminated ElevenLabs value
    s.LLM_PROVIDER = "cheaperinference"
    s.TTS_PROVIDER = "cheaperinference"
    s.TTS_MODEL = "elevenlabs/eleven-v4-turbo"

    assert s.effective_tts_model == "gemini-3.8-flash-lite-tts", f"Expected fallback, got {s.effective_tts_model}"

    # OpenRouter with contaminated Gemini value
    s.LLM_PROVIDER = "openrouter"
    s.TTS_PROVIDER = "openrouter"
    s.TTS_MODEL = "gemini-3.8-flash-tts"

    assert "gemini" not in s.effective_tts_model.lower()


def test_voice_resolution_strictness():
    """Verify voice resolution returns only provider-compatible voices."""
    # OpenAI must never return Gemini or ElevenLabs voices
    req, eff, fb = resolve_tts_voice("openai", "tts-1", "en", requested_voice="Kore")
    assert eff in {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
    assert eff != "Kore"
    assert fb is True

    # Gemini must never return OpenAI voices
    req, eff, fb = resolve_tts_voice("gemini", "gemini-3.8-flash-lite-tts", "en", requested_voice="alloy")
    assert eff in {"Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"}
    assert eff != "alloy"
    assert fb is True


def test_provider_base_url_and_api_key_strict_isolation():
    """Verify effective_llm_base_url and effective_llm_api_key strictly isolate credentials per provider."""
    s = Settings()
    s.CHEAPER_INFERENCE_API_KEY = "ci_live_test123"
    s.OPENROUTER_API_KEY = "sk-or-v1-test456"
    s.OPENAI_API_KEY = "sk-proj-test789"
    s.GEMINI_API_KEY = "AIzaSyTest000"

    # Generic contamination in env
    s.LLM_API_KEY = "sk-or-v1-contaminated-openrouter-key"
    s.LLM_BASE_URL = "https://openrouter.ai/api/v1"

    # 1. When CheaperInference is selected
    s.LLM_PROVIDER = "cheaperinference"
    assert s.effective_llm_provider == "cheaperinference"
    assert s.effective_llm_base_url == "https://api.cheaperinference.com/v1"
    assert s.effective_llm_api_key == "ci_live_test123"

    # 2. When OpenRouter is selected
    s.LLM_PROVIDER = "openrouter"
    s.LLM_BASE_URL = "https://api.cheaperinference.com/v1"  # Contaminated with CheaperInference
    s.LLM_API_KEY = "ci_live_test123"  # Contaminated with CheaperInference
    assert s.effective_llm_provider == "openrouter"
    assert s.effective_llm_base_url == "https://openrouter.ai/api/v1"
    assert s.effective_llm_api_key == "sk-or-v1-test456"

    # 3. When OpenAI is selected
    s.LLM_PROVIDER = "openai"
    s.LLM_BASE_URL = "https://openrouter.ai/api/v1"  # Contaminated with OpenRouter
    assert s.effective_llm_provider == "openai"
    assert s.effective_llm_base_url == "https://api.openai.com/v1"
    assert s.effective_llm_api_key == "sk-proj-test789"

    # 4. When Gemini is selected
    s.LLM_PROVIDER = "gemini"
    assert s.effective_llm_provider == "gemini"
    assert s.effective_llm_api_key == "AIzaSyTest000"

