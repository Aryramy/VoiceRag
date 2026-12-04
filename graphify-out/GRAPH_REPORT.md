# Graph Report - VoiceRag  (2026-12-04)

## Corpus Check
- 180 files · ~163,754 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 6 file(s) not represented in the graph (top: (none) 3, .example 2, .css 1)

## Summary
- 1909 nodes · 3742 edges · 116 communities (81 shown, 35 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 152 edges (avg confidence: 0.91)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `5fbdea12`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Settings
- offline-rag/[[...path]]/route.ts
- test_livekit_worker_gating.py
- As-Built Architecture & System Report: Production Agentic RAG Voice Assistant
- frontend/package.json
- adapters.py
- livekit_worker.py
- strip_citations_for_tts
- entrypoint
- VoiceRag — Unified AI Provider Configuration Design Proposal
- 4. Detailed Case-by-Case Breakdown
- lucide-react
- test_provider_connection
- .effective_llm_provider
- Backend & Core
- get_provider_models
- chat.py
- Detailed Roadmap Initiatives
- app/page.tsx
- Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)
- test_unified_ai_configuration.py
- select_social_response
- test_phase1_dual_workspace.py
- TestNormalization
- settings/page.tsx
- is_noise_or_phantom
- VoiceRag — Provider & Model Integration Audit
- local_llm_routes.py
- AdminSidebar.tsx
- compilerOptions
- .check_and_reload_if_needed
- main.py
- 3. High-Impact Industry Use Cases
- Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)
- auth.py
- resolve_tts_voice
- Implementation Sequence: The Seven Bricks
- start_dev.py
- 1. REST Endpoints Specification
- adapters.py
- VoiceRag — Risk and Decision Register
- search_qdrant
- SourcesDrawer.tsx
- 1. Acceptance Testing Strategy by Implementation Brick
- 2. Component Responsibilities & Boundaries
- ThinkTagScrubber
- dependencies
- calculate_cost
- test_model_aware_voices.py
- lucide-react
- retrieve_kb_tool_payload
- config.py
- .effective_tts_provider
- semantic_router.py
- TestSemanticRouterClassification
- database.py
- Executive Product Brief: VoiceRag Platform
- ChatBox.tsx
- TestSemanticRouterGuardrails
- app/services/offline_rag_pipeline.py
- upload_admin_document
- run_evaluations.py
- test_livekit_worker_voice_binding.py
- Technology Stack Specification & Bill of Materials
- test_defect_fixes.py
- 2. Resolved Audit Contradictions
- 3. Comprehensive Codebase UI Defect Analysis
- 4.1 Relational Storage: SQLite (`app.db`)
- test_conversational_intelligence_flow.py
- rag.py
- 3. Deep-Dive Provider Specifications
- settings.py
- create_tts_adapter
- update_admin_settings
- normalize_transcript
- admin.py
- local-llm/[[...path]]/route.ts
- upload/route.ts
- [...path]/route.ts
- package.json
- registry.py
- GeminiLiveTTSAdapter
- mask_secret
- internal_router.py
- TestFastAPIInternalRouteEndpoint
- app/analytics/page.tsx
- test_effective_model_cross_contamination_prevention
- test_negative_queries_fail_closed_in_retrieve_node
- app/layout.tsx
- token/route.ts
- scripts
- prewarm_fnc
- tailwindcss
- test_translate_query_node_skips_cloud_for_local
- next

## God Nodes (most connected - your core abstractions)
1. `entrypoint()` - 49 edges
2. `react` - 46 edges
3. `Settings` - 38 edges
4. `next` - 37 edges
5. `lucide-react` - 37 edges
6. `translate_query_node()` - 34 edges
7. `normalize_transcript()` - 34 edges
8. `search_qdrant()` - 33 edges
9. `resolve_tts_voice()` - 29 edges
10. `generate_answer_node()` - 29 edges

