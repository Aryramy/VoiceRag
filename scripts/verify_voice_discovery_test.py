"""Comprehensive verification script for backend dynamic voice discovery and test validator.

Tests:
1. GET /api/providers/{provider}/voices for gemini, openai, openrouter, cheaperinference.
2. POST /api/providers/test with capability='tts' for valid and invalid voice_ids on gemini and openai.
3. Language-specific TTS voice resolution (get_tts_voice) in app/config.py for non-Gemini providers.
"""

import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app
from app.config import Settings
from app.core.registry import registry

def verify_all():
    client = TestClient(app)
    results = []
    
    print("\n--- 1. Testing GET /api/providers/{provider}/voices ---")
    for provider in ["gemini", "openai", "openrouter", "cheaperinference"]:
        resp = client.get(f"/api/providers/{provider}/voices")
        assert resp.status_code == 200, f"Expected 200 for {provider}, got {resp.status_code}: {resp.text}"
        voices = resp.json()
        assert isinstance(voices, list), f"Expected list of voice personas for {provider}, got {type(voices)}"
        assert len(voices) > 0, f"Expected non-empty voices list for {provider}"
        
        # Verify schema
        first_voice = voices[0]
        assert "id" in first_voice, f"Missing 'id' in voice persona: {first_voice}"
        assert "name" in first_voice, f"Missing 'name' in voice persona: {first_voice}"
        print(f"[{provider.upper()}] Returned {len(voices)} voices. Sample: {first_voice['id']} -> {first_voice['name']}")
        results.append((f"GET /api/providers/{provider}/voices", "PASS", f"{len(voices)} voices found"))

    # Test invalid provider voices endpoint
    resp_invalid = client.get("/api/providers/unknown_provider_xyz/voices")
    assert resp_invalid.status_code == 404, f"Expected 404 for unknown provider, got {resp_invalid.status_code}"
    print("[INVALID PROVIDER] Correctly returned 404 for unknown provider")
    results.append(("GET /api/providers/unknown_provider_xyz/voices (404 check)", "PASS", "HTTP 404 returned"))

    print("\n--- 2. Testing config get_tts_voice language support ---")
    custom_cfg = Settings(
        TTS_PROVIDER="openai",
        TTS_MODEL="tts-1",
        TTS_VOICE="alloy",
        TTS_VOICE_EN="alloy",
        TTS_VOICE_HI="nova",
        TTS_VOICE_AR="onyx",
        GEMINI_TTS_VOICE_EN="Kore",
        GEMINI_TTS_VOICE_HI="Puck",
        GEMINI_TTS_VOICE_AR="Leda"
    )
    # Non-Gemini language-specific voices
    assert custom_cfg.get_tts_voice("en") == "alloy", f"Expected alloy, got {custom_cfg.get_tts_voice('en')}"
    assert custom_cfg.get_tts_voice("hi") == "nova", f"Expected nova, got {custom_cfg.get_tts_voice('hi')}"
    assert custom_cfg.get_tts_voice("ar") == "onyx", f"Expected onyx, got {custom_cfg.get_tts_voice('ar')}"
    print("[CONFIG NON-GEMINI] EN -> alloy, HI -> nova, AR -> onyx verified!")
    results.append(("Config non-Gemini multilingual voice resolution", "PASS", "en:alloy, hi:nova, ar:onyx"))

    print("\n--- 3. Testing POST /api/providers/test with capability='tts' ---")

    # A. Gemini valid voice
    gemini_valid_payload = {
        "provider": "gemini",
        "capability": "tts",
        "voice_id": "Kore"
    }
    resp_gem_valid = client.post("/api/providers/test", json=gemini_valid_payload)
    assert resp_gem_valid.status_code == 200
    data_gem_valid = resp_gem_valid.json()
    print(f"[GEMINI VALID VOICE] success={data_gem_valid['success']}, latency={data_gem_valid['latency_ms']}ms, message={data_gem_valid['message']}")
    assert data_gem_valid["success"] is True, f"Gemini valid voice test failed: {data_gem_valid}"
    results.append(("POST /api/providers/test (Gemini valid voice 'Kore')", "PASS", data_gem_valid['message']))

    # B. Gemini invalid voice
    gemini_invalid_payload = {
        "provider": "gemini",
        "capability": "tts",
        "voice_id": "InvalidVoiceXYZ_999"
    }
    resp_gem_invalid = client.post("/api/providers/test", json=gemini_invalid_payload)
    assert resp_gem_invalid.status_code == 200
    data_gem_invalid = resp_gem_invalid.json()
    print(f"[GEMINI INVALID VOICE] success={data_gem_invalid['success']}, message={data_gem_invalid['message']}")
    assert data_gem_invalid["success"] is False, f"Gemini invalid voice should have failed: {data_gem_invalid}"
    assert "InvalidVoiceXYZ_999" in data_gem_invalid["message"] or "speaker voice" in data_gem_invalid["message"].lower() or "error" in data_gem_invalid["message"].lower()
    results.append(("POST /api/providers/test (Gemini invalid voice)", "PASS", "Caught invalid voice error properly"))

    # C. OpenAI valid voice
    openai_valid_payload = {
        "provider": "openai",
        "capability": "tts",
        "voice_id": "alloy"
    }
    resp_oai_valid = client.post("/api/providers/test", json=openai_valid_payload)
    assert resp_oai_valid.status_code == 200
    data_oai_valid = resp_oai_valid.json()
    print(f"[OPENAI VALID VOICE] success={data_oai_valid['success']}, latency={data_oai_valid['latency_ms']}ms, message={data_oai_valid['message']}")
    assert data_oai_valid["success"] is True, f"OpenAI valid voice test failed: {data_oai_valid}"
    results.append(("POST /api/providers/test (OpenAI valid voice 'alloy')", "PASS", data_oai_valid['message']))

    # D. OpenAI invalid voice
    openai_invalid_payload = {
        "provider": "openai",
        "capability": "tts",
        "voice_id": "fake_voice_123"
    }
    resp_oai_invalid = client.post("/api/providers/test", json=openai_invalid_payload)
    assert resp_oai_invalid.status_code == 200
    data_oai_invalid = resp_oai_invalid.json()
    print(f"[OPENAI INVALID VOICE] success={data_oai_invalid['success']}, message={data_oai_invalid['message']}")
    assert data_oai_invalid["success"] is False, f"OpenAI invalid voice should have failed: {data_oai_invalid}"
    assert "fake_voice_123" in data_oai_invalid["message"] or "400" in data_oai_invalid["message"]
    results.append(("POST /api/providers/test (OpenAI invalid voice)", "PASS", "Caught 400 error with upstream message"))

    print("\n" + "="*60)
    print("ALL TESTS PASSED SUCCESSFULLY!")
    print("="*60)
    for test_name, status, detail in results:
        print(f"[{status}] {test_name}: {detail}")

if __name__ == "__main__":
    verify_all()
