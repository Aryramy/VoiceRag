# Graph Report - VoiceRag  (2026-12-08)

## Corpus Check
- 246 files · ~253,613 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 9 file(s) not represented in the graph (top: (none) 4, .example 2, .ini 1)

## Summary
- 2860 nodes · 6794 edges · 150 communities (102 shown, 48 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 365 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `9ae8a1c2`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Settings
- local-llm/[[...path]]/route.ts
- sessions.py
- As-Built Architecture & System Report: Production Agentic RAG Voice Assistant
- frontend/package.json
- livekit_worker.py
- search_qdrant
- app/page.tsx
- dependencies.py
- entrypoint
- VoiceRag — Unified AI Provider Configuration Design Proposal
- 4. Detailed Case-by-Case Breakdown
- lucide-react
- invitations.py
- sqlalchemy
- Backend & Core
- get_provider_models
- AuthenticatedUser
- Detailed Roadmap Initiatives
- VoiceRag Technical Specification
- Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)
- VoiceStage.tsx
- process_document_background
- next
- normalize_transcript
- settings/page.tsx
- is_noise_or_phantom
- 2. Detailed Capability Investigation by Provider
- test_local_llm_and_offline_rag.py
- Sidebar.tsx
- compilerOptions
- publish_voice_metadata
- RomanizingSTTWrapper
- 3. High-Impact Industry Use Cases
- Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)
- ThinkTagScrubber
- lucide-react
- Implementation Sequence: The Seven Bricks
- os
- 1. REST Endpoints Specification
- AgentPersona
- router.py
- main.py
- bffProxy.ts
- 1. Acceptance Testing Strategy by Implementation Brick
- 2. Component Responsibilities & Boundaries
- translate_query_node
- admin_router.py
- config.py
- bump_kb_acl_version
- quotas.py
- 3. Comprehensive Codebase UI Defect Analysis
- users/page.tsx
- Breakdown by Security & Functional Domain
- BrandingContext.tsx
- TestSemanticRouterClassification
- test_rbac_phase4.py
- Executive Product Brief: VoiceRag Platform
- ChatBox.tsx
- TestSemanticRouterGuardrails
- app/services/offline_rag_pipeline.py
- RomanizingSTTWrapper
- offline_rag_routes.py
- create_tts_adapter
- Technology Stack Specification & Bill of Materials
- test_provider_independence_matrix
- GeminiTTSAdapter
- update_settings
- test_settings_api.py
- GeminiLiveTTSAdapter
- detect_social_language
- 3. Deep-Dive Provider Specifications
- settings.py
- SlidingWindowRateLimiter
- TestConversationalIntelligence
- trigger_reindex
- admin.py
- 2. Resolved Audit Contradictions
- users/page.tsx
- [...path]/route.ts
- package.json
- TestLayerBQueryRewriterAndFastPath
- app/services/local_llm_service.py
- offline-rag/[[...path]]/route.ts
- token/route.ts
- test_semantic_router_and_social_guards.py
- test_qdrant_outage_handling.py
- VoiceRAG — Production-Grade RBAC V3 Architecture & Phase 0 Reconnaissance
- env.py
- 4.1 Relational Storage: SQLite (`app.db`)
- bffProxy.ts
- run_evaluations.py
- test_rbac_phase3.py
- 2. Detailed Feature Inventory by Category
- get_db_connection
- TestNormalization
- .effective_llm_provider
- overview/route.ts
- select_social_response
- local_llm_routes.py
- LiveVoiceAdapter
- calculate_cost_detailed
- _cleanup_aiosqlite_connections
- AuthenticatedUser
- proxyToBackend
- agent/route.ts
- strip_citations_for_tts
- prewarm_fnc
- ProviderRegistry
- _check_worker_quota
- logout/route.ts
- voices/route.ts
- OpenAIRealtimeAdapter
- breakdown/route.ts
- GeminiLiveAdapter
- login/route.ts
- test/route.ts
- quota/me/route.ts
- reset/route.ts
- reset-prompt/route.ts
- test_simulated_gated_turn_flow
- settings/route.ts
- test_offline_rag_pipeline_pre_retrieval_visibility_filter
- invite-status/route.ts
- auth/me/route.ts
- providers/route.ts
- core/database.py
- auth/branding.py
- test_realtime_thinking_hook_crash_safe_and_non_mutating

## God Nodes (most connected - your core abstractions)
1. `AuthenticatedUser` - 67 edges
2. `proxyToBackend()` - 61 edges
3. `react` - 59 edges
4. `entrypoint()` - 54 edges
5. `Settings` - 50 edges
6. `next` - 47 edges
7. `lucide-react` - 44 edges
8. `search_qdrant()` - 43 edges
9. `authFetch()` - 41 edges
10. `User` - 38 edges

## Surprising Connections (you probably didn't know these)
- `2. OpenAI` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/PROVIDER_CAPABILITY_MATRIX.md → app/config.py
- `1. Prioritized Risk Matrix` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/RISK_AND_DECISION_REGISTER.md → app/config.py
- `Contradiction 1: OpenAI Integration & Runtime Verification` --references--> `Settings`  [INFERRED]
  docs/architecture/unified-configuration/RISK_AND_DECISION_REGISTER.md → app/config.py