## Surprising Connections (you probably didn't know these)
- `2. OpenAI` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/PROVIDER_CAPABILITY_MATRIX.md → app/config.py
- `1. Prioritized Risk Matrix` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/RISK_AND_DECISION_REGISTER.md → app/config.py
- `Contradiction 1: OpenAI Integration & Runtime Verification` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/RISK_AND_DECISION_REGISTER.md → app/config.py
- `7. `app/worker/adapters.py`` --references--> `GeminiTTSAdapter`  [INFERRED]
  docs/architecture/unified-configuration/FILE_CHANGE_MATRIX.md → app/worker/adapters.py
- `Executive Summary` --references--> `GeminiTTSAdapter`  [INFERRED]
  docs/architecture/unified-configuration/IMPLEMENTATION_BLUEPRINT.md → app/worker/adapters.py

## Import Cycles
- None detected.

## Communities (116 total, 35 thin omitted)

### Community 1 - "offline-rag/[[...path]]/route.ts"
Cohesion: 0.29
Nodes (5): DELETE, dynamic, GET, POST, PUT

### Community 2 - "test_livekit_worker_gating.py"
Cohesion: 0.13
Nodes (6): detect_social_language(), test_gate1_noise_filtering_scenarios(), test_gate2_social_classification_and_response(), test_gate3_zero_filler_audio_injection(), test_simulated_gated_turn_flow(), TestSocialLanguageResolver

### Community 3 - "As-Built Architecture & System Report: Production Agentic RAG Voice Assistant"
Cohesion: 0.05
Nodes (35): chunk_markdown_file(), ingest_knowledge_base(), 1.1 High-Level Overview, 1.2 Key System Capabilities, 1. Executive Summary & Core Features, 2.1 Frontend Stack (Next.js 14 App Router), 2.2 Backend Stack (FastAPI & LangGraph Engine), 2.3 Underlying Local Infrastructure (+27 more)

### Community 4 - "frontend/package.json"
Cohesion: 0.16
Nodes (16): devDependencies, autoprefixer@^10.4.0, postcss@^8.4.0, @types/node@^20.0.0, @types/react@^18.2.0, @types/react-dom@^18.2.0, typescript@^5.4.0, name (+8 more)

### Community 5 - "adapters.py"
Cohesion: 0.11
Nodes (6): build_gemini_live_instructions(), create_realtime_model(), test_realtime_model_guardrails_extended_thinking(), test_realtime_model_guardrails_standard_live(), test_realtime_model_live_social_and_tool_handshake(), search_knowledge_base()

### Community 6 - "livekit_worker.py"
Cohesion: 0.09
Nodes (18): AgenticVoiceState, route_after_query_analysis(), route_after_retrieval(), detect_is_hinglish(), detect_user_language(), generate_answer_node(), normalize_context_chunk(), _resolve_llm_provider_name() (+10 more)

### Community 7 - "strip_citations_for_tts"
Cohesion: 0.05
Nodes (32): strip_citations_for_tts(), 1.1 Secret Storage & Database Inspection, 1.2 Encryption at Rest, 1.3 Credential Duplication & Cross-Capability Reuse, 1.4 Exposure of Secrets in Frontend API Responses, 1.5 Tenant Isolation, 1.6 Hot Reload vs Server Restart Lifecycle, 1.7 Credential Validation Mechanisms (+24 more)

### Community 9 - "entrypoint"
Cohesion: 0.10
Nodes (19): entrypoint(), _cleanup_and_shutdown(), _cleanup_standard_session(), on_live_agent_state(), on_live_participant_disconnected(), on_live_session_close(), on_live_speech_created(), on_standard_participant_disconnected() (+11 more)

### Community 10 - "VoiceRag — Unified AI Provider Configuration Design Proposal"
Cohesion: 0.07
Nodes (28): 10. Audit Sign-Off, 1. High-Level Proposed Architecture, 2.1 UI Layout Specification, 2. Recommended UI Structure, 3.1 Existing State Assessment, 3.2 Proposed Centralized Provider Registry Model, 3.3 Provider Capability Registration Matrix, 3. Capability-Aware Provider Registry Design (+20 more)

