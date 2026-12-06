# Graph Report - VoiceRag  (2026-12-06)

## Corpus Check
- 219 files · ~212,503 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 3, .example 2, .ini 1)

## Summary
- 2454 nodes · 5568 edges · 141 communities (92 shown, 49 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 235 edges (avg confidence: 0.92)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `40bbe662`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Settings
- local-llm/[[...path]]/route.ts
- app/services/offline_rag_pipeline.py
- As-Built Architecture & System Report: Production Agentic RAG Voice Assistant
- frontend/package.json
- adapters.py
- nodes.py
- qdrant_client.py
- test_rbac_phase2.py
- entrypoint
- VoiceRag — Unified AI Provider Configuration Design Proposal
- 4. Detailed Case-by-Case Breakdown
- lucide-react
- csrf.py
- test_rbac_phase4.py
- Backend & Core
- get_provider_models
- chat.py
- Detailed Roadmap Initiatives
- app/page.tsx
- Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)
- test_unified_ai_configuration.py
- test_rbac_phase4.py
- admin.py
- normalize_transcript
- settings/page.tsx
- is_noise_or_phantom
- 2. Detailed Capability Investigation by Provider
- local_llm_routes.py
- next
- compilerOptions
- publish_voice_metadata
- RomanizingSTTWrapper
- 3. High-Impact Industry Use Cases
- Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)
- router.py
- login
- VoiceRag — Implementation Blueprint: Unified AI Configuration System
- os
- 1. REST Endpoints Specification
- record_usage_background
- offline_rag_routes.py
- os
- SourcesDrawer.tsx
- 1. Acceptance Testing Strategy by Implementation Brick
- 2. Component Responsibilities & Boundaries
- ThinkTagScrubber
- admin_router.py
- test_negative_queries_fail_closed_in_retrieve_node
- test_model_aware_voices.py
- authFetch
- 3. Comprehensive Codebase UI Defect Analysis
- test_conversational_utterances_routed_to_social
- invitations.py
- SemanticRouter
- TestSemanticRouterClassification
- test_telemetry_analytics.py
- Executive Product Brief: VoiceRag Platform
- ChatBox.tsx
- TestSemanticRouterGuardrails
- app/services/offline_rag_pipeline.py
- livekit_control.py
- time
- test_livekit_worker_voice_binding.py
- Technology Stack Specification & Bill of Materials
- prewarm_fnc
- GeminiTTSAdapter
- VoiceRag — Settings Gap Analysis & Proposed Unified Configuration Evaluation
- test_settings_api.py
- translate_query_node
- 3. Deep-Dive Provider Specifications
- settings.py
- detect_user_language
- test_rbac_phase1.py
- GeminiLiveTTSAdapter
- core/database.py
- users/page.tsx
- [...path]/route.ts
- package.json
- registry.py
- workflow.py
- is_masked_or_sentinel
- main.py
- TestFastAPIInternalRouteEndpoint
- test_qdrant_outage_handling.py
- get_current_user
- Implementation Sequence: The Seven Bricks
- bffProxy.ts
- token/route.ts
- 2. Detailed Feature Inventory by Category
- VoiceRag — Provider & Model Integration Audit
- apiClient.ts
- _login
- VoiceRag — Unified AI Configuration File Change Matrix
- SlidingWindowRateLimiter
- proxyToBackend
- [id]/route.ts
- agent/route.ts
- settings/route.ts
- breakdown/route.ts
- login/route.ts
- logout/route.ts
- voices/route.ts
- providers/route.ts
- test/route.ts
- reindex/route.ts
- status/route.ts
- sources/route.ts
- get_agent_settings
- LocalSSRFError
- 4. Dynamic Model Discovery API Design
- test_realtime_thinking_hook_crash_safe_and_non_mutating

## God Nodes (most connected - your core abstractions)
1. `proxyToBackend()` - 58 edges
2. `entrypoint()` - 55 edges
3. `AuthenticatedUser` - 53 edges
4. `react` - 52 edges
5. `next` - 44 edges
6. `Settings` - 43 edges
7. `search_qdrant()` - 41 edges
8. `lucide-react` - 41 edges
9. `authFetch()` - 39 edges
10. `translate_query_node()` - 37 edges

## Surprising Connections (you probably didn't know these)
- `A. LLM Orchestration & Reasoning` --references--> `extract_openai_usage()`  [INFERRED]
  docs/audits/unified-ai-configuration/PROVIDER_INTEGRATION_MATRIX.md → app/core/pricing.py
- `2. OpenAI` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/PROVIDER_CAPABILITY_MATRIX.md → app/config.py
- `2.2 Databases & Persistent Stores` --references--> `ConfigSyncManager`  [INFERRED]
  docs/rbac_architecture.md → app/worker/livekit_worker.py