- `3.2 Technical Debt` --references--> `lifespan()`  [INFERRED]
  docs/RAG_LIMITATIONS_AND_ROADMAP.md → app/main.py
- `1.1 Dual-Workspace Architecture` --references--> `require_admin()`  [INFERRED]
  docs/TECHNICAL_SPECIFICATION.md → app/auth/dependencies.py

## Import Cycles
- None detected.

## Communities (150 total, 48 thin omitted)

### Community 0 - "Settings"
Cohesion: 0.11
Nodes (4): Settings, verify_all(), test_backward_compatible_voice_engine_mapping(), test_effective_model_cross_contamination_prevention()

### Community 1 - "local-llm/[[...path]]/route.ts"
Cohesion: 0.29
Nodes (6): DELETE, dynamic, GET, POST, proxyLocalLlm(), PUT

### Community 2 - "sessions.py"
Cohesion: 0.12
Nodes (16): clear_csrf_cookie(), _csrf_hmac_key(), enforce_csrf(), generate_csrf_token(), set_csrf_cookie(), verify_csrf_token_signature(), UserSession, create_user_session() (+8 more)

### Community 3 - "As-Built Architecture & System Report: Production Agentic RAG Voice Assistant"
Cohesion: 0.05
Nodes (35): chunk_markdown_file(), 1.1 High-Level Overview, 1.2 Key System Capabilities, 1. Executive Summary & Core Features, 2.1 Frontend Stack (Next.js 14 App Router), 2.2 Backend Stack (FastAPI & LangGraph Engine), 2.3 Underlying Local Infrastructure, 2. Complete Tool Stack & Repositories (+27 more)

### Community 4 - "frontend/package.json"
Cohesion: 0.06
Nodes (39): dependencies, clsx@^2.1.0, @livekit/components-react@^2.6.0, @livekit/components-styles@^1.1.0, lucide-react@^0.350.0, next@14.2.0, react@^18.2.0, react-dom@^18.2.0 (+31 more)

### Community 5 - "livekit_worker.py"
Cohesion: 0.06
Nodes (20): close_db_connection(), get_noise_or_phantom_reason(), calculate_cost(), build_gemini_live_instructions(), create_realtime_model(), _GeminiTTSChunkedStream, pop_realtime_thinking_tokens(), main() (+12 more)

### Community 6 - "search_qdrant"
Cohesion: 0.05
Nodes (35): allowed_visibilities_for_role(), build_auth_scoped_cache_key(), get_cached_rag_result(), get_kb_acl_version(), set_cached_rag_result(), build_visibility_filter(), check_model_files_exist(), expand_query_for_retrieval() (+27 more)

### Community 7 - "app/page.tsx"
Cohesion: 0.07
Nodes (20): livekit-client@^2.5.0, INITIAL_VOICE_SNAPSHOT, LIVEKIT_AUDIO_CONFIG, LIVEKIT_ROOM_OPTIONS, STARTER_PROMPTS, AudioDeviceResilience(), AudioDeviceResilienceProps, ClientSidebarProps (+12 more)

### Community 8 - "dependencies.py"
Cohesion: 0.12
Nodes (15): create_access_token(), decode_access_token(), _get_jwt_secret(), JWTValidationError, AuthAuditLog, User, verify_password(), test_bootstrap_admin_idempotent_and_no_overwrite() (+7 more)

### Community 9 - "entrypoint"
Cohesion: 0.11
Nodes (22): entrypoint(), _cleanup_and_shutdown(), _cleanup_standard_session(), idle_config_watcher(), idle_live_config_watcher(), on_live_agent_state(), on_live_participant_disconnected(), on_live_session_close() (+14 more)

### Community 10 - "VoiceRag — Unified AI Provider Configuration Design Proposal"
Cohesion: 0.08
Nodes (25): 10. Audit Sign-Off, 1. High-Level Proposed Architecture, 2.1 UI Layout Specification, 2. Recommended UI Structure, 3.1 Existing State Assessment, 3.2 Proposed Centralized Provider Registry Model, 3.3 Provider Capability Registration Matrix, 3. Capability-Aware Provider Registry Design (+17 more)

### Community 11 - "4. Detailed Case-by-Case Breakdown"
Cohesion: 0.07
Nodes (28): 1. Executive Performance Summary, 2. Metric Methodology & Evaluation Rubric, 3. Comprehensive Test Results Table, 4. Detailed Case-by-Case Breakdown, 5. Failure & Hallucination Analysis, 6. Recommendations for Production Hardening, Case #18: Which evaluation rubrics in ai-evaluation specifically target retrieval drift and attribution errors in voice RAG?, RAG Pipeline Evaluation & Factual Accuracy Report (Phase 4) (+20 more)

### Community 12 - "lucide-react"
Cohesion: 0.06
Nodes (43): 9.3 Key Frontend Subsystems, AdminRetrievalPage(), DEFAULT_SETTINGS, RetrievalSettings, DocumentUploader(), DocumentUploaderProps, AIProviderId, CURATED_PRESETS (+35 more)

