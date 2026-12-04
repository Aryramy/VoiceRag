"""Unit and Integration Tests for Unified AI Provider Configuration System."""

import os
import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.core.registry import registry, CapabilityType
from app.api.settings import write_config_version_atomic, CONFIG_VERSION_FILE


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_registry_operational_providers():
    """Verify that ProviderRegistry registers all 5 required operational providers."""
    providers = registry.list_providers()
    provider_ids = [p.id for p in providers]
    assert "gemini" in provider_ids
    assert "openai" in provider_ids
    assert "openrouter" in provider_ids
    assert "cheaperinference" in provider_ids
    assert "local" in provider_ids

    # Check capabilities
    gemini = registry.get_provider("gemini")
    assert gemini is not None
    assert CapabilityType.LLM in gemini.capabilities
    assert CapabilityType.STT in gemini.capabilities
    assert CapabilityType.TTS in gemini.capabilities
    assert CapabilityType.EMBEDDING in gemini.capabilities

    local_prov = registry.get_provider("local")
    assert local_prov is not None
    assert local_prov.requires_key is False
    assert CapabilityType.EMBEDDING in local_prov.capabilities
    local_models = registry.get_models("local", CapabilityType.EMBEDDING)
    assert any(m.dimensions == 384 for m in local_models)


def test_config_precedence_explicit_provider():
    """Verify that user's explicit LLM_PROVIDER setting is respected without OpenRouter hijacking."""
    # Test OpenAI explicit selection
    original_llm = settings.LLM_PROVIDER
    try:
        settings.LLM_PROVIDER = "openai"
        assert settings.effective_llm_provider == "openai"
        assert "gpt-4o" in settings.effective_chat_model

        # Test CheaperInference explicit selection
        settings.LLM_PROVIDER = "cheaper_inference"
        assert settings.effective_llm_provider == "cheaperinference"
        assert "deepseek" in settings.effective_chat_model.lower() or "gpt" in settings.effective_chat_model.lower()

        # Test Gemini explicit selection
        settings.LLM_PROVIDER = "gemini"
        if settings.GEMINI_API_KEY:
            assert settings.effective_llm_provider == "gemini"
            assert "gemini" in settings.effective_chat_model.lower()
    finally:
        settings.LLM_PROVIDER = original_llm


def test_discovery_providers_endpoint(client):
    """Verify GET /api/providers returns capability-filtered providers and active selections."""
    res = client.get("/api/providers")
    assert res.status_code == 200
    data = res.json()
    assert "providers" in data
    assert "active_defaults" in data

    providers = data["providers"]
    assert len(providers) >= 5
    p_ids = [p["id"] for p in providers]
    assert "gemini" in p_ids
    assert "local" in p_ids
    assert "openai" in p_ids

    # Filter by capability
    res_stt = client.get("/api/providers?capability=stt")
    assert res_stt.status_code == 200
    stt_p_ids = [p["id"] for p in res_stt.json()["providers"]]
    assert "local" not in stt_p_ids  # Local only supports embedding


def test_discovery_models_endpoint(client):
    """Verify GET /api/providers/{provider}/models returns curated or dynamic models with caching."""
    res_local = client.get("/api/providers/local/models?capability=embedding")
    assert res_local.status_code == 200
    data = res_local.json()
    assert data["provider"] == "local"
    assert len(data["models"]) > 0
    assert data["models"][0]["dimensions"] == 384

    res_gemini_tts = client.get("/api/providers/gemini/models?capability=tts")
    assert res_gemini_tts.status_code == 200
    tts_models = res_gemini_tts.json()["models"]
    assert any("gemini-3.8" in m["id"] for m in tts_models)


def test_connection_test_endpoint(client):
    """Verify POST /api/providers/test executes lightweight capability checks."""
    # Test local embedding (should always succeed with zero network)
    payload = {
        "provider": "local",
        "capability": "embedding",
        "model": "BAAI/bge-small-en-v1.5"
    }
    res = client.post("/api/providers/test", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["latency_ms"] >= 0
    assert data["capabilities_verified"]["dimensions"] == 384


def test_embedding_dimension_conflict_guard_409(client):
    """Verify POST /api/settings rejects dimension mismatches with HTTP 409 when unconfirmed."""
    payload = {
        "settings": {
            "EMBEDDING_MODEL": "text-embedding-3-small",
            "EMBEDDING_PROVIDER": "openai"
        },
        "confirm_migration": False
    }
    res = client.post("/api/settings", json=payload)
    assert res.status_code == 409
    data = res.json()
    assert "detail" in data
    detail = data["detail"]
    assert detail["migration_required"] is True
    assert detail["current_dim"] == 384
    assert detail["target_dim"] == 1536


def test_rag_reindex_status_endpoint(client):
    """Verify GET /api/rag/reindex/status returns operational telemetry."""
    res = client.get("/api/rag/reindex/status")
    assert res.status_code == 200
    data = res.json()
    assert "status" in data
    assert "target_dim" in data
    assert data["active_collection"] == "enterprise_kb"


def test_turn_boundary_version_stamp():
    """Verify that write_config_version_atomic updates .config_version.json atomically."""
    write_config_version_atomic(["TEST_KEY_1", "TEST_KEY_2"])
    assert os.path.exists(CONFIG_VERSION_FILE)
    with open(CONFIG_VERSION_FILE, "r", encoding="utf-8") as f:
        version_data = json.load(f)
    assert "version" in version_data
    assert "timestamp" in version_data
    assert "TEST_KEY_1" in version_data["updated_keys"]