- `2.1 Runtime & Multi-Process Topology` --references--> `SemanticRouter`  [INFERRED]
  docs/rbac_architecture.md → app/core/semantic_router.py
- `7. `app/worker/adapters.py`` --references--> `GeminiTTSAdapter`  [INFERRED]
  docs/architecture/unified-configuration/FILE_CHANGE_MATRIX.md → app/worker/adapters.py

## Import Cycles
- None detected.

## Communities (141 total, 49 thin omitted)

### Community 0 - "Settings"
Cohesion: 0.06
Nodes (23): Settings, 1. Prioritized Risk Matrix, 2. Resolved Audit Contradictions, 3. Architectural Alternatives Evaluated, 4. Explicit Owner Decision Points, 5. Verification Sign-Off, Alternative 1: Worker Synchronization Mechanism, Alternative 2: Configuration Persistence Storage (+15 more)

### Community 1 - "local-llm/[[...path]]/route.ts"
Cohesion: 0.13
Nodes (13): DELETE, dynamic, GET, POST, proxyLocalLlm(), PUT, DELETE, dynamic (+5 more)

### Community 2 - "app/services/offline_rag_pipeline.py"
Cohesion: 0.09
Nodes (9): chunk_with_parent_titles(), close_offline_rag_pipeline(), init_offline_rag_pipeline(), RetrievedChunk, test_chat_streaming_sse_endpoint(), test_chunk_with_parent_titles(), test_hardware_profiling(), test_local_stream_chat_options_and_defaults() (+1 more)

### Community 3 - "As-Built Architecture & System Report: Production Agentic RAG Voice Assistant"
Cohesion: 0.05
Nodes (37): chunk_markdown_file(), ingest_knowledge_base(), 1.1 High-Level Overview, 1.2 Key System Capabilities, 1. Executive Summary & Core Features, 2.1 Frontend Stack (Next.js 14 App Router), 2.2 Backend Stack (FastAPI & LangGraph Engine), 2.3 Underlying Local Infrastructure (+29 more)

### Community 4 - "frontend/package.json"
Cohesion: 0.06
Nodes (41): dependencies, clsx@^2.1.0, @livekit/components-react@^2.6.0, @livekit/components-styles@^1.1.0, livekit-server-sdk@^2.6.0, lucide-react@^0.350.0, next@14.2.0, react@^18.2.0 (+33 more)

### Community 5 - "adapters.py"
Cohesion: 0.07
Nodes (14): expand_query_for_retrieval(), build_gemini_live_instructions(), create_realtime_model(), _extract_chunk_section_and_page(), retrieve_kb_tool_payload(), test_create_tts_adapter_never_returns_gemini_live_wrapper(), test_gemini_live_five_policy_regression_cases(), search_knowledge_base() (+6 more)

### Community 6 - "nodes.py"
Cohesion: 0.14
Nodes (16): token_callback(), get_cached_rag_result(), set_cached_rag_result(), abstain_node(), _emit_token(), generate_answer_node(), _emit_token(), _node_channel() (+8 more)

### Community 7 - "qdrant_client.py"
Cohesion: 0.09
Nodes (16): get_telemetry_context(), build_visibility_filter(), embed_texts_for_provider(), _extract_lexical_anchors(), get_active_collection_info(), get_dense_embeddings(), get_embeddings(), get_sparse_embeddings() (+8 more)

### Community 8 - "test_rbac_phase2.py"
Cohesion: 0.12
Nodes (11): create_access_token(), decode_access_token(), _get_jwt_secret(), JWTValidationError, _extract_token_from_invite_url(), test_concurrent_invite_redemption_allows_exactly_one_success(), test_delete_user_authorization_fk_audit_and_session_invalidation(), test_invitation_lifecycle_hash_storage_and_single_use() (+3 more)

### Community 9 - "entrypoint"
Cohesion: 0.05
Nodes (42): close_db_connection(), install_realtime_thinking_hook(), pop_realtime_thinking_tokens(), entrypoint(), _cleanup_and_shutdown(), _cleanup_standard_session(), idle_config_watcher(), idle_live_config_watcher() (+34 more)

### Community 10 - "VoiceRag — Unified AI Provider Configuration Design Proposal"
Cohesion: 0.09
Nodes (21): 10. Audit Sign-Off, 1. High-Level Proposed Architecture, 2.1 UI Layout Specification, 2. Recommended UI Structure, 3.1 Existing State Assessment, 3.2 Proposed Centralized Provider Registry Model, 3.3 Provider Capability Registration Matrix, 3. Capability-Aware Provider Registry Design (+13 more)