### Community 13 - "invitations.py"
Cohesion: 0.11
Nodes (17): record_audit_event(), accept_invitation_transactional(), cleanup_non_pending_invitations(), compute_invitation_status(), create_invitation(), delete_non_pending_invitation(), _ensure_utc(), hash_invite_token() (+9 more)

### Community 14 - "sqlalchemy"
Cohesion: 0.27
Nodes (3): upgrade(), upgrade(), upgrade()

### Community 15 - "Backend & Core"
Cohesion: 0.10
Nodes (19): 1. `app/config.py`, 1. Overview of Codebase Modifications, 2. `app/api/settings.py`, 2. New Modules to Create, 3. `app/core/database.py`, 3. Existing Files to Modify, 4. `app/api/chat.py` & `app/graph/nodes.py`, 4. Modification Dependency Graph (+11 more)

### Community 16 - "get_provider_models"
Cohesion: 0.09
Nodes (20): ConnectionTestRequest, ConnectionTestResponse, DiscoveredModelItem, _fetch_openrouter_speech_models_data(), _get_api_key_for_provider(), _get_base_url_for_provider(), get_provider_models(), get_provider_voices() (+12 more)

### Community 17 - "AuthenticatedUser"
Cohesion: 0.09
Nodes (22): _assert_session_access(), ChatRequest, ChatResponse, _check_session_still_active(), CitationItem, delete_chat_session(), get_client_sources(), get_history() (+14 more)

### Community 18 - "Detailed Roadmap Initiatives"
Cohesion: 0.09
Nodes (21): 1.1 What Is Already Working Exceptionally Well, 1.2 Architectural Differentiation, 1. Standalone Vector Database & Multi-Node Database Migration, 1. Technical Evaluation & Key Accomplishments, 2.1 Storage & Concurrency Bottlenecks, 2.2 Ingestion & Parsing Limitations, 2.3 Retrieval & Search Limitations, 2. Current Technical Limitations & Bottlenecks (+13 more)

### Community 19 - "VoiceRag Technical Specification"
Cohesion: 0.05
Nodes (37): 10.1 Categorized Environment Variables (`app/config.py`), 10.2 Build & Startup Commands, 10.3 Test Suite Inventory (`tests/`), 10.4 Documented Operational Constraints, 10. Environment Variables, Build/Run Operations & Known Constraints, 1.1 Dual-Workspace Architecture, 1.2 Runtime Process Inventory, 1.3 Request Flow Architecture Diagrams (+29 more)

### Community 20 - "Part 1: Backend Architecture (Python / LangGraph / LiveKit / Qdrant)"
Cohesion: 0.09
Nodes (21): 1.1 Environment Configuration (`.env.local`), 1.2 Package Dependencies (`package.json`), 1. Environment Variables & Package Specification, 1. System Constraints & Environmental Rules, 2. Directory Layout (Next.js 14 App Router), 2. Project Directory Structure, 3. Dependency Specification (`requirements.txt`), 3. Server-Side Token Route (`src/app/api/token/route.ts`) (+13 more)

### Community 21 - "VoiceStage.tsx"
Cohesion: 0.13
Nodes (22): AgentVoicePersonaInfo, CitationItem, formatMessageTime(), TranscriptMessage, TranscriptRail, TranscriptRailProps, lerp(), OrbVisualTarget (+14 more)

### Community 22 - "process_document_background"
Cohesion: 0.09
Nodes (19): LiveVoiceTestRequest, test_live_voice_engine(), test_openai_realtime_endpoint(), trigger_rag_reindex(), upload_admin_document(), execute_blue_green_reindex(), chunk_text(), process_document_background() (+11 more)

### Community 23 - "next"
Cohesion: 0.07
Nodes (40): AcceptInvitePage(), InviteInspectResult, AdminRootLayout(), LegacyAdminLoginRedirect(), RedirectHandler(), AnalyticsDashboardInner(), AnalyticsDashboardPage(), AnalyticsOverview (+32 more)

### Community 24 - "normalize_transcript"
Cohesion: 0.15
Nodes (5): classify_social_intent(), normalize_transcript(), test_gate2_confirmation_guard_preserves_rag_context(), TestConfirmationHijackingGuard, TestSocialIntentClassification

### Community 25 - "settings/page.tsx"
Cohesion: 0.10
Nodes (32): CATEGORY_TABS, CategoryTabItem, SettingsPage(), SettingsPageInner(), AutoRouterTab(), AutoRouterTabProps, CapabilityCard(), CapabilityCardProps (+24 more)

### Community 26 - "is_noise_or_phantom"
Cohesion: 0.16
Nodes (3): is_noise_or_phantom(), test_gate1_noise_filtering_scenarios(), TestNoiseAndPhantomGating

### Community 27 - "2. Detailed Capability Investigation by Provider"
Cohesion: 0.08
Nodes (25): _patched_openai_chunked_run(), 1. Provider Integration Matrix Overview, 2.2 Google Gemini (Google GenAI), 2.3 OpenRouter, 2.4 CheaperInference.com, 2.5 Anthropic, 2.6 Groq, 2.7 xAI (+17 more)

