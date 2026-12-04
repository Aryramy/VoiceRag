export type CapabilityType = "llm" | "stt" | "tts" | "embedding";

export type TabCategory =
  | "unified_ai"
  | "providers_models"
  | "auto_router"
  | "voices"
  | "rag"
  | "diagnostics";

export interface DiscoveredModel {
  id: string;
  name: string;
  capability: string;
  context_window?: number;
  supports_streaming?: boolean;
  dimensions?: number;
  supported_languages?: string[];
  supported_voices?: string[];
  recommended_tier?: string;
  description?: string;
}

export interface ProviderSummary {
  id: string;
  name: string;
  capabilities: string[];
  requires_key: boolean;
  key_configured: boolean;
  masked_key: string;
  auth_env?: string;
  default_base_url?: string;
  active_selection?: Record<string, any>;
}

export interface TestConnectionResult {
  status: "idle" | "running" | "success" | "error";
  latencyMs?: number;
  message?: string;
  audio_preview?: string;
  audioPreviewUrl?: string;
}

export interface VoiceTestResponse {
  success: boolean;
  latency_ms: number;
  message: string;
  audio_preview?: string;
  audioPreviewUrl?: string;
  capabilities_verified?: Record<string, any>;
}

export interface VoiceTestStatus {
  status: "idle" | "testing" | "success" | "error";
  latencyMs?: number;
  message?: string;
  audio_preview?: string;
  isPlaying?: boolean;
}

export interface MigrationConflictInfo {
  isOpen: boolean;
  currentModel: string;
  currentDim: number;
  targetModel: string;
  targetDim: number;
  documentCount: number;
}

export interface VoicePersona {
  id: string;
  name: string;
  gender?: string;
  description?: string;
  supported_languages?: string[];
}