### Community 11 - "4. Detailed Case-by-Case Breakdown"
Cohesion: 0.07
Nodes (28): 1. Executive Performance Summary, 2. Metric Methodology & Evaluation Rubric, 3. Comprehensive Test Results Table, 4. Detailed Case-by-Case Breakdown, 5. Failure & Hallucination Analysis, 6. Recommendations for Production Hardening, Case #18: Which evaluation rubrics in ai-evaluation specifically target retrieval drift and attribution errors in voice RAG?, RAG Pipeline Evaluation & Factual Accuracy Report (Phase 4) (+20 more)

### Community 12 - "lucide-react"
Cohesion: 0.07
Nodes (30): AdminRetrievalPage(), DEFAULT_SETTINGS, RetrievalSettings, AIProviderId, CURATED_PRESETS, LocalEngineStatus, LocalPreset, ModelItem (+22 more)

### Community 13 - "csrf.py"
Cohesion: 0.25
Nodes (5): _csrf_hmac_key(), enforce_csrf(), generate_csrf_token(), validate_origin_header(), verify_csrf_token_signature()

### Community 14 - "test_rbac_phase4.py"
Cohesion: 0.13
Nodes (9): _get_target_url(), run_migrations_offline(), run_migrations_online(), upgrade(), _configure_sqlite_pragmas(), create_auth_engine(), _ensure_sqlite_dir(), get_auth_db() (+1 more)

### Community 15 - "Backend & Core"
Cohesion: 0.15
Nodes (13): 1. `app/config.py`, 2. `app/api/settings.py`, 3. `app/core/database.py`, 3. Existing Files to Modify, 4. `app/api/chat.py` & `app/graph/nodes.py`, 5. `app/core/qdrant_client.py` & `app/api/upload.py`, 6. `app/worker/livekit_worker.py`, 7. `app/worker/adapters.py` (+5 more)

### Community 16 - "get_provider_models"
Cohesion: 0.10
Nodes (18): ConnectionTestRequest, ConnectionTestResponse, DiscoveredModelItem, _fetch_openrouter_speech_models_data(), _get_api_key_for_provider(), _get_base_url_for_provider(), get_provider_models(), get_provider_voices() (+10 more)

### Community 17 - "chat.py"
Cohesion: 0.14
Nodes (18): _assert_session_access(), ChatRequest, ChatResponse, _check_session_still_active(), CitationItem, delete_chat_session(), get_client_sources(), get_history() (+10 more)

### Community 18 - "Detailed Roadmap Initiatives"
Cohesion: 0.09
Nodes (21): 1.1 What Is Already Working Exceptionally Well, 1.2 Architectural Differentiation, 1. Standalone Vector Database & Multi-Node Database Migration, 1. Technical Evaluation & Key Accomplishments, 2.1 Storage & Concurrency Bottlenecks, 2.2 Ingestion & Parsing Limitations, 2.3 Retrieval & Search Limitations, 2. Current Technical Limitations & Bottlenecks (+13 more)

### Community 19 - "app/page.tsx"
Cohesion: 0.08
Nodes (24): livekit-client@^2.5.0, ChatMessage, ClientWorkspacePage(), LIVEKIT_AUDIO_CONFIG, LIVEKIT_ROOM_OPTIONS, STARTER_PROMPTS, AgentVoiceBadge(), AudioDeviceResilience() (+16 more)

### Community 20 - "Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)"
Cohesion: 0.10
Nodes (20): 1.1 Environment Configuration (`.env.local`), 1.2 Package Dependencies (`package.json`), 1. Environment Variables & Package Specification, 1. System Constraints & Environmental Rules, 2. Directory Layout (Next.js 14 App Router), 2. Project Directory Structure, 3. Dependency Specification (`requirements.txt`), 3. Server-Side Token Route (`src/app/api/token/route.ts`) (+12 more)

### Community 21 - "test_unified_ai_configuration.py"
Cohesion: 0.10
Nodes (9): client(), test_config_precedence_explicit_provider(), test_connection_test_endpoint(), test_discovery_models_endpoint(), test_discovery_providers_endpoint(), test_embedding_dimension_conflict_guard_409(), test_rag_reindex_status_endpoint(), test_registry_operational_providers() (+1 more)

### Community 22 - "test_rbac_phase4.py"
Cohesion: 0.06
Nodes (26): execute_blue_green_reindex(), get_reindex_status(), ReindexRequest, ReindexStatusResponse, trigger_reindex(), chunk_text(), process_document_background(), upload_document() (+18 more)

### Community 23 - "admin.py"
Cohesion: 0.06
Nodes (32): AdminSettingsUpdateRequest, ApprovalUpdateRequest, export_admin_analytics_csv(), get_admin_analytics(), get_admin_analytics_events(), get_admin_conversation_drilldown(), get_admin_diagnostics(), get_admin_settings() (+24 more)