### Community 28 - "test_local_llm_and_offline_rag.py"
Cohesion: 0.12
Nodes (7): chunk_with_parent_titles(), RetrievedChunk, test_chat_streaming_sse_endpoint(), test_chunk_with_parent_titles(), test_hardware_profiling(), test_local_stream_chat_options_and_defaults(), test_validate_and_normalize_local_url_allowed_hosts()

### Community 29 - "Sidebar.tsx"
Cohesion: 0.48
Nodes (4): SidebarProps, DocumentInfo, SessionInfo, useChatSession()

### Community 30 - "compilerOptions"
Cohesion: 0.11
Nodes (17): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+9 more)

### Community 32 - "RomanizingSTTWrapper"
Cohesion: 0.12
Nodes (15): 1.1 Secret Storage & Database Inspection, 1.2 Encryption at Rest, 1.3 Credential Duplication & Cross-Capability Reuse, 1.4 Exposure of Secrets in Frontend API Responses, 1.5 Tenant Isolation, 1.6 Hot Reload vs Server Restart Lifecycle, 1.7 Credential Validation Mechanisms, 1. System Credential Management & Security Audit (+7 more)

### Community 33 - "3. High-Impact Industry Use Cases"
Cohesion: 0.12
Nodes (16): 1. Executive Summary: What Problem Does VoiceRag Solve?, 1. Government & Citizen Services, 2. Business Value Drivers, 2. Universities & Higher Education, 3. Corporate Organizations (Internal Knowledge Base & HR), 3. High-Impact Industry Use Cases, 4. Current Platform Capabilities vs. Roadmap Potential, 4. Healthcare Institutions & Clinics (+8 more)

### Community 34 - "Line-by-Line Startup Guide (`http://127.0.0.1:3000/`)"
Cohesion: 0.12
Nodes (16): 1. LiveKit Local Server (`.\bin\livekit-server.exe`), 2. Python Virtual Environment (`.venv`) & Backend Packages (`requirements.txt`), 3. Frontend Web Packages (`frontend\node_modules`), 4. Environment Files (`.env` and `frontend\.env.local`), Alternative: Manual Startup (Without `start_dev.py`), Architecture Overview, Dependencies Installed After Cloning (In Simple Words), Environmental Constraints & User-Space Mandate (+8 more)

### Community 35 - "ThinkTagScrubber"
Cohesion: 0.23
Nodes (4): ThinkTagScrubber, test_think_tag_scrubber_no_tags(), test_think_tag_scrubber_single_character_feed(), test_think_tag_scrubber_split_chunk_streaming()

### Community 36 - "lucide-react"
Cohesion: 0.13
Nodes (16): AgentVoiceBadge(), SourceDocument, SourcesDrawer(), SourcesDrawerProps, VoiceStageBar(), VoiceStageBarProps, ControlsProps, StatusBadgeProps (+8 more)

### Community 37 - "Implementation Sequence: The Seven Bricks"
Cohesion: 0.12
Nodes (15): 1. Scope Constraints, 2. Core Architectural Principles, Architectural Principles & Scope Boundaries, Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI, Brick 5: Smart Auto Router (+7 more)

### Community 38 - "os"
Cohesion: 0.10
Nodes (12): boot_servers(), check_livekit_port(), check_virtual_env(), cleanup_stale_ports(), cleanup_stale_qdrant_locks(), run_preflight_tests(), _accept_invite_in_context(), e2e_stack() (+4 more)

### Community 39 - "1. REST Endpoints Specification"
Cohesion: 0.13
Nodes (14): 1.1 `GET /api/settings`, 1.2 `POST /api/settings`, 1.3 `GET /api/models`, 1.4 `POST /api/models/test`, 1.5 `POST /api/worker/sync`, 1.6 `POST /api/vector/migrate`, 1. REST Endpoints Specification, 2. Configuration Precedence Engine & Bug Resolution (+6 more)

### Community 40 - "AgentPersona"
Cohesion: 0.12
Nodes (14): preview_compiled_persona(), AgentPersona, compile_layer1_persona(), _compile_layer2_channel(), _compile_layer3_grounding(), compile_preview_bundle(), compile_system_prompt(), isolated_env() (+6 more)

### Community 41 - "router.py"
Cohesion: 0.09
Nodes (15): validate_origin_header(), check_needs_rehash(), hash_password(), client_ip_from_request(), accept_invite(), get_me(), invite_status(), login() (+7 more)

### Community 42 - "main.py"
Cohesion: 0.06
Nodes (26): init_db(), reset_telemetry_context(), set_telemetry_context(), close_qdrant_client(), embed_texts_for_provider(), get_active_collection_info(), get_dense_embeddings(), get_embeddings() (+18 more)

### Community 43 - "bffProxy.ts"
Cohesion: 0.21
Nodes (7): dynamic, dynamic, appendSetCookies(), BACKEND_URL, BffProxyOptions, FORWARDED_HEADERS, forwardPreparedRequest()