### Community 11 - "4. Detailed Case-by-Case Breakdown"
Cohesion: 0.07
Nodes (28): 1. Executive Performance Summary, 2. Metric Methodology & Evaluation Rubric, 3. Comprehensive Test Results Table, 4. Detailed Case-by-Case Breakdown, 5. Failure & Hallucination Analysis, 6. Recommendations for Production Hardening, Case #18: Which evaluation rubrics in ai-evaluation specifically target retrieval drift and attribution errors in voice RAG?, RAG Pipeline Evaluation & Factual Accuracy Report (Phase 4) (+20 more)

### Community 12 - "lucide-react"
Cohesion: 0.06
Nodes (38): AdminDoc, AdminDocumentsPage(), AdminRetrievalPage(), DEFAULT_SETTINGS, RetrievalSettings, AIProviderId, CURATED_PRESETS, LocalEngineStatus (+30 more)

### Community 13 - "test_provider_connection"
Cohesion: 0.18
Nodes (5): ConnectionTestRequest, pcm_to_wav(), test_provider_connection(), test_connection(), test_upload_endpoint()

### Community 14 - ".effective_llm_provider"
Cohesion: 0.24
Nodes (3): get_join_token(), test_settings_backward_compatibility(), test_provider_base_url_and_api_key_strict_isolation()

### Community 15 - "Backend & Core"
Cohesion: 0.10
Nodes (19): 1. `app/config.py`, 1. Overview of Codebase Modifications, 2. `app/api/settings.py`, 2. New Modules to Create, 3. `app/core/database.py`, 3. Existing Files to Modify, 4. `app/api/chat.py` & `app/graph/nodes.py`, 4. Modification Dependency Graph (+11 more)

### Community 16 - "get_provider_models"
Cohesion: 0.14
Nodes (15): ConnectionTestResponse, DiscoveredModelItem, _fetch_openrouter_speech_models_data(), _get_api_key_for_provider(), _get_base_url_for_provider(), get_provider_models(), get_provider_voices(), list_registered_providers() (+7 more)

### Community 17 - "chat.py"
Cohesion: 0.11
Nodes (17): ChatRequest, ChatResponse, CitationItem, delete_chat_session(), get_client_sources(), get_history(), get_sessions(), handle_chat() (+9 more)

### Community 18 - "Detailed Roadmap Initiatives"
Cohesion: 0.09
Nodes (21): 1.1 What Is Already Working Exceptionally Well, 1.2 Architectural Differentiation, 1. Standalone Vector Database & Multi-Node Database Migration, 1. Technical Evaluation & Key Accomplishments, 2.1 Storage & Concurrency Bottlenecks, 2.2 Ingestion & Parsing Limitations, 2.3 Retrieval & Search Limitations, 2. Current Technical Limitations & Bottlenecks (+13 more)

### Community 19 - "app/page.tsx"
Cohesion: 0.12
Nodes (13): 6.1 Frontend Interface Architecture, ChatMessage, ClientWorkspacePage(), LIVEKIT_AUDIO_CONFIG, LIVEKIT_ROOM_OPTIONS, STARTER_PROMPTS, AudioDeviceResilience(), AudioDeviceResilienceProps (+5 more)

### Community 20 - "Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)"
Cohesion: 0.10
Nodes (20): 1.1 Environment Configuration (`.env.local`), 1.2 Package Dependencies (`package.json`), 1. Environment Variables & Package Specification, 1. System Constraints & Environmental Rules, 2. Directory Layout (Next.js 14 App Router), 2. Project Directory Structure, 3. Dependency Specification (`requirements.txt`), 3. Server-Side Token Route (`src/app/api/token/route.ts`) (+12 more)

### Community 21 - "test_unified_ai_configuration.py"
Cohesion: 0.09
Nodes (10): CapabilityType, client(), test_config_precedence_explicit_provider(), test_connection_test_endpoint(), test_discovery_models_endpoint(), test_discovery_providers_endpoint(), test_embedding_dimension_conflict_guard_409(), test_rag_reindex_status_endpoint() (+2 more)

### Community 23 - "test_phase1_dual_workspace.py"
Cohesion: 0.12
Nodes (9): AdminSettingsUpdateRequest, ApprovalUpdateRequest, toggle_document_approval(), get_document(), record_document(), set_document_approval(), client(), setup_test_db() (+1 more)