### Community 24 - "normalize_transcript"
Cohesion: 0.04
Nodes (19): classify_social_intent(), detect_social_language(), get_noise_or_phantom_reason(), is_confirmation_prompt(), normalize_transcript(), select_social_response(), select_meta_or_social_response(), test_canonical_provider_and_real_token_extraction() (+11 more)

### Community 25 - "settings/page.tsx"
Cohesion: 0.09
Nodes (33): CATEGORY_TABS, CategoryTabItem, SettingsPage(), SettingsPageInner(), AutoRouterTab(), AutoRouterTabProps, CapabilityCard(), CapabilityCardProps (+25 more)

### Community 26 - "is_noise_or_phantom"
Cohesion: 0.16
Nodes (3): is_noise_or_phantom(), test_gate1_noise_filtering_scenarios(), TestNoiseAndPhantomGating

### Community 27 - "2. Detailed Capability Investigation by Provider"
Cohesion: 0.11
Nodes (18): 2.1 OpenAI, 2.2 Google Gemini (Google GenAI), 2.3 OpenRouter, 2.5 Anthropic, 2.6 Groq, 2.7 xAI, 2.8 Mistral AI, 2. Detailed Capability Investigation by Provider (+10 more)

### Community 28 - "local_llm_routes.py"
Cohesion: 0.11
Nodes (15): detect_local_servers(), get_local_catalog(), get_local_status(), pull_local_model(), PullModelRequest, test_connection(), TestConnectionRequest, auto_detect_local_servers() (+7 more)

### Community 29 - "next"
Cohesion: 0.07
Nodes (31): AcceptInvitePage(), InviteInspectResult, AdminRootLayout(), AnalyticsDashboardInner(), AnalyticsDashboardPage(), AnalyticsOverview, ApiUsageRecord, ConversationSummary (+23 more)

### Community 30 - "compilerOptions"
Cohesion: 0.11
Nodes (17): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+9 more)

### Community 32 - "RomanizingSTTWrapper"
Cohesion: 0.08
Nodes (18): RomanizingSTTWrapper, 1.1 Secret Storage & Database Inspection, 1.2 Encryption at Rest, 1.3 Credential Duplication & Cross-Capability Reuse, 1.5 Tenant Isolation, 1.6 Hot Reload vs Server Restart Lifecycle, 1.7 Credential Validation Mechanisms, 1. System Credential Management & Security Audit (+10 more)

### Community 33 - "3. High-Impact Industry Use Cases"
Cohesion: 0.12
Nodes (16): 1. Executive Summary: What Problem Does VoiceRag Solve?, 1. Government & Citizen Services, 2. Business Value Drivers, 2. Universities & Higher Education, 3. Corporate Organizations (Internal Knowledge Base & HR), 3. High-Impact Industry Use Cases, 4. Current Platform Capabilities vs. Roadmap Potential, 4. Healthcare Institutions & Clinics (+8 more)

### Community 34 - "Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)"
Cohesion: 0.12
Nodes (16): 1. LiveKit Local Server (`.\bin\livekit-server.exe`), 2. Python Virtual Environment (`.venv`) & Backend Packages (`requirements.txt`), 3. Frontend Web Packages (`frontend\node_modules`), 4. Environment Files (`.env` and `frontend\.env.local`), Alternative: Manual Startup (Without `start_dev.py`), Architecture Overview, Dependencies Installed After Cloning (In Simple Words), Environmental Constraints & User-Space Mandate (+8 more)

### Community 35 - "router.py"
Cohesion: 0.10
Nodes (16): clear_csrf_cookie(), set_csrf_cookie(), AuthBase, AuthAclState, _prevent_audit_delete(), _prevent_audit_update(), User, UserSession (+8 more)

### Community 36 - "login"
Cohesion: 0.24
Nodes (5): client_ip_from_request(), accept_invite(), invite_status(), login(), logout()

### Community 37 - "VoiceRag — Implementation Blueprint: Unified AI Configuration System"
Cohesion: 0.25
Nodes (7): 1. Scope Constraints, 2. Core Architectural Principles, Architectural Principles & Scope Boundaries, Executive Summary, Success Criteria & Sign-Off Checklist, System Architecture Diagram, VoiceRag — Implementation Blueprint: Unified AI Configuration System

### Community 38 - "os"
Cohesion: 0.10
Nodes (12): boot_servers(), check_livekit_port(), check_virtual_env(), cleanup_stale_ports(), cleanup_stale_qdrant_locks(), run_preflight_tests(), _accept_invite_in_context(), e2e_stack() (+4 more)