### Community 44 - "1. Acceptance Testing Strategy by Implementation Brick"
Cohesion: 0.14
Nodes (13): 1. Acceptance Testing Strategy by Implementation Brick, 2. Backward Compatibility Verification Plan, 3. Failure & Rollback Plans per Implementation Brick, 4. Post-Implementation Verification Checklist, Brick 1: Provider Registry & Capability Model, Brick 2: Configuration Storage & Precedence Engine, Brick 3: Model Discovery & Health Testing System, Brick 4: Unified Settings UI (+5 more)

### Community 45 - "2. Component Responsibilities & Boundaries"
Cohesion: 0.14
Nodes (13): 1. High-Level Architectural Topology, 2.1 Next.js 14 Frontend Application, 2.2 FastAPI Backend Gateway, 2.3 LiveKit Agent Worker & Audio Pipeline, 2.4 LangGraph State Machine, 2.5 Storage Tier (SQLite & Embedded Qdrant), 2. Component Responsibilities & Boundaries, 3.1 Document Ingestion & Indexing Workflow (+5 more)

### Community 46 - "translate_query_node"
Cohesion: 0.07
Nodes (31): _on_telemetry_task_done(), record_usage_background(), extract_gemini_usage(), extract_openai_usage(), AgenticVoiceState, route_after_query_analysis(), route_after_retrieval(), abstain_node() (+23 more)

### Community 47 - "admin_router.py"
Cohesion: 0.08
Nodes (31): cleanup_invitations_endpoint(), create_user_invitation(), delete_user(), _ensure_utc(), get_audit_logs(), get_user_invitations(), get_user_quota_admin(), list_users() (+23 more)

### Community 48 - "config.py"
Cohesion: 0.03
Nodes (38): get_voice_display_name(), resolve_tts_voice(), publish_voice_metadata(), test_cheaper_inference_canonical_provider_id_normalization(), test_cheaper_inference_voice_precedence_over_legacy_gemini_key(), test_cheaper_inference_voice_precedence_over_legacy_tts_voice_en(), test_dynamic_voice_switching_to_puck(), test_livekit_metadata_publishing_cheaper_inference() (+30 more)

### Community 49 - "bump_kb_acl_version"
Cohesion: 0.09
Nodes (14): AdminSettingsUpdateRequest, ApprovalUpdateRequest, reconcile_kb_visibility(), remove_admin_document(), toggle_document_approval(), update_kb_document_visibility(), VisibilityUpdateRequest, remove_document() (+6 more)

### Community 50 - "quotas.py"
Cohesion: 0.06
Nodes (40): auth_db_session(), _evict_rooms(), evict_session_voice_rooms(), evict_user_voice_rooms(), list_rooms_for_session(), list_rooms_for_user(), _livekit_http_url(), register_voice_room() (+32 more)

### Community 51 - "3. Comprehensive Codebase UI Defect Analysis"
Cohesion: 0.17
Nodes (11): 1. Proposed User Experience vs Current Reality, 3.1 Duplicate Settings Across Tabs, 3.2 Confusing Provider & Model Selection, 3.3 Hardcoded Model Lists in Frontend, 3.4 Dead & Disconnected Options (Shown in UI, Ignored in Backend), 3.5 Backend Options Not Exposed in UI, 3. Comprehensive Codebase UI Defect Analysis, 4.1 Collection Immutability in Qdrant (+3 more)

### Community 52 - "users/page.tsx"
Cohesion: 0.12
Nodes (20): ACTION_FILTERS, AdminAuditLogsPage(), AuditLogEntry, AdminDiagnosticsPage(), DiagnosticInfo, AdminDoc, AdminDocumentsPage(), MigrationReport (+12 more)

### Community 53 - "Breakdown by Security & Functional Domain"
Cohesion: 0.14
Nodes (7): 1. Executive Summary, 2. Consolidated Pytest Run Details, 3. Observed Warnings & Non-Production Items, Breakdown by Security & Functional Domain, VoiceRAG Production RBAC V3 — Security & Regression Test Report, astream(), TestFastAPIInternalRouteEndpoint

### Community 54 - "BrandingContext.tsx"
Cohesion: 0.17
Nodes (19): AdminBrandingPage(), ASSET_SLOTS, AssetSlot, PreviewTab, serializeEditableFields(), BrandLogoProps, applyBrandingCssVars(), BrandingConfig (+11 more)

### Community 56 - "test_rbac_phase4.py"
Cohesion: 0.05
Nodes (29): sanitize_audit_details(), bootstrap_initial_admin(), run_auth_migrations(), _configure_sqlite_pragmas(), create_auth_engine(), _ensure_sqlite_dir(), get_auth_engine(), reset_auth_engine() (+21 more)

### Community 57 - "Executive Product Brief: VoiceRag Platform"
Cohesion: 0.20
Nodes (9): 1. Product Introduction, 2. What VoiceRag Does, 3. Key Features & Highlights, 4. Target Audiences & Beneficiaries, 5. Technology Highlights, 6. Current Status & Strategic Roadmap, Current Status: Fully Functional Developer & Internal Prototype, Executive Product Brief: VoiceRag Platform (+1 more)

