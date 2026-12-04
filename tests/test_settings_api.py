import os
import shutil
import pytest
from fastapi.testclient import TestClient
from app.main import app
import app.api.settings as settings_api


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    """
    Creates an isolated copy of the real .env file and points settings_api.ENV_FILE_PATH to it.
    Restores the original path after test.
    """
    original_env_path = settings_api.ENV_FILE_PATH
    temp_env = tmp_path / ".env.test"

    # Seed with known realistic structure containing comments and values
    content = """# OpenRouter API Configuration
OPENROUTER_API_KEY=sk-or-test-key-00000000005a9b
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_CHAT_MODEL=openai/gpt-4o-mini

# LiveKit WebRTC Configuration
LIVEKIT_URL=ws://127.0.0.1:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret

# Qdrant Local Configuration
QDRANT_STORAGE_PATH=./qdrant_storage
QDRANT_COLLECTION_NAME=enterprise_kb
FALLBACK_SCORE_THRESHOLD=0.30

# Provider Selection
LLM_PROVIDER=gemini
STT_PROVIDER=gemini
TTS_PROVIDER=openai
GEMINI_API_KEY=AQ.FakeTestGeminiKey000000000000000000000000000000000
"""
    temp_env.write_text(content, encoding="utf-8")
    monkeypatch.setattr(settings_api, "ENV_FILE_PATH", str(temp_env))

    yield str(temp_env)

    # Clean up
    monkeypatch.setattr(settings_api, "ENV_FILE_PATH", original_env_path)


def test_get_settings_categories_and_masking(client, isolated_env):
    """Verify that GET /api/settings returns all 9 categories with sensitive keys masked."""
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()

    # Check categories structure
    assert "categories" in data
    assert "effective" in data
    assert len(data["categories"]) >= 9

    cat_map = {c["category_id"]: c for c in data["categories"]}
    expected_categories = [
        "providers", "gemini", "gemini_voices", "openrouter",
        "cheaper_inference", "stt_tts_overrides", "llm_embedding_overrides",
        "livekit", "qdrant_rag"
    ]
    for exp_id in expected_categories:
        assert exp_id in cat_map

    # Check masking of secrets
    openrouter_items = {item["key"]: item for item in cat_map["openrouter"]["settings"]}
    assert "OPENROUTER_API_KEY" in openrouter_items
    secret_item = openrouter_items["OPENROUTER_API_KEY"]
    assert secret_item["is_secret"] is True
    assert secret_item["is_set"] is True
    assert "..." in secret_item["value"]
    assert not secret_item["value"].startswith("sk-or-test-key-")

    # Check livekit secret masking
    livekit_items = {item["key"]: item for item in cat_map["livekit"]["settings"]}
    assert livekit_items["LIVEKIT_API_SECRET"]["is_secret"] is True
    assert livekit_items["LIVEKIT_API_SECRET"]["value"] == "********"

    # Check non-secret key value
    qdrant_items = {item["key"]: item for item in cat_map["qdrant_rag"]["settings"]}
    assert qdrant_items["FALLBACK_SCORE_THRESHOLD"]["is_secret"] is False
    assert qdrant_items["FALLBACK_SCORE_THRESHOLD"]["value"] == "0.30"


def test_post_settings_update_safe_values(client, isolated_env):
    """Verify updating non-secret settings safely modifies the env file while preserving comments."""
    payload = {
        "settings": {
            "FALLBACK_SCORE_THRESHOLD": "0.45",
            "GEMINI_TTS_DEFAULT_VOICE": "Puck"
        }
    }
    response = client.post("/api/settings", json=payload)
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["status"] == "success"
    assert "FALLBACK_SCORE_THRESHOLD" in res_data["updated_keys"]

    # Verify content in isolated .env file
    with open(isolated_env, "r", encoding="utf-8") as f:
        file_content = f.read()

    assert "FALLBACK_SCORE_THRESHOLD=0.45" in file_content
    assert "# Qdrant Local Configuration" in file_content  # Comment preserved
    assert "# OpenRouter API Configuration" in file_content  # Comment preserved
    assert "OPENROUTER_API_KEY=sk-or-test-key-00000000005a9b" in file_content


def test_post_settings_masked_sentinel_not_overwritten(client, isolated_env):
    """Verify that submitting masked strings or asterisks does not overwrite real secrets."""
    payload = {
        "settings": {
            "OPENROUTER_API_KEY": "sk-or-...5a9b",
            "GEMINI_API_KEY": "********",
            "FALLBACK_SCORE_THRESHOLD": "0.35"
        }
    }
    response = client.post("/api/settings", json=payload)
    assert response.status_code == 200
    res_data = response.json()

    assert "OPENROUTER_API_KEY" in res_data["ignored_keys"]
    assert "GEMINI_API_KEY" in res_data["ignored_keys"]
    assert "FALLBACK_SCORE_THRESHOLD" in res_data["updated_keys"]

    with open(isolated_env, "r", encoding="utf-8") as f:
        file_content = f.read()

    # Secrets must retain their original values exactly
    assert "OPENROUTER_API_KEY=sk-or-test-key-00000000005a9b" in file_content
    assert "GEMINI_API_KEY=AQ.FakeTestGeminiKey000000000000000000000000000000000" in file_content
    assert "FALLBACK_SCORE_THRESHOLD=0.35" in file_content


def test_post_settings_new_real_secret_updates(client, isolated_env):
    """Verify that providing an actual new unmasked secret successfully updates the key."""
    new_gemini_key = "AIzaSyD-NEW-GENUINE-KEY-12345"
    payload = {
        "settings": {
            "GEMINI_API_KEY": new_gemini_key
        }
    }
    response = client.post("/api/settings", json=payload)
    assert response.status_code == 200
    res_data = response.json()
    assert "GEMINI_API_KEY" in res_data["updated_keys"]

    with open(isolated_env, "r", encoding="utf-8") as f:
        file_content = f.read()

    assert f"GEMINI_API_KEY={new_gemini_key}" in file_content


def test_settings_diagnostic_and_health(client, isolated_env):
    """Verify diagnostic and health endpoints respond with required parameters."""
    res_diag = client.get("/api/settings/diagnostic")
    assert res_diag.status_code == 200
    diag_data = res_diag.json()
    assert diag_data["status"] == "ok"
    assert "livekit" in diag_data
    assert "qdrant" in diag_data
    assert "providers" in diag_data

    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json()["status"] == "ok"

    res_token = client.get("/api/get-join-token?room_name=test-room&participant_name=test-user")
    assert res_token.status_code == 200
    token_data = res_token.json()
    assert "token" in token_data
    assert token_data["room"] == "test-room"