### Community 39 - "1. REST Endpoints Specification"
Cohesion: 0.13
Nodes (14): 1.1 `GET /api/settings`, 1.2 `POST /api/settings`, 1.3 `GET /api/models`, 1.4 `POST /api/models/test`, 1.5 `POST /api/worker/sync`, 1.6 `POST /api/vector/migrate`, 1. REST Endpoints Specification, 2. Configuration Precedence Engine & Bug Resolution (+6 more)

### Community 40 - "record_usage_background"
Cohesion: 0.09
Nodes (19): _on_telemetry_task_done(), record_api_usage(), record_usage_background(), record_usage_event(), _utc_iso_now(), calculate_cost(), calculate_cost_detailed(), extract_gemini_usage() (+11 more)

### Community 41 - "offline_rag_routes.py"
Cohesion: 0.14
Nodes (9): chat_offline(), ChatRequest, get_offline_rag_status(), ingest_document(), IngestRequest, stream_rag_chat(), is_masked_key(), resolve_local_api_key() (+1 more)

### Community 42 - "os"
Cohesion: 0.05
Nodes (16): check_model_files_exist(), get_http_client(), get_reranker(), init_reranker(), SemanticRouteResult, check_semantic_route(), test_calibrated_relevance_gating_sla_vs_offtopic(), test_fastembed_cache_dir_configuration() (+8 more)

### Community 43 - "SourcesDrawer.tsx"
Cohesion: 0.08
Nodes (27): AdminAnalyticsPage(), AnalyticsApiResponse, AnalyticsOverview, DailyMetric, EventsResponse, fmtInt(), fmtUsd(), ModelMetric (+19 more)

### Community 44 - "1. Acceptance Testing Strategy by Implementation Brick"
Cohesion: 0.14
Nodes (13): 1. Acceptance Testing Strategy by Implementation Brick, 2. Backward Compatibility Verification Plan, 3. Failure & Rollback Plans per Implementation Brick, 4. Post-Implementation Verification Checklist, Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI (+5 more)

### Community 45 - "2. Component Responsibilities & Boundaries"
Cohesion: 0.14
Nodes (13): 1. High-Level Architectural Topology, 2.1 Next.js 14 Frontend Application, 2.2 FastAPI Backend Gateway, 2.3 LiveKit Agent Worker & Audio Pipeline, 2.4 LangGraph State Machine, 2.5 Storage Tier (SQLite & Embedded Qdrant), 2. Component Responsibilities & Boundaries, 3.1 Document Ingestion & Indexing Workflow (+5 more)

### Community 46 - "ThinkTagScrubber"
Cohesion: 0.23
Nodes (4): ThinkTagScrubber, test_think_tag_scrubber_no_tags(), test_think_tag_scrubber_single_character_feed(), test_think_tag_scrubber_split_chunk_streaming()

### Community 47 - "admin_router.py"
Cohesion: 0.08
Nodes (23): cleanup_invitations_endpoint(), create_user_invitation(), delete_user(), _ensure_utc(), get_audit_logs(), list_users(), revoke_user_invitation(), update_user() (+15 more)

### Community 48 - "test_negative_queries_fail_closed_in_retrieve_node"
Cohesion: 0.29
Nodes (3): test_negative_queries_fail_closed_in_retrieve_node(), test_negative_queries_strict_fallback_and_zero_citations_end_to_end(), test_positive_sla_queries_multi_chunk_recall()

### Community 49 - "test_model_aware_voices.py"
Cohesion: 0.11
Nodes (8): client(), test_api_provider_voices_endpoints(), test_canonical_voice_resolver(), test_post_providers_test_cheaperinference_tts_mock(), test_post_providers_test_gemini_tts_mock(), test_post_providers_test_openrouter_pcm_conversion(), test_post_providers_test_tts_audio_preview_mock(), test_registry_get_voices_per_model()

### Community 50 - "authFetch"
Cohesion: 0.22
Nodes (11): DocumentUploader(), DocumentUploaderProps, UnifiedAiSettings(), fetchLlm(), fetchTts(), fetchVoices(), SidebarProps, DocumentInfo (+3 more)

### Community 51 - "3. Comprehensive Codebase UI Defect Analysis"
Cohesion: 0.33
Nodes (6): 3.1 Duplicate Settings Across Tabs, 3.2 Confusing Provider & Model Selection, 3.3 Hardcoded Model Lists in Frontend, 3.4 Dead & Disconnected Options (Shown in UI, Ignored in Backend), 3.5 Backend Options Not Exposed in UI, 3. Comprehensive Codebase UI Defect Analysis