### Community 58 - "ChatBox.tsx"
Cohesion: 0.31
Nodes (7): ChatBox(), ChatBoxProps, ChatMessageItem(), Message, Citation, CitationViewer(), CitationViewerProps

### Community 60 - "app/services/offline_rag_pipeline.py"
Cohesion: 0.12
Nodes (8): get_telemetry_context(), OfflineRAGConfig, OfflineRAGPipeline, test_offline_rag_dynamic_collection_and_short_circuit(), _run_test(), mock_embed_dense(), test_offline_rag_fastembed_reranker_and_fallback(), _run_test()

### Community 61 - "RomanizingSTTWrapper"
Cohesion: 0.25
Nodes (3): RomanizingSTTWrapper, 3.2 Speech-to-Text (STT) Configuration & Execution Flow, Detailed Execution Steps:

### Community 62 - "offline_rag_routes.py"
Cohesion: 0.15
Nodes (6): chat_offline(), ChatRequest, get_offline_rag_status(), ingest_document(), IngestRequest, stream_rag_chat()

### Community 63 - "create_tts_adapter"
Cohesion: 0.13
Nodes (11): create_stt_adapter(), create_tts_adapter(), _map_openrouter_voice(), _update_voice(), 2.1 OpenAI, B. Speech-to-Text (STT), C. Text-to-Speech (TTS), D. Embeddings (+3 more)

### Community 64 - "Technology Stack Specification & Bill of Materials"
Cohesion: 0.25
Nodes (7): 1. Master Technology Stack Table, 2. Model Bill of Materials (BOM), 3. Fallback Providers & Cascade Configuration, 4. Installed Packages vs. Actively Used Dependencies, 5. External Services & Paid API Footprint, Primary Configured Models, Technology Stack Specification & Bill of Materials

### Community 66 - "GeminiTTSAdapter"
Cohesion: 0.12
Nodes (6): _GeminiLiveTTSChunkedStream, GeminiTTSAdapter, 9.1 Compatibility Matrix, 9.2 Structured Implementation Roadmap (For Future Phases), 9. Backward Compatibility & Implementation Recommendations, test_gemini_adapter_dynamic_voice_switching()

### Community 67 - "update_settings"
Cohesion: 0.16
Nodes (11): is_masked_or_sentinel(), mask_secret(), update_settings(), resolve_embedding_specs(), 2. Requirement-by-Requirement Evaluation Matrix, 5.1 Architecture Overview, 5.2 Settings Display, Configuration, and Retrieval, 5.3 Settings Persistence & Atomic File Writing (+3 more)

### Community 68 - "test_settings_api.py"
Cohesion: 0.15
Nodes (8): 6. Test Suite and Runtime Verification, client(), isolated_env(), test_get_settings_categories_and_masking(), test_post_settings_masked_sentinel_not_overwritten(), test_post_settings_new_real_secret_updates(), test_post_settings_update_safe_values(), test_settings_diagnostic_and_health()

### Community 69 - "GeminiLiveTTSAdapter"
Cohesion: 0.15
Nodes (6): GeminiLiveTTSAdapter, install_realtime_thinking_hook(), _openai_update_voice(), 8.1 Modality-Aware Pricing & Ledger (`app/core/pricing.py`, `app/core/database.py`), 8.2 Diagnostics, Health & Logging, 8. Telemetry, Cost Analytics & Diagnostics

### Community 70 - "detect_social_language"
Cohesion: 0.24
Nodes (4): detect_social_language(), test_you_are_very_nice_triggers_gate2(), test_gate2_social_classification_and_response(), TestSocialLanguageResolver

### Community 71 - "3. Deep-Dive Provider Specifications"
Cohesion: 0.18
Nodes (10): 1. Five-Level Provider Capability State Model, 1. Google Gemini, 2. Master Capability Matrix (Phase 1 Providers), 2. OpenAI, 3. Deep-Dive Provider Specifications, 3. OpenRouter, 4. CheaperInference.com, 4. Verification Evidence Standards Summary (+2 more)

### Community 72 - "settings.py"
Cohesion: 0.09
Nodes (20): update_admin_settings(), clear_model_cache(), AgentSettingsPayload, CategoryGroup, get_agent_settings(), get_current_setting(), get_settings(), get_settings_diagnostic() (+12 more)

### Community 74 - "TestConversationalIntelligence"
Cohesion: 0.10
Nodes (3): get_checkpoint_db_path(), init_graph_checkpointer(), TestConversationalIntelligence

### Community 75 - "trigger_reindex"
Cohesion: 0.20
Nodes (4): get_reindex_status(), ReindexRequest, ReindexStatusResponse, trigger_reindex()

### Community 76 - "admin.py"
Cohesion: 0.12
Nodes (15): export_admin_analytics_csv(), get_admin_analytics(), get_admin_analytics_events(), get_admin_conversation_drilldown(), get_admin_settings(), get_all_documents(), get_kb_migration_report(), _mask_value_if_secret() (+7 more)