### Community 25 - "settings/page.tsx"
Cohesion: 0.09
Nodes (30): CATEGORY_TABS, CategoryTabItem, SettingsPage(), AutoRouterTab(), AutoRouterTabProps, CapabilityCard(), CapabilityCardProps, DiagnosticsTab() (+22 more)

### Community 27 - "VoiceRag — Provider & Model Integration Audit"
Cohesion: 0.10
Nodes (21): _patched_openai_chunked_run(), 1. Provider Integration Matrix Overview, 2.3 OpenRouter, 2.4 CheaperInference.com, 2.5 Anthropic, 2.6 Groq, 2.7 xAI, 2.8 Mistral AI (+13 more)

### Community 28 - "local_llm_routes.py"
Cohesion: 0.07
Nodes (22): detect_local_servers(), get_local_catalog(), get_local_status(), pull_local_model(), PullModelRequest, test_connection(), TestConnectionRequest, auto_detect_local_servers() (+14 more)

### Community 29 - "AdminSidebar.tsx"
Cohesion: 0.21
Nodes (9): AdminRootLayout(), AdminSidebar(), NAV_ITEMS, NavItem, ClientSidebar(), ClientSidebarProps, SessionItem, SidebarShell() (+1 more)

### Community 30 - "compilerOptions"
Cohesion: 0.11
Nodes (17): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+9 more)

### Community 31 - ".check_and_reload_if_needed"
Cohesion: 0.15
Nodes (3): ConfigSyncManager, RomanizingSTTWrapper, test_env_mtime_triggers_config_sync_reload()

### Community 32 - "main.py"
Cohesion: 0.05
Nodes (28): close_qdrant_client(), expand_query_for_retrieval(), _extract_lexical_anchors(), get_active_collection_info(), get_dense_embeddings(), get_embeddings(), get_qdrant_client(), ingest_documents() (+20 more)

### Community 33 - "3. High-Impact Industry Use Cases"
Cohesion: 0.12
Nodes (16): 1. Executive Summary: What Problem Does VoiceRag Solve?, 1. Government & Citizen Services, 2. Business Value Drivers, 2. Universities & Higher Education, 3. Corporate Organizations (Internal Knowledge Base & HR), 3. High-Impact Industry Use Cases, 4. Current Platform Capabilities vs. Roadmap Potential, 4. Healthcare Institutions & Clinics (+8 more)

### Community 34 - "Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)"
Cohesion: 0.12
Nodes (16): 1. LiveKit Local Server (`.\bin\livekit-server.exe`), 2. Python Virtual Environment (`.venv`) & Backend Packages (`requirements.txt`), 3. Frontend Web Packages (`frontend\node_modules`), 4. Environment Files (`.env` and `frontend\.env.local`), Alternative: Manual Startup (Without `start_dev.py`), Architecture Overview, Dependencies Installed After Cloning (In Simple Words), Environmental Constraints & User-Space Mandate (+8 more)

### Community 35 - "auth.py"
Cohesion: 0.18
Nodes (10): check_auth(), create_session_token(), _get_secret(), login(), LoginRequest, logout(), require_admin(), verify_session_token() (+2 more)

### Community 36 - "resolve_tts_voice"
Cohesion: 0.11
Nodes (8): resolve_tts_voice(), test_cheaper_inference_voice_precedence_over_legacy_gemini_key(), test_cheaper_inference_voice_precedence_over_legacy_tts_voice_en(), test_dynamic_voice_switching_to_puck(), test_livekit_metadata_publishing_cheaper_inference(), test_openai_tts_strict_config_isolation_with_conflicting_env(), test_openrouter_voice_resolution(), test_voice_resolution_strictness()

### Community 37 - "Implementation Sequence: The Seven Bricks"
Cohesion: 0.12
Nodes (15): 1. Scope Constraints, 2. Core Architectural Principles, Architectural Principles & Scope Boundaries, Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI, Brick 5: Smart Auto Router (+7 more)