### Community 53 - "invitations.py"
Cohesion: 0.15
Nodes (16): get_user_invitations(), record_audit_event(), accept_invitation_transactional(), cleanup_non_pending_invitations(), compute_invitation_status(), create_invitation(), delete_non_pending_invitation(), _ensure_utc() (+8 more)

### Community 56 - "test_telemetry_analytics.py"
Cohesion: 0.09
Nodes (12): auth_db_session(), get_session_factory(), reset_auth_engine(), get_capabilities_for_role(), init_db_sync(), client(), setup_test_db(), auth_client() (+4 more)

### Community 57 - "Executive Product Brief: VoiceRag Platform"
Cohesion: 0.20
Nodes (9): 1. Product Introduction, 2. What VoiceRag Does, 3. Key Features & Highlights, 4. Target Audiences & Beneficiaries, 5. Technology Highlights, 6. Current Status & Strategic Roadmap, Current Status: Fully Functional Developer & Internal Prototype, Executive Product Brief: VoiceRag Platform (+1 more)

### Community 58 - "ChatBox.tsx"
Cohesion: 0.31
Nodes (7): ChatBox(), ChatBoxProps, ChatMessageItem(), Message, Citation, CitationViewer(), CitationViewerProps

### Community 60 - "app/services/offline_rag_pipeline.py"
Cohesion: 0.12
Nodes (6): OfflineRAGConfig, OfflineRAGPipeline, test_offline_rag_dynamic_collection_and_short_circuit(), _run_test(), test_offline_rag_pipeline_pre_retrieval_visibility_filter(), _run_offline()

### Community 61 - "livekit_control.py"
Cohesion: 0.39
Nodes (7): _evict_rooms(), evict_session_voice_rooms(), evict_user_voice_rooms(), list_rooms_for_session(), list_rooms_for_user(), _livekit_http_url(), unregister_voice_room()

### Community 62 - "time"
Cohesion: 0.10
Nodes (17): get_chat_history(), save_chat_message(), _db_persist_worker(), handle_user_query(), _maybe_autotitle_session(), main(), run_evaluation(), extract_json_from_response() (+9 more)

### Community 63 - "test_livekit_worker_voice_binding.py"
Cohesion: 0.05
Nodes (28): get_voice_display_name(), resolve_tts_voice(), create_tts_adapter(), _map_openrouter_voice(), _update_voice(), publish_voice_metadata(), test_cheaper_inference_canonical_provider_id_normalization(), test_cheaper_inference_voice_precedence_over_legacy_gemini_key() (+20 more)

### Community 64 - "Technology Stack Specification & Bill of Materials"
Cohesion: 0.25
Nodes (7): 1. Master Technology Stack Table, 2. Model Bill of Materials (BOM), 3. Fallback Providers & Cascade Configuration, 4. Installed Packages vs. Actively Used Dependencies, 5. External Services & Paid API Footprint, Primary Configured Models, Technology Stack Specification & Bill of Materials

### Community 66 - "GeminiTTSAdapter"
Cohesion: 0.18
Nodes (5): GeminiTTSAdapter, C. Text-to-Speech (TTS), 9.1 Compatibility Matrix, 9.2 Structured Implementation Roadmap (For Future Phases), 9. Backward Compatibility & Implementation Recommendations

### Community 67 - "VoiceRag — Settings Gap Analysis & Proposed Unified Configuration Evaluation"
Cohesion: 0.33
Nodes (5): 1. Proposed User Experience vs Current Reality, 4.1 Collection Immutability in Qdrant, 4. Embedding Dimension & Vector Store Deep-Dive, 5. Architectural Recommendations for Unified Design, VoiceRag — Settings Gap Analysis & Proposed Unified Configuration Evaluation

### Community 68 - "test_settings_api.py"
Cohesion: 0.08
Nodes (21): 1. Executive Architectural Summary, 1. `sessions` Table, 2. `chat_history` Table, 2. Complete Repository Structure, 3.2 Frontend Dependencies (`frontend/package.json`), 3. Technology Stack & Dependency Inspection, 3. `uploaded_documents` Table, 4.1 Relational Storage: SQLite (`app.db`) (+13 more)

### Community 69 - "translate_query_node"
Cohesion: 0.10
Nodes (6): translate_query_node(), 7.3 Deterministic Zero-LLM Abstention Gate, TestConversationalIntelligence, test_conversational_utterance_slips_past_gate2_skips_qdrant(), test_translate_query_node_skips_cloud_for_local(), _run()

### Community 71 - "3. Deep-Dive Provider Specifications"
Cohesion: 0.18
Nodes (10): 1. Five-Level Provider Capability State Model, 1. Google Gemini, 2. Master Capability Matrix (Phase 1 Providers), 2. OpenAI, 3. Deep-Dive Provider Specifications, 3. OpenRouter, 4. CheaperInference.com, 4. Verification Evidence Standards Summary (+2 more)