### Community 77 - "2. Resolved Audit Contradictions"
Cohesion: 0.11
Nodes (18): 1. Prioritized Risk Matrix, 2. Resolved Audit Contradictions, 3. Architectural Alternatives Evaluated, 4. Explicit Owner Decision Points, 5. Verification Sign-Off, Alternative 1: Worker Synchronization Mechanism, Alternative 2: Configuration Persistence Storage, Alternative 3: Vector Re-indexing Architecture (+10 more)

### Community 78 - "users/page.tsx"
Cohesion: 0.13
Nodes (19): AdminAnalyticsPage(), AnalyticsApiResponse, AnalyticsOverview, DailyMetric, EventsResponse, fmtInt(), fmtUsd(), ModelMetric (+11 more)

### Community 79 - "[...path]/route.ts"
Cohesion: 0.25
Nodes (7): DELETE, dynamic, GET, handleAdminProxy(), PATCH, POST, PUT

### Community 80 - "package.json"
Cohesion: 0.67
Nodes (3): dependencies, @m4ykeldev/notebooklm-mcp@^0.5.1, @m4ykeldev/notebooklm-mcp

### Community 82 - "app/services/local_llm_service.py"
Cohesion: 0.18
Nodes (8): auto_detect_local_servers(), get_local_server_status(), get_ollama_status(), get_system_hardware_profile(), is_masked_key(), resolve_local_api_key(), stream_local_chat(), test_local_connection()

### Community 89 - "offline-rag/[[...path]]/route.ts"
Cohesion: 0.29
Nodes (6): DELETE, dynamic, GET, POST, proxyOfflineRag(), PUT

### Community 91 - "token/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 92 - "test_semantic_router_and_social_guards.py"
Cohesion: 0.05
Nodes (16): get_admin_diagnostics(), internal_route_endpoint(), InternalRouteRequest, InternalRouteResponse, is_confirmation_prompt(), get_semantic_router(), select_meta_or_social_response(), SemanticRouter (+8 more)

### Community 93 - "test_qdrant_outage_handling.py"
Cohesion: 0.09
Nodes (11): get_internal_service_token(), require_internal_service(), QdrantUnavailableError, _svc_headers(), test_generate_answer_node_preserves_technical_error(), test_health_reports_false_when_qdrant_unavailable(), test_health_reports_qdrant_ready_and_indexed_chunks(), test_internal_search_returns_503_when_qdrant_client_is_none() (+3 more)

### Community 94 - "VoiceRAG — Production-Grade RBAC V3 Architecture & Phase 0 Reconnaissance"
Cohesion: 0.13
Nodes (14): 2.1 Runtime & Multi-Process Topology, 2.2 Databases & Persistent Stores, 2.3 Installed vs Required Python Dependencies (`.venv`), 2. Current Architecture Inventory, 3.1 Separate Auth Database (`data/voicerag_auth.db`), 3.2 Authentication & Password Hashing, 3.3 JWT + HttpOnly Cookie + CSRF Protection, 3.4 Invitation Onboarding (`user_invitations`) (+6 more)

### Community 95 - "env.py"
Cohesion: 0.22
Nodes (5): _get_target_url(), run_migrations_offline(), run_migrations_online(), AuthBase, AuthAclState

### Community 96 - "4.1 Relational Storage: SQLite (`app.db`)"
Cohesion: 0.14
Nodes (13): 1. Executive Architectural Summary, 1. `sessions` Table, 2. `chat_history` Table, 2. Complete Repository Structure, 3.2 Frontend Dependencies (`frontend/package.json`), 3. Technology Stack & Dependency Inspection, 3. `uploaded_documents` Table, 4.1 Relational Storage: SQLite (`app.db`) (+5 more)

### Community 97 - "bffProxy.ts"
Cohesion: 0.29
Nodes (7): 9.1 Next.js App Router Pages (`frontend/src/app/`), 9.2 Frontend BFF API Routes (`frontend/src/app/api/`), 9. Frontend Architecture & Route Map, dynamic, GET(), POST(), proxyJsonToBackend()

### Community 101 - "run_evaluations.py"
Cohesion: 0.13
Nodes (6): ingest_knowledge_base(), ensure_knowledge_base_ready(), extract_json_from_response(), generate_markdown_report(), judge_answer(), run_evaluation_suite()

### Community 102 - "test_rbac_phase3.py"
Cohesion: 0.29
Nodes (7): validate_worker_session(), _login_client(), test_admin_user_management_safeguards_and_audit_logs(), test_complete_route_protection_matrix(), test_conversation_ownership_isolation(), test_internal_endpoints_livekit_tokens_and_worker_revocation(), test_last_active_admin_safeguard_and_audit_pagination()

### Community 103 - "2. Detailed Feature Inventory by Category"
Cohesion: 0.17
Nodes (11): 1. Executive Capability Summary, 2. Detailed Feature Inventory by Category, Category A: Knowledge Management & Ingestion, Category B: Document Processing & Extraction, Category C: RAG, Retrieval & Vector Search, Category D: AI & Language Model Orchestration, Category E: Voice AI & WebRTC Pipeline, Category F: User Interface & Experience (+3 more)