### Community 38 - "start_dev.py"
Cohesion: 0.16
Nodes (6): boot_servers(), check_livekit_port(), check_virtual_env(), cleanup_stale_ports(), cleanup_stale_qdrant_locks(), run_preflight_tests()

### Community 39 - "1. REST Endpoints Specification"
Cohesion: 0.13
Nodes (14): 1.1 `GET /api/settings`, 1.2 `POST /api/settings`, 1.3 `GET /api/models`, 1.4 `POST /api/models/test`, 1.5 `POST /api/worker/sync`, 1.6 `POST /api/vector/migrate`, 1. REST Endpoints Specification, 2. Configuration Precedence Engine & Bug Resolution (+6 more)

### Community 40 - "adapters.py"
Cohesion: 0.16
Nodes (3): _GeminiLiveTTSChunkedStream, GeminiTTSAdapter, _GeminiTTSChunkedStream

### Community 41 - "VoiceRag — Risk and Decision Register"
Cohesion: 0.17
Nodes (11): 1. Prioritized Risk Matrix, 3. Architectural Alternatives Evaluated, 4. Explicit Owner Decision Points, 5. Verification Sign-Off, Alternative 1: Worker Synchronization Mechanism, Alternative 2: Configuration Persistence Storage, Alternative 3: Vector Re-indexing Architecture, Decision 1: Direct OpenAI Activation (+3 more)

### Community 42 - "search_qdrant"
Cohesion: 0.15
Nodes (8): get_admin_diagnostics(), check_model_files_exist(), get_reranker(), init_reranker(), test_calibrated_relevance_gating_sla_vs_offtopic(), test_fastembed_cache_dir_configuration(), test_reranker_singleton(), test_reranker_active_and_calibrated_scoring()

### Community 43 - "SourcesDrawer.tsx"
Cohesion: 0.08
Nodes (27): AdminAnalyticsPage(), AnalyticsData, ModelMetric, AdminDiagnosticsPage(), DiagnosticInfo, AdminOverviewPage(), OverviewData, CitationItem (+19 more)

### Community 44 - "1. Acceptance Testing Strategy by Implementation Brick"
Cohesion: 0.14
Nodes (13): 1. Acceptance Testing Strategy by Implementation Brick, 2. Backward Compatibility Verification Plan, 3. Failure & Rollback Plans per Implementation Brick, 4. Post-Implementation Verification Checklist, Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI (+5 more)

### Community 45 - "2. Component Responsibilities & Boundaries"
Cohesion: 0.14
Nodes (13): 1. High-Level Architectural Topology, 2.1 Next.js 14 Frontend Application, 2.2 FastAPI Backend Gateway, 2.3 LiveKit Agent Worker & Audio Pipeline, 2.4 LangGraph State Machine, 2.5 Storage Tier (SQLite & Embedded Qdrant), 2. Component Responsibilities & Boundaries, 3.1 Document Ingestion & Indexing Workflow (+5 more)

### Community 46 - "ThinkTagScrubber"
Cohesion: 0.23
Nodes (4): ThinkTagScrubber, test_think_tag_scrubber_no_tags(), test_think_tag_scrubber_single_character_feed(), test_think_tag_scrubber_split_chunk_streaming()

### Community 47 - "dependencies"
Cohesion: 0.14
Nodes (14): dependencies, clsx@^2.1.0, livekit-client@^2.5.0, @livekit/components-react@^2.6.0, lucide-react@^0.350.0, next@14.2.0, react@^18.2.0, react-dom@^18.2.0 (+6 more)

### Community 48 - "calculate_cost"
Cohesion: 0.19
Nodes (10): record_api_usage(), calculate_cost(), extract_gemini_usage(), extract_openai_usage(), get_model_pricing(), _synth_sentence(), Detailed Execution Steps:, test_controlled_two_minute_voice_conversation_simulation() (+2 more)

### Community 49 - "test_model_aware_voices.py"
Cohesion: 0.11
Nodes (8): client(), test_api_provider_voices_endpoints(), test_canonical_voice_resolver(), test_post_providers_test_cheaperinference_tts_mock(), test_post_providers_test_gemini_tts_mock(), test_post_providers_test_openrouter_pcm_conversion(), test_post_providers_test_tts_audio_preview_mock(), test_registry_get_voices_per_model()