### Community 72 - "settings.py"
Cohesion: 0.11
Nodes (20): update_admin_settings(), clear_model_cache(), AgentSettingsPayload, CategoryGroup, get_current_setting(), get_settings(), mask_secret(), reset_agent_settings() (+12 more)

### Community 73 - "detect_user_language"
Cohesion: 0.10
Nodes (12): detect_is_hinglish(), detect_user_language(), create_stt_adapter(), strip_citations_for_tts(), B. Speech-to-Text (STT), test_adapters_instantiation(), test_audio_pipeline_multilingual(), test_graph_state_and_workflow_structure() (+4 more)

### Community 74 - "test_rbac_phase1.py"
Cohesion: 0.11
Nodes (16): sanitize_audit_details(), bootstrap_initial_admin(), AuthAuditLog, check_needs_rehash(), hash_password(), is_weak_password(), PasswordPolicyError, validate_password_policy() (+8 more)

### Community 75 - "GeminiLiveTTSAdapter"
Cohesion: 0.15
Nodes (4): GeminiLiveTTSAdapter, _GeminiLiveTTSChunkedStream, _GeminiTTSChunkedStream, _openai_update_voice()

### Community 76 - "core/database.py"
Cohesion: 0.08
Nodes (20): get_breakdown(), get_conversation_drilldown(), get_overview(), list_conversations_analytics(), get_uploaded_documents(), _build_analytics_where(), _cleanup_aiosqlite_connections(), ensure_owned_session() (+12 more)

### Community 78 - "users/page.tsx"
Cohesion: 0.13
Nodes (19): ACTION_FILTERS, AdminAuditLogsPage(), AuditLogEntry, AdminDiagnosticsPage(), DiagnosticInfo, AdminDoc, AdminDocumentsPage(), MigrationReport (+11 more)

### Community 79 - "[...path]/route.ts"
Cohesion: 0.25
Nodes (7): DELETE, dynamic, GET, handleAdminProxy(), PATCH, POST, PUT

### Community 80 - "package.json"
Cohesion: 0.67
Nodes (3): dependencies, @m4ykeldev/notebooklm-mcp@^0.5.1, @m4ykeldev/notebooklm-mcp

### Community 81 - "registry.py"
Cohesion: 0.20
Nodes (6): CapabilitySpec, CapabilityType, ModelSpec, ProviderMetadata, ProviderRegistry, VoicePersona

### Community 89 - "workflow.py"
Cohesion: 0.12
Nodes (11): AgenticVoiceState, route_after_query_analysis(), route_after_retrieval(), 1. Executive Summary, 2. Consolidated Pytest Run Details, 3. Observed Warnings & Non-Production Items, Breakdown by Security & Functional Domain, VoiceRAG Production RBAC V3 — Security & Regression Test Report (+3 more)

### Community 90 - "is_masked_or_sentinel"
Cohesion: 0.25
Nodes (7): is_masked_or_sentinel(), 1.4 Exposure of Secrets in Frontend API Responses, 5.1 Architecture Overview, 5.2 Settings Display, Configuration, and Retrieval, 5.3 Settings Persistence & Atomic File Writing, 5.4 Scope and Lifecycle Evaluation, 5. Existing Settings Architecture

### Community 91 - "main.py"
Cohesion: 0.07
Nodes (22): internal_route_endpoint(), InternalRouteRequest, InternalRouteResponse, run_auth_migrations(), get_auth_engine(), get_internal_service_token(), require_internal_service(), register_voice_room() (+14 more)

### Community 93 - "test_qdrant_outage_handling.py"
Cohesion: 0.12
Nodes (9): QdrantUnavailableError, _svc_headers(), test_generate_answer_node_preserves_technical_error(), test_health_reports_false_when_qdrant_unavailable(), test_health_reports_qdrant_ready_and_indexed_chunks(), test_internal_search_returns_503_when_qdrant_client_is_none(), test_internal_search_returns_503_when_search_raises_qdrant_unavailable(), test_live_query_rejection_criteria_performance_and_accuracy() (+1 more)

### Community 94 - "get_current_user"
Cohesion: 0.13
Nodes (11): get_current_user(), require_admin(), extract_session_token(), 5.1 FastAPI Routes (`app/main.py` & `app/api/*`) — All 51 Bindings Classified, 8. Migration Strategy & Phased Implementation Roadmap, 1. Architecture & Module Map, 2. Deployment & Operational Notes, Backend Authentication & Authorization (`app/auth/`) (+3 more)