### Community 104 - "get_db_connection"
Cohesion: 0.07
Nodes (17): ensure_owned_session(), get_chat_history(), get_db_connection(), save_chat_message(), set_document_approval(), _db_persist_worker(), _maybe_autotitle_session(), 4. Database Relationships & Ownership Design (+9 more)

### Community 106 - ".effective_llm_provider"
Cohesion: 0.23
Nodes (3): test_settings_backward_compatibility(), test_effective_chat_model_not_overridden_by_live_voice(), test_provider_base_url_and_api_key_strict_isolation()

### Community 109 - "local_llm_routes.py"
Cohesion: 0.12
Nodes (11): detect_local_servers(), get_local_catalog(), get_local_status(), pull_local_model(), PullModelRequest, test_connection(), TestConnectionRequest, LocalSSRFError (+3 more)

### Community 110 - "LiveVoiceAdapter"
Cohesion: 0.14
Nodes (6): LiveVoiceAdapter, build_live_instructions(), validate_voice_engine_requirements(), VoiceEngineFactory, test_openai_realtime_adapter_options_and_hot_reload_lock(), test_vault_validation_respects_explicit_empty_override()

### Community 111 - "calculate_cost_detailed"
Cohesion: 0.17
Nodes (7): calculate_cost_detailed(), get_model_pricing(), _split_gemini_modality_details(), test_openai_realtime_pricing_cached_audio_vs_text(), test_pricing_catalog_modalities_and_honest_unpriced(), test_pricing_no_double_counting_cached_and_audio_tokens(), test_estimated_pricing_for_newly_added_models()

### Community 113 - "AuthenticatedUser"
Cohesion: 0.07
Nodes (23): get_auth_db(), get_session_factory(), AuthenticatedUser, get_capabilities_for_role(), get_current_user(), require_admin(), extract_session_token(), init_db_sync() (+15 more)

### Community 114 - "proxyToBackend"
Cohesion: 0.11
Nodes (18): dynamic, GET(), dynamic, POST(), dynamic, POST(), dynamic, GET() (+10 more)

### Community 116 - "agent/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 117 - "strip_citations_for_tts"
Cohesion: 0.15
Nodes (6): strip_citations_for_tts(), test_audio_pipeline_multilingual(), test_graph_state_and_workflow_structure(), test_language_detection_multilingual(), test_citation_stripping(), run_tests()

### Community 120 - "ProviderRegistry"
Cohesion: 0.18
Nodes (7): CapabilitySpec, CapabilityType, ModelSpec, ProviderMetadata, ProviderRegistry, VoicePersona, test_registry_operational_providers()

### Community 121 - "_check_worker_quota"
Cohesion: 0.18
Nodes (5): get_http_client(), _check_worker_quota(), _enforce_live_quota_post_turn(), on_live_metrics_collected(), _publish_quota_event()

### Community 137 - "settings/route.ts"
Cohesion: 0.50
Nodes (3): dynamic, GET(), POST()

### Community 146 - "core/database.py"
Cohesion: 0.09
Nodes (19): get_breakdown(), get_conversation_drilldown(), get_overview(), list_conversations_analytics(), _build_analytics_where(), get_analytics_conversations(), get_analytics_overview(), get_conversation_usage() (+11 more)

### Community 148 - "auth/branding.py"
Cohesion: 0.07
Nodes (25): get_public_branding(), get_public_branding_asset(), put_admin_branding(), remove_admin_branding_asset(), reset_admin_branding(), upload_admin_branding_asset(), delete_branding_asset(), detect_verified_image_ext() (+17 more)

## Knowledge Gaps
- **48 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `VoiceRag Technical Specification` connect `VoiceRag Technical Specification` to `bffProxy.ts`, `sessions.py`, `GeminiLiveTTSAdapter`?**
  _High betweenness centrality (0.294) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `AuthenticatedUser` (e.g. with `test_provider_connection()` and `trigger_reindex()`) actually correct?**
  _`AuthenticatedUser` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `Settings` be split into smaller, more focused modules?**
  _Cohesion score 0.11229946524064172 - nodes in this community are weakly interconnected._
- **Why does `9. Frontend Architecture & Route Map` connect `bffProxy.ts` to `VoiceRag Technical Specification`, `lucide-react`?**
  _High betweenness centrality (0.291) - this node is a cross-community bridge._
- **Are the 6 inferred relationships involving `entrypoint()` (e.g. with `.effective_voice_provider()` and `rpc_cancel_turn()`) actually correct?**
  _`entrypoint()` has 6 INFERRED edges - model-reasoned connections that need verification._
- **Should `sessions.py` be split into smaller, more focused modules?**
  _Cohesion score 0.11612903225806452 - nodes in this community are weakly interconnected._
- **Why does `9.3 Key Frontend Subsystems` connect `lucide-react` to `bffProxy.ts`?**
  _High betweenness centrality (0.191) - this node is a cross-community bridge._