### Community 50 - "lucide-react"
Cohesion: 0.17
Nodes (12): AdminLoginForm(), AdminLoginPage(), AgentVoiceBadge(), VoiceStageBar(), VoiceStageBarProps, Controls(), ControlsProps, DocumentUploaderProps (+4 more)

### Community 51 - "retrieve_kb_tool_payload"
Cohesion: 0.08
Nodes (10): get_http_client(), check_semantic_route(), _extract_chunk_section_and_page(), retrieve_kb_tool_payload(), test_gemini_live_five_policy_regression_cases(), search_knowledge_base(), test_retrieve_kb_tool_payload_preserves_sla_same_day(), test_semantic_router_timeout_or_error_fails_closed() (+2 more)

### Community 52 - "config.py"
Cohesion: 0.07
Nodes (11): get_semantic_router(), SemanticRouter, test_cheaper_inference_canonical_provider_id_normalization(), test_openai_voices_endpoint_models(), test_discovery_endpoints_for_all_four_providers(), test_retrieval_thresholds_configured(), test_conversational_utterances_routed_to_social(), test_factual_adversarial_queries_never_leak_to_social() (+3 more)

### Community 54 - "semantic_router.py"
Cohesion: 0.14
Nodes (3): is_confirmation_prompt(), select_meta_or_social_response(), SemanticRouteResult

### Community 56 - "database.py"
Cohesion: 0.11
Nodes (17): close_db_connection(), get_chat_history(), get_db_connection(), init_db(), init_db_sync(), save_chat_message(), _db_persist_worker(), _maybe_autotitle_session() (+9 more)

### Community 57 - "Executive Product Brief: VoiceRag Platform"
Cohesion: 0.20
Nodes (9): 1. Product Introduction, 2. What VoiceRag Does, 3. Key Features & Highlights, 4. Target Audiences & Beneficiaries, 5. Technology Highlights, 6. Current Status & Strategic Roadmap, Current Status: Fully Functional Developer & Internal Prototype, Executive Product Brief: VoiceRag Platform (+1 more)

### Community 58 - "ChatBox.tsx"
Cohesion: 0.31
Nodes (7): ChatBox(), ChatBoxProps, ChatMessageItem(), Message, Citation, CitationViewer(), CitationViewerProps

### Community 60 - "app/services/offline_rag_pipeline.py"
Cohesion: 0.07
Nodes (15): chat_offline(), ChatRequest, get_offline_rag_status(), ingest_document(), IngestRequest, stream_rag_chat(), chunk_with_parent_titles(), get_offline_rag_pipeline() (+7 more)

### Community 61 - "upload_admin_document"
Cohesion: 0.28
Nodes (3): trigger_rag_reindex(), upload_admin_document(), upload_document()

### Community 62 - "run_evaluations.py"
Cohesion: 0.19
Nodes (5): ensure_knowledge_base_ready(), extract_json_from_response(), generate_markdown_report(), judge_answer(), run_evaluation_suite()

### Community 63 - "test_livekit_worker_voice_binding.py"
Cohesion: 0.09
Nodes (14): get_voice_display_name(), publish_voice_metadata(), LogCaptureHandler, run_all(), test_gemini_adapter_dynamic_voice_switching(), test_openai_adapter_dynamic_voice_switching(), test_participant_metadata_publishing(), test_resolve_tts_voice() (+6 more)

### Community 64 - "Technology Stack Specification & Bill of Materials"
Cohesion: 0.25
Nodes (7): 1. Master Technology Stack Table, 2. Model Bill of Materials (BOM), 3. Fallback Providers & Cascade Configuration, 4. Installed Packages vs. Actively Used Dependencies, 5. External Services & Paid API Footprint, Primary Configured Models, Technology Stack Specification & Bill of Materials

### Community 65 - "test_defect_fixes.py"
Cohesion: 0.32
Nodes (5): get_noise_or_phantom_reason(), test_canonical_provider_and_real_token_extraction(), test_conversational_utterance_slips_past_gate2_skips_qdrant(), test_off_topic_query_does_not_pass_threshold(), test_you_are_very_nice_triggers_gate2()