### Community 96 - "Implementation Sequence: The Seven Bricks"
Cohesion: 0.25
Nodes (8): Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI, Brick 5: Smart Auto Router, Brick 6: Worker & Pipeline Synchronization, Brick 7: Embedding Migration & Multi-Vector Strategy, Implementation Sequence: The Seven Bricks

### Community 97 - "bffProxy.ts"
Cohesion: 0.16
Nodes (12): dynamic, POST(), dynamic, GET(), dynamic, GET(), POST(), appendSetCookies() (+4 more)

### Community 102 - "token/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 103 - "2. Detailed Feature Inventory by Category"
Cohesion: 0.17
Nodes (11): 1. Executive Capability Summary, 2. Detailed Feature Inventory by Category, Category A: Knowledge Management & Ingestion, Category B: Document Processing & Extraction, Category C: RAG, Retrieval & Vector Search, Category D: AI & Language Model Orchestration, Category E: Voice AI & WebRTC Pipeline, Category F: User Interface & Experience (+3 more)

### Community 105 - "VoiceRag — Provider & Model Integration Audit"
Cohesion: 0.14
Nodes (13): _patched_openai_chunked_run(), 1. Provider Integration Matrix Overview, 2.4 CheaperInference.com, 3.1 Clarification: OpenRouter Native Auto Router vs VoiceRag Smart Auto Router, 3.2 OpenRouter Implementation Details, 3. Special Investigation: OpenRouter & Auto Router Architecture, 4. Special Investigation: CheaperInference.com Reality Check, 5. Embeddings Reality Check (All Providers) (+5 more)

### Community 109 - "apiClient.ts"
Cohesion: 0.39
Nodes (6): LegacyAdminLoginRedirect(), RedirectHandler(), LoginPage(), SignInForm(), MUTATING_METHODS, sanitizeReturnUrl()

### Community 110 - "_login"
Cohesion: 0.25
Nodes (4): _login(), test_analytics_api_reconciliation_filtering_and_csv_sanitization(), _seed_events(), test_rag_generate_answer_node_writes_reconciled_telemetry()

### Community 112 - "VoiceRag — Unified AI Configuration File Change Matrix"
Cohesion: 0.29
Nodes (6): 1. Overview of Codebase Modifications, 2. New Modules to Create, 4. Modification Dependency Graph, 5. Rollback & Safety Checklist per File, Modification Summary, VoiceRag — Unified AI Configuration File Change Matrix

### Community 114 - "proxyToBackend"
Cohesion: 0.13
Nodes (15): dynamic, GET(), dynamic, GET(), dynamic, GET(), dynamic, POST() (+7 more)

### Community 115 - "[id]/route.ts"
Cohesion: 0.50
Nodes (3): DELETE(), dynamic, PATCH()

### Community 116 - "agent/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 118 - "settings/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 148 - "4. Dynamic Model Discovery API Design"
Cohesion: 0.50
Nodes (4): 4.1 Proposed Endpoints, 4.2 Endpoint Response Schema, 4.3 Upstream Discovery Implementation Strategy, 4. Dynamic Model Discovery API Design

## Knowledge Gaps
- **49 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `GeminiTTSAdapter` connect `GeminiTTSAdapter` to `Settings`, `RomanizingSTTWrapper`, `adapters.py`, `VoiceRag — Implementation Blueprint: Unified AI Configuration System`, `3. Deep-Dive Provider Specifications`, `record_usage_background`, `detect_user_language`, `GeminiLiveTTSAdapter`, `Backend & Core`, `3. Comprehensive Codebase UI Defect Analysis`, `test_livekit_worker_voice_binding.py`?**
  _High betweenness centrality (0.261) - this node is a cross-community bridge._
- **Are the 6 inferred relationships involving `entrypoint()` (e.g. with `.effective_voice_provider()` and `rpc_cancel_turn()`) actually correct?**
  _`entrypoint()` has 6 INFERRED edges - model-reasoned connections that need verification._
- **Should `Settings` be split into smaller, more focused modules?**
  _Cohesion score 0.05536723163841808 - nodes in this community are weakly interconnected._
- **Why does `3. Existing Files to Modify` connect `Backend & Core` to `VoiceRag — Unified AI Configuration File Change Matrix`?**
  _High betweenness centrality (0.244) - this node is a cross-community bridge._
- **Are the 4 inferred relationships involving `AuthenticatedUser` (e.g. with `chat_offline()` and `get_me()`) actually correct?**
  _`AuthenticatedUser` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Should `local-llm/[[...path]]/route.ts` be split into smaller, more focused modules?**
  _Cohesion score 0.13333333333333333 - nodes in this community are weakly interconnected._
- **Why does `7. `app/worker/adapters.py`` connect `Backend & Core` to `GeminiTTSAdapter`?**
  _High betweenness centrality (0.244) - this node is a cross-community bridge._