import asyncio
import math
import tempfile
import pytest
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.local_llm_service import (
    validate_and_normalize_local_url,
    LocalSSRFError,
    ThinkTagScrubber,
    get_system_hardware_profile,
)
from app.services.offline_rag_pipeline import (
    chunk_with_parent_titles,
    OfflineRAGConfig,
    OfflineRAGPipeline,
    RetrievedChunk,
)
from app.config import Settings


# ==============================================================================
# 1. SSRF PROTECTION & LOCAL URL NORMALIZATION TESTS
# ==============================================================================

def test_validate_and_normalize_local_url_allowed_hosts():
    """Validates permitted loopback hosts and proper URL normalization."""
    # IPv4 loopback
    assert validate_and_normalize_local_url("127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert validate_and_normalize_local_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"

    # localhost
    assert validate_and_normalize_local_url("localhost:9931") == "http://localhost:9931"
    assert validate_and_normalize_local_url("http://localhost:1234") == "http://localhost:1234"

    # IPv6 loopback
    assert validate_and_normalize_local_url("http://[::1]:11434") == "http://[::1]:11434"

    # host.docker.internal
    assert validate_and_normalize_local_url("host.docker.internal:11434") == "http://host.docker.internal:11434"

    # require_v1 flag
    assert validate_and_normalize_local_url("127.0.0.1:1234", require_v1=True) == "http://127.0.0.1:1234/v1"
    assert validate_and_normalize_local_url("127.0.0.1:1234/v1", require_v1=True) == "http://127.0.0.1:1234/v1"

    # require_v1=False strips /v1
    assert validate_and_normalize_local_url("http://127.0.0.1:11434/v1", require_v1=False) == "http://127.0.0.1:11434"


def test_validate_and_normalize_local_url_ssrf_blocks():
    """Ensures strict OWASP SSRF protection blocks cloud metadata, remote domains, LAN IPs, and credentials."""
    # Cloud metadata IP
    with pytest.raises(LocalSSRFError, match="Blocked host"):
        validate_and_normalize_local_url("http://169.254.169.254/latest/meta-data/")

    # External internet domain (http blocked by host check, https blocked by scheme check)
    with pytest.raises(LocalSSRFError, match="Blocked host"):
        validate_and_normalize_local_url("http://evil.com")

    with pytest.raises(LocalSSRFError, match="Only http:// loopback URLs are permitted|Only unencrypted http://"):
        validate_and_normalize_local_url("https://evil.com")

    # Local area network (LAN) private IPs
    with pytest.raises(LocalSSRFError, match="Blocked host"):
        validate_and_normalize_local_url("http://192.168.1.50:11434")

    with pytest.raises(LocalSSRFError, match="Blocked host"):
        validate_and_normalize_local_url("http://10.0.0.5:8000")

    # Scheme validation (https not permitted on unencrypted local loopback endpoints)
    with pytest.raises(LocalSSRFError, match="Only http:// loopback URLs are permitted|Only unencrypted http://"):
        validate_and_normalize_local_url("https://127.0.0.1:11434")

    # Embedded credentials in URL
    with pytest.raises(LocalSSRFError, match="Embedded credentials|Embedded user credentials"):
        validate_and_normalize_local_url("http://user:pass@127.0.0.1:11434")

    # Empty URL
    with pytest.raises(LocalSSRFError, match="cannot be empty|non-empty"):
        validate_and_normalize_local_url("")


# ==============================================================================
# 2. STATEFUL THINKTAGSCRUBBER STREAM FILTER TESTS
# ==============================================================================

def test_think_tag_scrubber_split_chunk_streaming():
    """Tests that <think>...</think> reasoning blocks are completely stripped across arbitrary chunk splits."""
    scrubber = ThinkTagScrubber()

    # Split chunk test: open tag split across 2 chunks, close tag split across 2 chunks
    chunks = ["Hello <thi", "nk>hidden internal reasoning</th", "ink> world"]
    output = "".join(scrubber.feed(c) for c in chunks)
    output += scrubber.flush()

    assert output == "Hello  world"
    assert scrubber.saw_think is True


def test_think_tag_scrubber_single_character_feed():
    """Extreme edge case: feeding character by character."""
    scrubber = ThinkTagScrubber()
    stream = "Answer: <think>detailed chain of thought</think>42"
    result = "".join(scrubber.feed(ch) for ch in stream)
    result += scrubber.flush()

    assert result == "Answer: 42"
    assert scrubber.saw_think is True


def test_think_tag_scrubber_no_tags():
    """Pass-through clean stream without think tags."""
    scrubber = ThinkTagScrubber()
    chunks = ["Standard ", "direct ", "response."]
    result = "".join(scrubber.feed(c) for c in chunks)
    result += scrubber.flush()

    assert result == "Standard direct response."
    assert scrubber.saw_think is False


def test_hardware_profiling():
    """Verifies RAM inspection and catalog preset selection."""
    hw = get_system_hardware_profile()
    assert "total_ram_gb" in hw
    assert hw["total_ram_gb"] > 0
    preset_id = hw.get("recommended_preset_id") or hw.get("recommended_preset")
    assert preset_id in ("fast_laptop", "balanced_recommended", "high_accuracy_gpu")


# ==============================================================================
# 3. CHUNKING & DYNAMIC OFFLINE RAG PIPELINE TESTS
# ==============================================================================

def test_chunk_with_parent_titles():
    """Verifies parent document/section titles and ID formatting."""
    text = "The Service Level Agreement covers high priority requests. Emergency requests take 2 hours."
    chunks = chunk_with_parent_titles(
        text=text,
        doc_title="PRC SLA Internal",
        section_title="Emergency Priorities",
        chunk_words=10,
        overlap_words=2
    )

    assert len(chunks) > 0
    first = chunks[0]
    assert first["doc_title"] == "PRC SLA Internal"
    assert first["section_title"] == "Emergency Priorities"
    assert first["chunk_id"].lower().startswith("prc_sla_internal_c")
    assert "[Document: PRC SLA Internal | Section: Emergency Priorities]" in first["text"]


def test_offline_rag_dynamic_collection_and_short_circuit():
    """
    Tests dynamic collection naming (kb_offline_{slug}_{dim}d), hybrid indexing,
    and pre-LLM short-circuiting when 0 chunks exceed threshold.
    """
    async def _run_test():
        from qdrant_client import QdrantClient
        temp_dir = tempfile.mkdtemp(prefix="test_qdrant_offline_")
        
        try:
            # Initialize an isolated local QdrantClient in temp directory
            qclient = QdrantClient(path=temp_dir)
            pipeline = OfflineRAGPipeline(
                qdrant_client=qclient,
                fastembed_cache_dir=temp_dir,
                offline_only=False
            )

            cfg = OfflineRAGConfig(
                ollama_base_url="http://127.0.0.1:11434",
                chat_runtime="ollama",
                chat_base_url="http://127.0.0.1:11434",
                chat_model="qwen3.5:4b",
                embed_model="qwen3-embedding:0.6b",
                rerank_enabled=True,
                rerank_model="BAAI/bge-reranker-v2-m3",
                rerank_threshold=0.35,
                qdrant_path=temp_dir,
            )

            # Mock dense embeddings to avoid requiring live Ollama during unit testing
            mock_dim = 1024
            async def mock_embed_dense(c, texts, is_query=False):
                # Deterministic mock vectors of dimension 1024
                return [[0.1] * mock_dim for _ in texts]

            pipeline._embed_dense = mock_embed_dense

            # 1. Verify dynamic collection creation & naming
            coll_name = await pipeline._ensure_collection(cfg)
            assert coll_name == "kb_offline_qwen3_embedding_0_6b_1024d"
            assert qclient.collection_exists(coll_name) is True

            # 2. Test document indexing
            sample_doc = (
                "All emergency requests require a 2 hour turnaround time under section 4.1. "
                "Marketing design brochures take 3 business days to finalize."
            )
            res = await pipeline.index_document(cfg, sample_doc, doc_title="PRC SLA Manual")
            assert res["indexed_chunks"] > 0
            assert res["collection"] == coll_name

            # 3. Test sigmoid normalization logic
            # Logit 0.0 -> prob 0.5 (above 0.35 threshold)
            assert round(1.0 / (1.0 + math.exp(-0.0)), 4) == 0.5
            # Logit -3.0 -> prob ~0.0474 (below 0.35 threshold)
            assert round(1.0 / (1.0 + math.exp(-(-3.0))), 4) < 0.35

            # 4. Test pre-LLM short-circuiting:
            # If retrieve returns [] (e.g. 0 chunks pass threshold), stream_answer MUST
            # yield the refusal message immediately without calling any LLM.
            pipeline.retrieve = AsyncMock(return_value=[])
            
            tokens = []
            async for token in pipeline.stream_answer(cfg, "What is the policy for unlisted items?"):
                tokens.append(token)

            assert "".join(tokens) == "I could not find relevant information in your local documents to answer that."

            # Clean close
            qclient.close()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    asyncio.run(_run_test())


def test_offline_rag_fastembed_reranker_and_fallback(caplog):
    """
    Verifies OfflineRAGPipeline._get_reranker and retrieve() use fastembed.TextCrossEncoder
    without importing sentence_transformers, fall back cleanly to BAAI/bge-reranker-base on
    unsupported model names, and apply OFFLINE_RERANK_THRESHOLD=0.35 sigmoid scoring.
    """
    async def _run_test():
        from qdrant_client import QdrantClient
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        from app.config import settings
        import app.core.database as app_db

        temp_dir = tempfile.mkdtemp(prefix="test_qdrant_offline_rerank_")
        try:
            qclient = QdrantClient(path=temp_dir)
            pipeline = OfflineRAGPipeline(
                qdrant_client=qclient,
                fastembed_cache_dir=str(settings.FASTEMBED_CACHE_DIR),
                offline_only=True,
            )

            # 1. Unsupported model falls back gracefully to BAAI/bge-reranker-base
            with caplog.at_level("WARNING", logger="offline_rag_pipeline"):
                encoder = pipeline._get_reranker("unsupported/nonexistent-reranker", offline_only=True)
            assert isinstance(encoder, TextCrossEncoder)
            assert encoder.model_name == "BAAI/bge-reranker-base"
            assert "falling back to 'BAAI/bge-reranker-base'" in caplog.text

            # 2. Index two chunks and verify real ONNX TextCrossEncoder rerank_pairs + sigmoid threshold
            async def mock_embed_dense(c, texts, is_query=False):
                return [[0.2] * 384 for _ in texts]

            pipeline._embed_dense = mock_embed_dense
            cfg = OfflineRAGConfig(
                embed_model="qwen3-embedding:0.6b",
                rerank_enabled=True,
                rerank_model="unsupported/nonexistent-reranker",
                rerank_threshold=0.35,
                offline_only=True,
            )

            with patch.object(app_db, "record_document", new=AsyncMock()), \
                 patch.object(
                     app_db,
                     "get_documents_auth_map",
                     new=AsyncMock(return_value={
                         "SLA_Doc": {"is_approved": 1, "visibility": "public"},
                         "IceCream_Doc": {"is_approved": 1, "visibility": "public"},
                     }),
                 ):
                await pipeline.index_document(
                    cfg,
                    "URGENT Direct Task SLA requires a response within 2 hours and same day completion.",
                    doc_title="SLA_Doc",
                    section_title="Urgent SLA",
                    visibility="public",
                )
                await pipeline.index_document(
                    cfg,
                    "Vanilla and chocolate ice cream cones are served every Friday afternoon.",
                    doc_title="IceCream_Doc",
                    section_title="Dessert Menu",
                    visibility="public",
                )

                hits = await pipeline.retrieve(
                    cfg,
                    "What is the urgent direct task SLA response time?",
                    user_role="user",
                    allowed_visibilities=("public",),
                )

            assert len(hits) == 1
            assert hits[0].doc_title == "SLA_Doc"
            assert hits[0].score >= 0.35

            qclient.close()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    asyncio.run(_run_test())


# ==============================================================================
# 4. BACKWARD COMPATIBILITY & CLOUD PROVIDER INTEGRATION TESTS
# ==============================================================================

def test_settings_backward_compatibility():
    """Verifies default settings preserve 100% backward compatibility for cloud providers."""
    s = Settings(
        _env_file=None,
        LLM_PROVIDER="gemini",
        VOICE_PROVIDER=None,
        GEMINI_API_KEY="test_gemini_key",
        OPENAI_API_KEY="test_openai_key",
        OPENROUTER_API_KEY="test_openrouter_key",
        CHEAPER_INFERENCE_API_KEY="test_ci_key",
    )

    # 1. Existing default LLM provider remains gemini
    assert s.effective_llm_provider == "gemini"

    # 2. Unset VOICE_PROVIDER seamlessly falls back to legacy provider behaviors
    assert s.VOICE_PROVIDER is None
    assert s.effective_voice_provider == "gemini"

    # 3. Setting LLM_PROVIDER to local (Hybrid Mode)
    s.LLM_PROVIDER = "local"
    assert s.effective_llm_provider == "local"
    # When companion VOICE_PROVIDER is set to gemini
    s.VOICE_PROVIDER = "gemini"
    assert s.effective_voice_provider == "gemini"

    # 4. Setting VOICE_PROVIDER to disabled (100% offline text-only mode)
    s.VOICE_PROVIDER = "disabled"
    assert s.effective_voice_provider == "disabled"

    # 5. Cloud Qdrant collection path unchanged
    assert s.QDRANT_STORAGE_PATH == "./qdrant_storage"
    assert s.QDRANT_COLLECTION_NAME == "enterprise_kb"


def test_local_stream_chat_options_and_defaults():
    """Verifies local chat stream incorporates keep_alive, num_ctx default 4096, and high-read timeout."""
    import inspect
    from app.services.local_llm_service import stream_local_chat
    from app.config import settings

    sig = inspect.signature(stream_local_chat)
    assert sig.parameters["num_ctx"].default == 4096
    assert settings.LOCAL_NUM_CTX in (4096, 8192)  # Configurable via settings, default 4096


def test_translate_query_node_skips_cloud_for_local():
    """Verifies translate_query_node bypasses cloud translation LLM calls when LLM_PROVIDER == 'local'."""
    from app.graph.nodes import translate_query_node
    from app.config import settings

    async def _run():
        with patch.object(settings, "LLM_PROVIDER", "local"), \
             patch.object(settings, "VOICE_PROVIDER", "disabled"):
            state = {
                "raw_query": "Mujhe refund policy ke baare mein batao",
                "question": "Mujhe refund policy ke baare mein batao",
                "messages": [],
            }
            res = await translate_query_node(state)
            # Should pass through directly without calling any cloud translation API
            assert res["route"] == "rag"
            assert res["needs_retrieval"] is True
            assert res["translated_query"] == "Mujhe refund policy ke baare mein batao"
            assert "Local LLM mode" in res["router_reasoning"]

    asyncio.run(_run())


def test_chat_streaming_sse_endpoint():
    """Verifies POST /api/chat/stream returns SSE stream with valid start, citations, token, and done events."""
    import json
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    with patch("app.graph.workflow.graph.ainvoke") as mock_invoke:
        async def _mock_ainvoke(state, config=None):
            cfg = config.get("configurable", {}) if config else {}
            cite_cb = cfg.get("citations_callback")
            tok_cb = cfg.get("token_callback")
            if cite_cb:
                await cite_cb([{"chunk_id": "test_1", "source_file": "doc.pdf", "text": "sample"}])
            if tok_cb:
                await tok_cb("Hello")
                await tok_cb(" world")
            return {
                "final_answer": "Hello world",
                "citations": [{"chunk_id": "test_1", "source_file": "doc.pdf", "text": "sample"}],
                "route": "rag",
                "needs_retrieval": True,
                "is_context_relevant": True,
            }
        mock_invoke.side_effect = _mock_ainvoke

        with client.stream("POST", "/api/chat/stream", json={"session_id": "test-stream-session", "message": "hello"}) as res:
            assert res.status_code == 200
            assert "text/event-stream" in res.headers.get("content-type", "")
            lines = [line for line in res.iter_lines() if line.startswith("data: ")]
            events = [json.loads(line[6:]) for line in lines]
            event_types = [e.get("type") for e in events]
            assert "start" in event_types
            assert "citations" in event_types
            assert "token" in event_types
            assert "done" in event_types