### Community 66 - "2. Resolved Audit Contradictions"
Cohesion: 0.29
Nodes (7): 2. Resolved Audit Contradictions, Contradiction 1: OpenAI Integration & Runtime Verification, Contradiction 2: Gemini TTS in Live Voice Agent, Contradiction 3: OpenRouter Audio Capabilities, Contradiction 4: Embedding Model Storage & Reindexing Feasibility, Contradiction 5: Language Scope (Urdu vs. Hindi), Contradiction 6: Configuration Precedence Bug

### Community 67 - "3. Comprehensive Codebase UI Defect Analysis"
Cohesion: 0.17
Nodes (11): 1. Proposed User Experience vs Current Reality, 3.1 Duplicate Settings Across Tabs, 3.2 Confusing Provider & Model Selection, 3.3 Hardcoded Model Lists in Frontend, 3.4 Dead & Disconnected Options (Shown in UI, Ignored in Backend), 3.5 Backend Options Not Exposed in UI, 3. Comprehensive Codebase UI Defect Analysis, 4.1 Collection Immutability in Qdrant (+3 more)

### Community 68 - "4.1 Relational Storage: SQLite (`app.db`)"
Cohesion: 0.08
Nodes (19): 1. Executive Architectural Summary, 1. `sessions` Table, 2. `chat_history` Table, 2. Complete Repository Structure, 3.2 Frontend Dependencies (`frontend/package.json`), 3. Technology Stack & Dependency Inspection, 3. `uploaded_documents` Table, 4.1 Relational Storage: SQLite (`app.db`) (+11 more)

### Community 70 - "rag.py"
Cohesion: 0.10
Nodes (10): execute_blue_green_reindex(), get_reindex_status(), ReindexRequest, ReindexStatusResponse, trigger_reindex(), chunk_text(), process_document_background(), remove_document() (+2 more)

### Community 71 - "3. Deep-Dive Provider Specifications"
Cohesion: 0.18
Nodes (10): 1. Five-Level Provider Capability State Model, 1. Google Gemini, 2. Master Capability Matrix (Phase 1 Providers), 2. OpenAI, 3. Deep-Dive Provider Specifications, 3. OpenRouter, 4. CheaperInference.com, 4. Verification Evidence Standards Summary (+2 more)

### Community 72 - "settings.py"
Cohesion: 0.12
Nodes (15): AgentSettingsPayload, CategoryGroup, get_agent_settings(), get_settings(), get_settings_diagnostic(), reset_agent_settings(), reset_system_prompt(), SettingItem (+7 more)

### Community 73 - "create_tts_adapter"
Cohesion: 0.12
Nodes (14): create_stt_adapter(), create_tts_adapter(), _map_openrouter_voice(), _update_voice(), 2.1 OpenAI, 2.2 Google Gemini (Google GenAI), B. Speech-to-Text (STT), B. Speech-to-Text (STT) (+6 more)

### Community 75 - "normalize_transcript"
Cohesion: 0.14
Nodes (7): classify_social_intent(), normalize_transcript(), handle_user_query(), _bg_log_roman(), test_gate2_confirmation_guard_preserves_rag_context(), TestConfirmationHijackingGuard, TestSocialIntentClassification

### Community 76 - "admin.py"
Cohesion: 0.08
Nodes (17): get_admin_analytics(), get_admin_conversation_drilldown(), get_admin_settings(), get_all_documents(), _mask_value_if_secret(), remove_admin_document(), get_breakdown(), get_conversation_drilldown() (+9 more)

### Community 77 - "local-llm/[[...path]]/route.ts"
Cohesion: 0.29
Nodes (5): DELETE, dynamic, GET, POST, PUT

### Community 79 - "[...path]/route.ts"
Cohesion: 0.25
Nodes (6): DELETE, dynamic, GET, PATCH, POST, PUT

### Community 80 - "package.json"
Cohesion: 0.67
Nodes (3): dependencies, @m4ykeldev/notebooklm-mcp@^0.5.1, @m4ykeldev/notebooklm-mcp

### Community 81 - "registry.py"
Cohesion: 0.28
Nodes (5): CapabilitySpec, ModelSpec, ProviderMetadata, ProviderRegistry, VoicePersona

### Community 90 - "mask_secret"
Cohesion: 0.18
Nodes (10): is_masked_or_sentinel(), mask_secret(), update_settings(), resolve_embedding_specs(), 2. Requirement-by-Requirement Evaluation Matrix, 5.1 Architecture Overview, 5.2 Settings Display, Configuration, and Retrieval, 5.3 Settings Persistence & Atomic File Writing (+2 more)

### Community 91 - "internal_router.py"
Cohesion: 0.43
Nodes (3): internal_route_endpoint(), InternalRouteRequest, InternalRouteResponse

### Community 93 - "app/analytics/page.tsx"
Cohesion: 0.33
Nodes (4): AnalyticsOverview, ApiUsageRecord, ConversationSummary, ModelMetric

### Community 95 - "test_negative_queries_fail_closed_in_retrieve_node"
Cohesion: 0.29
Nodes (3): test_negative_queries_fail_closed_in_retrieve_node(), test_negative_queries_strict_fallback_and_zero_citations_end_to_end(), test_positive_sla_queries_multi_chunk_recall()

### Community 96 - "app/layout.tsx"
Cohesion: 0.33
Nodes (3): @livekit/components-styles@^1.1.0, metadata, @livekit/components-styles

### Community 102 - "token/route.ts"
Cohesion: 0.40
Nodes (3): livekit-server-sdk@^2.6.0, dynamic, livekit-server-sdk

### Community 103 - "scripts"
Cohesion: 0.40
Nodes (5): scripts, build, dev, lint, start

### Community 108 - "tailwindcss"
Cohesion: 0.50
Nodes (3): tailwindcss@^3.4.0, config, tailwindcss

### Community 109 - "test_translate_query_node_skips_cloud_for_local"
Cohesion: 0.27
Nodes (3): test_chat_streaming_sse_endpoint(), test_translate_query_node_skips_cloud_for_local(), _run()

### Community 114 - "next"
Cohesion: 0.03
Nodes (21): dynamic, dynamic, dynamic, dynamic, dynamic, dynamic, dynamic, dynamic (+13 more)

## Knowledge Gaps
- **35 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `GeminiTTSAdapter` connect `adapters.py` to `2. Resolved Audit Contradictions`, `3. Comprehensive Codebase UI Defect Analysis`, `Implementation Sequence: The Seven Bricks`, `adapters.py`, `3. Deep-Dive Provider Specifications`, `strip_citations_for_tts`, `create_tts_adapter`, `VoiceRag — Risk and Decision Register`, `VoiceRag — Unified AI Provider Configuration Design Proposal`, `livekit_worker.py`, `Backend & Core`, `test_livekit_worker_voice_binding.py`?**
  _High betweenness centrality (0.287) - this node is a cross-community bridge._
- **Are the 6 inferred relationships involving `entrypoint()` (e.g. with `.effective_voice_provider()` and `rpc_cancel_turn()`) actually correct?**
  _`entrypoint()` has 6 INFERRED edges - model-reasoned connections that need verification._
- **Should `test_livekit_worker_gating.py` be split into smaller, more focused modules?**
  _Cohesion score 0.13450292397660818 - nodes in this community are weakly interconnected._
- **Why does `7. `app/worker/adapters.py`` connect `Backend & Core` to `adapters.py`?**
  _High betweenness centrality (0.242) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `Settings` (e.g. with `2. OpenAI` and `1. Prioritized Risk Matrix`) actually correct?**
  _`Settings` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `As-Built Architecture & System Report: Production Agentic RAG Voice Assistant` be split into smaller, more focused modules?**
  _Cohesion score 0.052564102564102565 - nodes in this community are weakly interconnected._
- **Should `adapters.py` be split into smaller, more focused modules?**
  _Cohesion score 0.10666666666666667 - nodes in this community are weakly interconnected._