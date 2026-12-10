"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  Sparkles,
  Key,
  Cpu,
  Volume2,
  Globe2,
  Play,
  Square,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Save,
  Check,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  Info,
  ShieldCheck,
  UserCheck,
  Sliders,
  FileText,
  VolumeX,
  HardDrive,
  Download,
  Server,
  Zap,
  Gauge,
  HelpCircle,
  ArrowRight,
  Database,
  Layers,
  Settings2,
  ExternalLink,
  ShieldAlert,
  Radio,
} from "lucide-react";
import { SecretKeyField } from "@/components/ui/SecretKeyField";
import { StickySaveBar } from "@/components/ui/StickySaveBar";
import { Toast } from "@/components/ui/Toast";
import { authFetch } from "@/lib/apiClient";

interface DiscoveredModel {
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

interface DiscoveredVoice {
  id: string;
  name: string;
  gender?: string;
  language?: string;
  provider?: string;
  description?: string;
  sample_rate_hz?: number;
  preview_url?: string;
}

interface ProviderMeta {
  id: string;
  name: string;
  sub: string;
  badge?: string;
  description: string;
  keyEnv: string;
  baseUrlEnv?: string;
  defaultBaseUrl?: string;
}

interface LocalPreset {
  id: string;
  name: string;
  model: string;
  size: string;
  min_ram?: string;
  min_ram_gb?: number;
  description: string;
  embedding_model?: string;
}

interface LocalEngineStatus {
  online?: boolean;
  running?: boolean;
  ollama_running?: boolean;
  runtime?: string;
  version?: string;
  error?: string;
  error_detail?: string;
  hardware?: {
    total_ram_gb?: number;
    available_ram_gb?: number;
    ram_detected_gb?: number;
    recommended_preset?: string;
    recommended_preset_id?: string;
    recommended_model?: string;
    cpu_count?: number;
  };
  models?: Array<string | { name: string; size?: number | string; id?: string }>;
  installed_models?: Array<string | { name: string; size?: number | string }>;
  ready?: boolean;
}

const SUPPORTED_PROVIDERS: ProviderMeta[] = [
  {
    id: "gemini",
    name: "Google Gemini",
    sub: "Direct Vertex / AI Studio",
    badge: "Official Native",
    description: "Gemini 2.5/3.1 Flash LLMs, native Gemini Live audio, and high-fidelity multilingual TTS.",
    keyEnv: "GEMINI_API_KEY",
  },
  {
    id: "openai",
    name: "OpenAI",
    sub: "GPT-4o, TTS-1, Whisper",
    badge: "Direct Official",
    description: "Industry-standard GPT models, TTS-1/HD audio with alloy, echo, fable, and nova personas.",
    keyEnv: "OPENAI_API_KEY",
    baseUrlEnv: "OPENAI_BASE_URL",
    defaultBaseUrl: "https://api.openai.com/v1",
  },
  {
    id: "openrouter",
    name: "OpenRouter",
    sub: "Universal Inference Gateway",
    badge: "Multi-Model Router",
    description: "Access over 200+ models from Anthropic, Meta, DeepSeek, and ElevenLabs via unified gateway.",
    keyEnv: "OPENROUTER_API_KEY",
    baseUrlEnv: "OPENROUTER_BASE_URL",
    defaultBaseUrl: "https://openrouter.ai/api/v1",
  },
  {
    id: "cheaperinference",
    name: "CheaperInference.com",
    sub: "High-Throughput Fast Cascade",
    badge: "Ultra Low Cost",
    description: "Ultra-low-latency, budget-friendly inference with DeepSeek V3/R1 and Gemini TTS compatibility.",
    keyEnv: "CHEAPER_INFERENCE_API_KEY",
    baseUrlEnv: "CHEAPER_INFERENCE_BASE_URL",
    defaultBaseUrl: "https://api.cheaperinference.com/v1",
  },
  {
    id: "local",
    name: "Local LLM (Ollama / llama.cpp / LM Studio)",
    sub: "100% Offline / Private PC Inference",
    badge: "Local & Offline",
    description: "Run models locally on your PC via Ollama or custom local server with zero cloud dependence.",
    keyEnv: "LOCAL_LLM_API_KEY",
    baseUrlEnv: "LOCAL_LLM_URL",
    defaultBaseUrl: "http://127.0.0.1:11434",
  },
];

const CURATED_PRESETS: LocalPreset[] = [
  {
    id: "fast_laptop",
    name: "Fast Assistant (Light)",
    model: "gemma3:1b",
    size: "~0.9 GB",
    min_ram_gb: 8,
    description: "Ultra-fast lightweight model for low-latency voice and quick text answers.",
    embedding_model: "qwen3-embedding:0.6b",
  },
  {
    id: "balanced_recommended",
    name: "Smart Assistant (Balanced)",
    model: "qwen3.5:4b",
    size: "~2.8 GB",
    min_ram_gb: 12,
    description: "Well-rounded reasoning, rich multilingual phrasing, and high-quality RAG synthesis.",
    embedding_model: "qwen3-embedding:0.6b",
  },
  {
    id: "high_accuracy_gpu",
    name: "Pro Assistant (High Accuracy)",
    model: "qwen3:8b",
    size: "~5.2 GB",
    min_ram_gb: 20,
    description: "Deep analytical precision and complex document reasoning for high-spec rigs.",
    embedding_model: "qwen3-embedding:0.6b",
  },
];

const SERVER_PRESET_PILLS = [
  { label: "Ollama (11434)", url: "http://127.0.0.1:11434", runtime: "ollama" },
  { label: "LM Studio (1234)", url: "http://127.0.0.1:1234/v1", runtime: "lmstudio" },
  { label: "llama.cpp (9931)", url: "http://127.0.0.1:9931/v1", runtime: "llamacpp" },
  { label: "vLLM (8000)", url: "http://127.0.0.1:8000/v1", runtime: "vllm" },
];

const OFFLINE_EMBED_PRESETS = [
  { id: "qwen3-embedding:0.6b", name: "Qwen 3 Embedding (0.6B) - 1024 dims (Ollama Native)" },
  { id: "bge-small-en-v1.5", name: "BGE Small EN v1.5 - 384 dims (FastEmbed ONNX)" },
  { id: "bge-base-en-v1.5", name: "BGE Base EN v1.5 - 768 dims (FastEmbed ONNX)" },
  { id: "nomic-embed-text", name: "Nomic Embed Text - 768 dims (Ollama)" },
];

const RERANKER_MODELS = [
  { id: "BAAI/bge-reranker-v2-m3", name: "BAAI/bge-reranker-v2-m3 (Recommended Multilingual)" },
  { id: "BAAI/bge-reranker-base", name: "BAAI/bge-reranker-base (Lightweight CPU)" },
  { id: "BAAI/bge-reranker-large", name: "BAAI/bge-reranker-large (High Precision)" },
];

const SPEAKING_STYLES = [
  { id: "friendly", label: "Friendly & Conversational", desc: "Warm, engaging, empathetic, and approachable" },
  { id: "professional", label: "Professional", desc: "Composed, courteous, clear, and business-focused" },
  { id: "formal", label: "Formal", desc: "Precise, articulate, dignified, and structured" },
  { id: "casual", label: "Casual", desc: "Relaxed, informal, easygoing, and relatable" },
  { id: "enthusiastic", label: "Enthusiastic", desc: "High-energy, upbeat, optimistic, and encouraging" },
  { id: "custom", label: "Custom Style", desc: "Define your own specific vocal tone and personality" },
];

const OPENAI_REALTIME_VOICES = [
  { id: "marin", name: "Marin (Recommended, Natural)" },
  { id: "cedar", name: "Cedar (Recommended, Warm)" },
  { id: "alloy", name: "Alloy (Balanced Neutral)" },
  { id: "ash", name: "Ash (Casual, Direct)" },
  { id: "ballad", name: "Ballad (Expressive, Smooth)" },
  { id: "coral", name: "Coral (Bright, Energetic)" },
  { id: "echo", name: "Echo (Warm Conversational)" },
  { id: "sage", name: "Sage (Calm, Thoughtful)" },
  { id: "shimmer", name: "Shimmer (Clear, Melodic)" },
  { id: "verse", name: "Verse (Articulate, Dynamic)" },
];

export function UnifiedProviderSettings() {
  const [initialSettings, setInitialSettings] = useState<Record<string, string>>({});
  const [formSettings, setFormSettings] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null);

  const [selectedProvider, setSelectedProvider] = useState<string>("gemini");
  const activeProviderRef = useRef<string>("gemini");

  const [localMode, setLocalMode] = useState<"simple" | "advanced">("simple");
  const [localStatus, setLocalStatus] = useState<LocalEngineStatus | null>(null);
  const [localStatusError, setLocalStatusError] = useState<string | null>(null);
  const [isCheckingStatus, setIsCheckingStatus] = useState(false);
  const [installedLocalModels, setInstalledLocalModels] = useState<string[]>([]);
  const [catalogPresets, setCatalogPresets] = useState<LocalPreset[]>(CURATED_PRESETS);
  const [hardwareInfo, setHardwareInfo] = useState<{
    total_ram_gb?: number;
    available_ram_gb?: number;
    ram_detected_gb?: number;
    recommended_preset?: string;
    recommended_preset_id?: string;
    recommended_model?: string;
  }>({ total_ram_gb: 16.0, recommended_preset: "balanced_recommended", recommended_model: "qwen3.5:4b" });
  const [showManageModels, setShowManageModels] = useState(false);

  const [isPulling, setIsPulling] = useState(false);
  const [pullProgress, setPullProgress] = useState<{
    active: boolean;
    step: string;
    percent: number;
    downloadedBytes: number;
    totalBytes: number;
    model: string;
  }>({
    active: false,
    step: "",
    percent: 0,
    downloadedBytes: 0,
    totalBytes: 0,
    model: "",
  });

  const [isDetecting, setIsDetecting] = useState(false);
  const [isTestingLocal, setIsTestingLocal] = useState(false);
  const [localTestResult, setLocalTestResult] = useState<{
    success: boolean;
    latency_ms?: number;
    tokens_per_sec?: number;
    message: string;
    models?: any[];
  } | null>(null);

  const [showCompatGuide, setShowCompatGuide] = useState(false);
  const [offlineRagOpen, setOfflineRagOpen] = useState(true);

  const [llmModels, setLlmModels] = useState<DiscoveredModel[]>([]);
  const [ttsModels, setTtsModels] = useState<DiscoveredModel[]>([]);
  const [voices, setVoices] = useState<DiscoveredVoice[]>([]);
  const [loadingLlm, setLoadingLlm] = useState(false);
  const [loadingTts, setLoadingTts] = useState(false);
  const [loadingVoices, setLoadingVoices] = useState(false);

  const [testingConnection, setTestingConnection] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; message: string; latency_ms?: number } | null>(null);

  const [previewingVoice, setPreviewingVoice] = useState<string | null>(null);
  const currentAudioRef = useRef<HTMLAudioElement | null>(null);

  // Live Voice Testing & Inactive Voice Config Collapse State
  const [isTestingLive, setIsTestingLive] = useState(false);
  const [liveTestResult, setLiveTestResult] = useState<{
    engine?: string;
    success: boolean;
    latency_ms?: number;
    message: string;
    audio_preview?: string;
  } | null>(null);
  const [showInactiveEngines, setShowInactiveEngines] = useState(false);

  // Compiled Persona Preview Drawer State
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewTab, setPreviewTab] = useState<"text" | "voice" | "gemini_live" | "openai_realtime">("text");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [compiledPreviews, setCompiledPreviews] = useState<Record<string, string>>({});

  const [sectionsOpen, setSectionsOpen] = useState({
    provider: true,
    localConfig: true,
    llm: true,
    voiceEngine: true,
    persona: true,
    prompt: true,
  });

  const toggleSection = (key: keyof typeof sectionsOpen) => {
    setSectionsOpen((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const getProviderDefaults = (provId: string) => {
    if (provId === "local") {
      return {
        defaultLlmModel: "gemma3:1b",
        defaultTtsModel: "tts-1",
        defaultEn: "alloy",
        defaultHi: "nova",
        defaultAr: "sage",
      };
    }

    const defaultLlmModel =
      provId === "gemini"
        ? "gemini-3.1-flash-lite"
        : provId === "openai"
          ? "gpt-4o-mini"
          : provId === "openrouter"
            ? "openai/gpt-4o-mini"
            : "gemini-3.1-flash-lite";

    const defaultTtsModel =
      provId === "gemini"
        ? "gemini-3.8-flash-lite-tts"
        : provId === "openrouter"
          ? "elevenlabs/eleven-v4-turbo"
          : provId === "cheaperinference"
            ? "gemini-3.8-flash-lite-tts"
            : "tts-1";

    const defaultEn = provId === "gemini" || provId === "cheaperinference" ? "Kore" : provId === "openrouter" ? "george" : "alloy";
    const defaultHi = provId === "gemini" || provId === "cheaperinference" ? "Puck" : provId === "openrouter" ? "rachel" : "nova";
    const defaultAr = provId === "gemini" || provId === "cheaperinference" ? "Leda" : provId === "openrouter" ? "george" : "sage";

    return { defaultLlmModel, defaultTtsModel, defaultEn, defaultHi, defaultAr };
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const loadSettings = async () => {
    setIsLoading(true);
    try {
      const res = await authFetch("/api/settings");
      if (res.ok) {
        const data = await res.json();
        const flat: Record<string, string> = {};
        if (data.categories) {
          data.categories.forEach((cat: any) => {
            cat.settings.forEach((item: any) => {
              flat[item.key] = item.value || "";
            });
          });
        }
        if (data.effective) {
          flat["LLM_PROVIDER"] = data.effective.effective_llm_provider || flat["LLM_PROVIDER"] || "gemini";
          flat["TTS_PROVIDER"] = data.effective.effective_tts_provider || flat["TTS_PROVIDER"] || "gemini";
          flat["LLM_CHAT_MODEL"] = data.effective.effective_chat_model || flat["LLM_CHAT_MODEL"] || "";
          flat["TTS_MODEL"] = data.effective.effective_tts_model || flat["TTS_MODEL"] || "";
          flat["EMBEDDING_MODEL"] = data.effective.effective_embedding_model || flat["EMBEDDING_MODEL"] || "BAAI/bge-small-en-v1.5";
          flat["TTS_VOICE_EN"] = flat["TTS_VOICE_EN"] || data.effective.effective_tts_voice_en || "Puck";
          flat["TTS_VOICE_HI"] = flat["TTS_VOICE_HI"] || data.effective.effective_tts_voice_hi || "Kore";
          flat["TTS_VOICE_AR"] = flat["TTS_VOICE_AR"] || data.effective.effective_tts_voice_ar || "Aoede";
          flat["AGENT_NAME"] = data.effective.agent_name || flat["AGENT_NAME"] || "VoiceRag Assistant";
          flat["AGENT_DESCRIPTION"] = data.effective.agent_description || flat["AGENT_DESCRIPTION"] || "";
          flat["SPEAKING_STYLE"] = data.effective.speaking_style || flat["SPEAKING_STYLE"] || "professional";
          flat["CUSTOM_SPEAKING_STYLE_DESC"] = data.effective.custom_speaking_style_desc || flat["CUSTOM_SPEAKING_STYLE_DESC"] || "";
          flat["AGENT_BEHAVIOR_INSTRUCTIONS"] = data.effective.agent_behavior_instructions || flat["AGENT_BEHAVIOR_INSTRUCTIONS"] || "";
          flat["AGENT_GREETING"] = data.effective.agent_greeting || flat["AGENT_GREETING"] || "Hello! How can I help you today?";
          flat["CUSTOM_SYSTEM_PROMPT"] = data.effective.custom_system_prompt || flat["CUSTOM_SYSTEM_PROMPT"] || "";
          flat["VOICE_DELIVERY_NOTES"] =
            data.effective.voice_delivery_notes ||
            flat["VOICE_DELIVERY_NOTES"] ||
            data.effective.gemini_live_system_instruction ||
            flat["GEMINI_LIVE_SYSTEM_INSTRUCTION"] ||
            "";
          flat["VOICE_ENGINE_MODE"] = data.effective.voice_engine_mode || flat["VOICE_ENGINE_MODE"] || "modular_tts";
          flat["VOICE_MODE"] = data.effective.voice_mode || flat["VOICE_MODE"] || "standard";
          flat["GEMINI_LIVE_MODEL"] = data.effective.gemini_live_model || flat["GEMINI_LIVE_MODEL"] || "gemini-3.8-live";
          flat["GEMINI_LIVE_VOICE"] = data.effective.gemini_live_voice || flat["GEMINI_LIVE_VOICE"] || "Charon";
          flat["GEMINI_LIVE_THINKING_LEVEL"] = data.effective.gemini_live_thinking_level || flat["GEMINI_LIVE_THINKING_LEVEL"] || "LOW";
          flat["GEMINI_LIVE_SYSTEM_INSTRUCTION"] = flat["VOICE_DELIVERY_NOTES"];
          flat["GEMINI_LIVE_ENABLED"] = data.effective.gemini_live_enabled !== undefined ? String(data.effective.gemini_live_enabled) : (flat["GEMINI_LIVE_ENABLED"] || "false");
          flat["OPENAI_REALTIME_MODEL"] = data.effective.openai_realtime_model || flat["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini";
          flat["OPENAI_REALTIME_VOICE"] = data.effective.openai_realtime_voice || flat["OPENAI_REALTIME_VOICE"] || "marin";
          flat["OPENAI_REALTIME_VAD_MODE"] = data.effective.openai_realtime_vad_mode || flat["OPENAI_REALTIME_VAD_MODE"] || "semantic_vad";
          flat["OPENAI_REALTIME_VAD_EAGERNESS"] = data.effective.openai_realtime_vad_eagerness || flat["OPENAI_REALTIME_VAD_EAGERNESS"] || "auto";
          flat["OPENAI_REALTIME_BASE_URL"] = data.effective.openai_realtime_base_url || flat["OPENAI_REALTIME_BASE_URL"] || "";
        }

        flat["VOICE_ENGINE_MODE"] = flat["VOICE_ENGINE_MODE"] || (flat["VOICE_MODE"] === "gemini_live" ? "gemini_live" : "modular_tts");
        flat["VOICE_MODE"] = flat["VOICE_ENGINE_MODE"] === "gemini_live" ? "gemini_live" : "standard";
        flat["GEMINI_LIVE_MODEL"] = flat["GEMINI_LIVE_MODEL"] || "gemini-3.8-live";
        flat["GEMINI_LIVE_VOICE"] = flat["GEMINI_LIVE_VOICE"] || "Charon";
        flat["GEMINI_LIVE_THINKING_LEVEL"] = flat["GEMINI_LIVE_THINKING_LEVEL"] || "LOW";
        flat["VOICE_DELIVERY_NOTES"] = flat["VOICE_DELIVERY_NOTES"] || flat["GEMINI_LIVE_SYSTEM_INSTRUCTION"] || "";
        flat["GEMINI_LIVE_SYSTEM_INSTRUCTION"] = flat["VOICE_DELIVERY_NOTES"];
        flat["GEMINI_LIVE_ENABLED"] = flat["VOICE_ENGINE_MODE"] === "gemini_live" ? "true" : "false";
        flat["OPENAI_REALTIME_MODEL"] = flat["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini";
        flat["OPENAI_REALTIME_VOICE"] = flat["OPENAI_REALTIME_VOICE"] || "marin";
        flat["OPENAI_REALTIME_VAD_MODE"] = flat["OPENAI_REALTIME_VAD_MODE"] || "semantic_vad";
        flat["OPENAI_REALTIME_VAD_EAGERNESS"] = flat["OPENAI_REALTIME_VAD_EAGERNESS"] || "auto";
        flat["OPENAI_REALTIME_BASE_URL"] = flat["OPENAI_REALTIME_BASE_URL"] || "";

        flat["LOCAL_LLM_URL"] = flat["LOCAL_LLM_URL"] || "http://127.0.0.1:11434";
        flat["LOCAL_LLM_API_KEY"] = flat["LOCAL_LLM_API_KEY"] || "";
        flat["LOCAL_LLM_MODEL"] = flat["LOCAL_LLM_MODEL"] || "gemma3:1b";
        flat["LOCAL_CHAT_RUNTIME"] = flat["LOCAL_CHAT_RUNTIME"] || "ollama";
        flat["LOCAL_DISABLE_THINKING"] = flat["LOCAL_DISABLE_THINKING"] !== "false" ? "true" : "false";
        flat["LOCAL_SCRUB_THINK_TAGS"] = flat["LOCAL_SCRUB_THINK_TAGS"] !== "false" ? "true" : "false";
        flat["LOCAL_MAX_TOKENS"] = flat["LOCAL_MAX_TOKENS"] || "200";
        flat["LOCAL_NUM_CTX"] = flat["LOCAL_NUM_CTX"] || "4096";
        flat["OFFLINE_EMBED_MODEL"] = flat["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b";
        flat["OFFLINE_RERANK_ENABLED"] = flat["OFFLINE_RERANK_ENABLED"] !== "false" ? "true" : "false";
        flat["OFFLINE_RERANK_MODEL"] = flat["OFFLINE_RERANK_MODEL"] || "BAAI/bge-reranker-v2-m3";
        flat["OFFLINE_RERANK_THRESHOLD"] = flat["OFFLINE_RERANK_THRESHOLD"] || "0.35";
        flat["VOICE_PROVIDER"] = flat["VOICE_PROVIDER"] || (flat["LLM_PROVIDER"] === "local" ? "disabled" : flat["TTS_PROVIDER"] || "gemini");

        const currentProv = (flat["LLM_PROVIDER"] || "gemini").toLowerCase();
        const validProv = SUPPORTED_PROVIDERS.some((p) => p.id === currentProv) ? currentProv : "gemini";
        activeProviderRef.current = validProv;
        setSelectedProvider(validProv);

        setInitialSettings({ ...flat });
        setFormSettings({ ...flat });

        if (validProv === "local") {
          await checkLocalStatus();
          await fetchCatalog();
          const companionVoice = flat["VOICE_PROVIDER"];
          if (companionVoice && companionVoice !== "disabled") {
            const fetchedTts = await fetchTtsModels(companionVoice, flat["TTS_MODEL"]);
            const activeModel = flat["TTS_MODEL"] || (fetchedTts && fetchedTts[0]?.id) || "tts-1";
            await fetchVoices(companionVoice, activeModel, flat);
          }
        } else {
          const modularProv = flat["TTS_PROVIDER"] && flat["TTS_PROVIDER"] !== "disabled" ? flat["TTS_PROVIDER"] : validProv;
          const [fetchedLlm, fetchedTts] = await Promise.all([
            fetchLlmModels(validProv),
            fetchTtsModels(modularProv, flat["TTS_MODEL"]),
          ]);

          let activeModel = flat["TTS_MODEL"];
          if (fetchedTts && fetchedTts.length > 0) {
            const isValid = fetchedTts.some((m) => m.id === activeModel);
            if (!isValid) {
              activeModel = fetchedTts[0].id;
              flat["TTS_MODEL"] = activeModel;
              setFormSettings((prev) => ({ ...prev, TTS_MODEL: activeModel }));
              setInitialSettings((prev) => ({ ...prev, TTS_MODEL: activeModel }));
            }
          }

          if (activeModel) {
            await fetchVoices(modularProv, activeModel, flat);
          }
        }
      }
    } catch (err: any) {
      console.error("Failed to load settings:", err);
      setToast({ message: "Failed to load current settings", type: "error" });
    } finally {
      setIsLoading(false);
    }
  };

  const checkLocalStatus = async () => {
    setIsCheckingStatus(true);
    setLocalStatusError(null);
    try {
      const res = await authFetch("/api/local-llm/status", {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });

      const text = await res.text();
      let data: any = {};
      try {
        data = JSON.parse(text);
      } catch {
        data = { error: text };
      }

      if (!res.ok) {
        const errorMsg =
          data?.error_detail ||
          data?.error ||
          data?.detail ||
          `HTTP ${res.status}: Failed to reach Local LLM service`;
        setLocalStatusError(errorMsg);
        setLocalStatus({ online: false, running: false });
        return null;
      }

      const isOnline = Boolean(data.online ?? data.running ?? data.ollama_running ?? false);
      if (!isOnline) {
        setLocalStatus({ ...data, online: false, running: false });
        if (data.error_detail || data.error) {
          setLocalStatusError(null); // Keep error on localStatus so offline banner shows diagnostic
        }
      } else {
        setLocalStatus({ ...data, online: true, running: true });
        setLocalStatusError(null);
      }

      const rawModels = data.models || data.installed_models || [];
      if (Array.isArray(rawModels)) {
        const names = rawModels.map((m: any) =>
          typeof m === "string" ? m : m.name || m.id
        );
        setInstalledLocalModels(names);
      }
      if (data.hardware) {
        setHardwareInfo((prev) => ({ ...prev, ...data.hardware }));
      }
      return data;
    } catch (e: any) {
      const msg = e?.message || "Network error communicating with Local LLM API";
      setLocalStatusError(msg);
      setLocalStatus({ online: false, running: false });
      return null;
    } finally {
      setIsCheckingStatus(false);
    }
  };

  const fetchCatalog = async () => {
    try {
      const res = await authFetch("/api/local-llm/catalog");
      if (res.ok) {
        const data = await res.json();
        if (data.hardware) {
          setHardwareInfo((prev) => ({ ...prev, ...data.hardware }));
        }
        if (data.catalog?.chat_presets) {
          const presetsObj = data.catalog.chat_presets;
          const list = Object.values(presetsObj) as LocalPreset[];
          if (list.length > 0) {
            setCatalogPresets(list);
          }
        } else if (data.presets && Array.isArray(data.presets)) {
          setCatalogPresets(data.presets);
        }
      }
    } catch (e) {
      console.warn("Could not load /api/local-llm/catalog:", e);
    }
  };

  const handlePullModel = async (modelToPull: string, embedModelToPull = "qwen3-embedding:0.6b") => {
    setIsPulling(true);
    setPullProgress({
      active: true,
      step: `Pulling chat model: ${modelToPull}...`,
      percent: 0,
      downloadedBytes: 0,
      totalBytes: 0,
      model: modelToPull,
    });

    try {
      // Step 1: Pull Chat Model
      const resChat = await authFetch("/api/local-llm/pull", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: modelToPull,
          url: formSettings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
        }),
      });

      if (!resChat.ok) {
        const err = await resChat.json().catch(() => ({}));
        throw new Error(err.detail || err.message || `Download failed for ${modelToPull}`);
      }

      if (resChat.body) {
        const reader = resChat.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed || !trimmed.startsWith("data:")) continue;
            try {
              const jsonStr = trimmed.replace(/^data:\s*/, "");
              if (jsonStr === "[DONE]") continue;
              const event = JSON.parse(jsonStr);
              const comp = event.completed || event.downloaded || 0;
              const tot = event.total || 0;
              const calcPct = tot > 0 ? (comp / tot) * 100 : event.percent || 0;

              setPullProgress((prev) => ({
                ...prev,
                step: `Step 1/2: Pulling ${modelToPull} (${event.status || "downloading"})...`,
                percent: calcPct,
                downloadedBytes: comp,
                totalBytes: tot,
                model: modelToPull,
              }));
            } catch (e) {
              // chunk parse error ignored
            }
          }
        }
      }

      // Step 2: Pull Embedding Model
      setPullProgress({
        active: true,
        step: `Step 2/2: Pulling embedding model: ${embedModelToPull}...`,
        percent: 0,
        downloadedBytes: 0,
        totalBytes: 0,
        model: embedModelToPull,
      });

      const resEmbed = await authFetch("/api/local-llm/pull", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: embedModelToPull,
          url: formSettings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
        }),
      });

      if (resEmbed.ok && resEmbed.body) {
        const reader = resEmbed.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed || !trimmed.startsWith("data:")) continue;
            try {
              const jsonStr = trimmed.replace(/^data:\s*/, "");
              if (jsonStr === "[DONE]") continue;
              const event = JSON.parse(jsonStr);
              const comp = event.completed || event.downloaded || 0;
              const tot = event.total || 0;
              const calcPct = tot > 0 ? (comp / tot) * 100 : event.percent || 0;

              setPullProgress((prev) => ({
                ...prev,
                step: `Step 2/2: Pulling ${embedModelToPull} (${event.status || "downloading"})...`,
                percent: calcPct,
                downloadedBytes: comp,
                totalBytes: tot,
                model: embedModelToPull,
              }));
            } catch (e) {
              // chunk parse error ignored
            }
          }
        }
      }

      setFormSettings((prev) => ({
        ...prev,
        LOCAL_LLM_MODEL: modelToPull,
        LLM_CHAT_MODEL: modelToPull,
        FAST_LLM_MODEL: modelToPull,
        OFFLINE_EMBED_MODEL: embedModelToPull,
      }));

      setToast({
        message: `Chat model (${modelToPull}) and embedding model (${embedModelToPull}) installed and ready!`,
        type: "success",
      });

      setShowManageModels(false);
      await checkLocalStatus();
    } catch (err: any) {
      setToast({
        message: err.message || "Model installation failed",
        type: "error",
      });
    } finally {
      setIsPulling(false);
      setPullProgress((prev) => ({ ...prev, active: false }));
    }
  };

  const handleAutoDetectServer = async () => {
    setIsDetecting(true);
    try {
      const res = await authFetch("/api/local-llm/detect", { method: "POST" });
      const data = await res.json();
      const detectedServer =
        data.servers && Array.isArray(data.servers) && data.servers.length > 0
          ? data.servers[0]
          : data.detected
            ? data
            : null;

      if (res.ok && detectedServer) {
        setFormSettings((prev) => ({
          ...prev,
          LOCAL_LLM_URL: detectedServer.url || prev["LOCAL_LLM_URL"],
          LOCAL_CHAT_RUNTIME: detectedServer.runtime || prev["LOCAL_CHAT_RUNTIME"],
        }));
        setToast({
          message: `Detected ${detectedServer.name || detectedServer.runtime || "local server"} at ${detectedServer.url}!`,
          type: "success",
        });
        if (detectedServer.models && Array.isArray(detectedServer.models)) {
          setInstalledLocalModels(
            detectedServer.models.map((m: any) => (typeof m === "string" ? m : m.name || m.id))
          );
        }
      } else {
        setToast({
          message:
            data.message ||
            "No local server detected on standard loopback ports (11434, 1234, 9931, 8000).",
          type: "error",
        });
      }
    } catch (e: any) {
      setToast({ message: e.message || "Auto-detect request failed", type: "error" });
    } finally {
      setIsDetecting(false);
    }
  };

  const handleTestLocalConnection = async () => {
    setIsTestingLocal(true);
    setLocalTestResult(null);
    try {
      const payload = {
        url: formSettings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
        model: formSettings["LOCAL_LLM_MODEL"] || "gemma3:1b",
        api_key: formSettings["LOCAL_LLM_API_KEY"] || undefined,
        runtime: formSettings["LOCAL_CHAT_RUNTIME"] || "ollama",
      };

      const res = await authFetch("/api/local-llm/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      const returnedModels = data.available_models || data.models;

      setLocalTestResult({
        success: data.success ?? res.ok,
        latency_ms: data.latency_ms,
        tokens_per_sec: data.tokens_per_sec,
        message: data.message || (res.ok ? "Local server operational" : "Connection failed"),
        models: returnedModels,
      });

      if (returnedModels && Array.isArray(returnedModels) && returnedModels.length > 0) {
        setInstalledLocalModels(
          returnedModels.map((m: any) => (typeof m === "string" ? m : m.name || m.id))
        );
      }
    } catch (e: any) {
      setLocalTestResult({
        success: false,
        message: e.message || "Failed to reach local LLM server",
      });
    } finally {
      setIsTestingLocal(false);
    }
  };

  const currentProviderMeta = useMemo(() => {
    return SUPPORTED_PROVIDERS.find((p) => p.id === selectedProvider) || SUPPORTED_PROVIDERS[0];
  }, [selectedProvider]);

  const activeApiKey = formSettings[currentProviderMeta.keyEnv] || "";
  const isKeyConfigured = Boolean(
    activeApiKey && (activeApiKey.includes("...") || activeApiKey.length > 3)
  );

  const effectiveVoiceProvider =
    formSettings["VOICE_PROVIDER"] ||
    (selectedProvider === "local" ? "disabled" : selectedProvider);
  const isVoiceDisabled = effectiveVoiceProvider === "disabled";
  const voiceEngineMode = (
    formSettings["VOICE_ENGINE_MODE"] ||
    (formSettings["VOICE_MODE"] === "gemini_live" ? "gemini_live" : "modular_tts")
  ).toLowerCase() as "modular_tts" | "gemini_live" | "openai_realtime";
  const isGeminiLiveMode = voiceEngineMode === "gemini_live";
  const isOpenAIRealtimeMode = voiceEngineMode === "openai_realtime";
  const isModularTtsMode = voiceEngineMode === "modular_tts";

  const geminiKeyConfigured = Boolean(
    formSettings["GEMINI_API_KEY"] && formSettings["GEMINI_API_KEY"].trim().length > 0
  );
  const openaiKeyConfigured = Boolean(
    formSettings["OPENAI_API_KEY"] && formSettings["OPENAI_API_KEY"].trim().length > 0
  );

  const activeTtsModel =
    formSettings["TTS_MODEL"] || (ttsModels.length > 0 ? ttsModels[0].id : "");

  const fetchLlmModels = async (prov: string): Promise<DiscoveredModel[]> => {
    if (activeProviderRef.current !== prov) return [];
    setLoadingLlm(true);
    try {
      const res = await authFetch(`/api/providers/${prov}/models?capability=llm`);
      if (activeProviderRef.current !== prov) return [];
      if (res.ok) {
        const data = await res.json();
        const models: DiscoveredModel[] = data.models || [];
        setLlmModels(models);

        setFormSettings((prev) => {
          if (activeProviderRef.current !== prov) return prev;
          const currentModel = prev["LLM_CHAT_MODEL"] || "";
          const isValid = models.some((m) => m.id === currentModel);
          if (!isValid && models.length > 0) {
            return {
              ...prev,
              LLM_CHAT_MODEL: models[0].id,
              FAST_LLM_MODEL: models[0].id,
            };
          }
          return prev;
        });
        return models;
      } else {
        setLlmModels([]);
        return [];
      }
    } catch (err) {
      console.error("Failed to fetch LLM models:", err);
      if (activeProviderRef.current === prov) {
        setLlmModels([]);
      }
      return [];
    } finally {
      if (activeProviderRef.current === prov) {
        setLoadingLlm(false);
      }
    }
  };

  const fetchTtsModels = async (prov: string, presetModel?: string): Promise<DiscoveredModel[]> => {
    if (prov === "disabled") {
      setTtsModels([]);
      return [];
    }
    setLoadingTts(true);
    try {
      const res = await authFetch(`/api/providers/${prov}/models?capability=tts`);
      if (res.ok) {
        const data = await res.json();
        const models: DiscoveredModel[] = data.models || [];
        setTtsModels(models);

        setFormSettings((prev) => {
          const currentModel = presetModel || prev["TTS_MODEL"] || "";
          const isValid = models.some((m) => m.id === currentModel);
          if (!isValid && models.length > 0) {
            return {
              ...prev,
              TTS_MODEL: models[0].id,
            };
          } else if (presetModel && isValid) {
            return {
              ...prev,
              TTS_MODEL: presetModel,
            };
          }
          return prev;
        });
        return models;
      } else {
        setTtsModels([]);
        return [];
      }
    } catch (err) {
      console.error("Failed to fetch TTS models:", err);
      setTtsModels([]);
      return [];
    } finally {
      setLoadingTts(false);
    }
  };

  const fetchVoices = async (
    prov: string,
    model: string,
    overrideCurrent?: Record<string, string>
  ): Promise<DiscoveredVoice[]> => {
    if (prov === "disabled") {
      setVoices([]);
      return [];
    }
    setLoadingVoices(true);
    try {
      const res = await authFetch(`/api/providers/${prov}/voices?model=${encodeURIComponent(model)}`);
      if (res.ok) {
        const data = await res.json();
        const fetchedVoices: DiscoveredVoice[] = Array.isArray(data)
          ? data
          : Array.isArray(data.voices)
            ? data.voices
            : [];
        setVoices(fetchedVoices);

        if (fetchedVoices.length > 0) {
          const voiceIds = new Set(fetchedVoices.map((v) => v.id.toLowerCase()));
          const fallbackId = fetchedVoices[0].id;

          setFormSettings((prev) => {
            const current = overrideCurrent || prev;
            const updates: Record<string, string> = {};
            const en = (current["TTS_VOICE_EN"] || "").toLowerCase();
            const hi = (current["TTS_VOICE_HI"] || "").toLowerCase();
            const ar = (current["TTS_VOICE_AR"] || "").toLowerCase();

            if (!voiceIds.has(en)) {
              if (prov === "gemini") {
                const enCand = fetchedVoices.find((v) => v.id.toLowerCase() === "kore") || fetchedVoices[0];
                updates["TTS_VOICE_EN"] = enCand.id;
              } else if (prov === "openai") {
                const enCand = fetchedVoices.find((v) => v.id.toLowerCase() === "alloy") || fetchedVoices[0];
                updates["TTS_VOICE_EN"] = enCand.id;
              } else {
                updates["TTS_VOICE_EN"] = fallbackId;
              }
            }

            if (!voiceIds.has(hi)) {
              if (prov === "gemini") {
                const hiCand = fetchedVoices.find((v) => v.id.toLowerCase() === "puck") || fetchedVoices[0];
                updates["TTS_VOICE_HI"] = hiCand.id;
              } else if (prov === "openai") {
                const hiCand = fetchedVoices.find((v) => v.id.toLowerCase() === "nova") || fetchedVoices[0];
                updates["TTS_VOICE_HI"] = hiCand.id;
              } else {
                updates["TTS_VOICE_HI"] = fallbackId;
              }
            }

            if (!voiceIds.has(ar)) {
              if (prov === "gemini") {
                const arCand = fetchedVoices.find((v) => v.id.toLowerCase() === "leda" || v.id.toLowerCase() === "aoede") || fetchedVoices[0];
                updates["TTS_VOICE_AR"] = arCand.id;
              } else if (prov === "openai") {
                const arCand = fetchedVoices.find((v) => v.id.toLowerCase() === "sage") || fetchedVoices[0];
                updates["TTS_VOICE_AR"] = arCand.id;
              } else {
                updates["TTS_VOICE_AR"] = fallbackId;
              }
            }

            if (updates["TTS_VOICE_EN"]) {
              updates["TTS_VOICE"] = updates["TTS_VOICE_EN"];
            }

            if (overrideCurrent && Object.keys(updates).length > 0) {
              setInitialSettings((initPrev) => ({ ...initPrev, ...updates }));
            }

            return Object.keys(updates).length > 0 ? { ...prev, ...updates } : prev;
          });
        }
        return fetchedVoices;
      } else {
        setVoices([]);
        return [];
      }
    } catch (err) {
      console.error("Failed to fetch voices:", err);
      setVoices([]);
      return [];
    } finally {
      setLoadingVoices(false);
    }
  };

  const handleSelectProvider = async (provId: string) => {
    activeProviderRef.current = provId;
    setSelectedProvider(provId);

    const { defaultLlmModel, defaultTtsModel, defaultEn, defaultHi, defaultAr } =
      getProviderDefaults(provId);

    setLlmModels([]);
    setTestResult(null);
    setLocalTestResult(null);

    if (provId === "local") {
      setFormSettings((prev) => ({
        ...prev,
        LLM_PROVIDER: "local",
        VOICE_PROVIDER: prev["VOICE_PROVIDER"] || "disabled",
        LOCAL_LLM_MODEL: prev["LOCAL_LLM_MODEL"] || defaultLlmModel,
        LLM_CHAT_MODEL: prev["LOCAL_LLM_MODEL"] || defaultLlmModel,
        FAST_LLM_MODEL: prev["LOCAL_LLM_MODEL"] || defaultLlmModel,
      }));
      await checkLocalStatus();
      await fetchCatalog();
    } else {
      // Keep Voice Engine Architecture (modular_tts / gemini_live / openai_realtime) decoupled from LLM provider.
      // Only default modular TTS fields if modular TTS is active and hasn't been customized yet.
      setFormSettings((prev) => ({
        ...prev,
        LLM_PROVIDER: provId,
        LLM_CHAT_MODEL: defaultLlmModel,
        FAST_LLM_MODEL: defaultLlmModel,
        ...(isModularTtsMode && !prev["TTS_PROVIDER"]
          ? {
              VOICE_PROVIDER: provId,
              TTS_PROVIDER: provId,
              STT_PROVIDER: provId,
              TTS_MODEL: defaultTtsModel,
              TTS_VOICE_EN: defaultEn,
              TTS_VOICE: defaultEn,
              TTS_VOICE_HI: defaultHi,
              TTS_VOICE_AR: defaultAr,
            }
          : {}),
      }));

      await fetchLlmModels(provId);
    }
  };

  const handleTestConnection = async () => {
    setTestingConnection(true);
    setTestResult(null);

    try {
      const payload: Record<string, any> = {
        provider: selectedProvider,
        capability: "llm",
        api_key: formSettings[currentProviderMeta.keyEnv] || undefined,
        base_url: currentProviderMeta.baseUrlEnv ? formSettings[currentProviderMeta.baseUrlEnv] : undefined,
      };

      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      if (res.ok && data.success) {
        setTestResult({
          success: true,
          message: data.message || "Connection verified successfully!",
          latency_ms: data.latency_ms,
        });
      } else {
        setTestResult({
          success: false,
          message: data.message || "Connection validation failed. Check your API key.",
          latency_ms: data.latency_ms,
        });
      }
    } catch (err: any) {
      setTestResult({
        success: false,
        message: err.message || "Network error while testing connection.",
      });
    } finally {
      setTestingConnection(false);
    }
  };

  const handlePreviewVoice = async (voiceId: string) => {
    if (previewingVoice === voiceId) {
      if (currentAudioRef.current) {
        currentAudioRef.current.pause();
        currentAudioRef.current = null;
      }
      setPreviewingVoice(null);
      return;
    }

    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
    }

    setPreviewingVoice(voiceId);

    const voiceProv =
      effectiveVoiceProvider !== "disabled"
        ? effectiveVoiceProvider
        : selectedProvider === "local"
          ? "openai"
          : selectedProvider;

    try {
      const keyEnvName =
        voiceProv === "openai"
          ? "OPENAI_API_KEY"
          : voiceProv === "openrouter"
            ? "OPENROUTER_API_KEY"
            : voiceProv === "cheaperinference"
              ? "CHEAPER_INFERENCE_API_KEY"
              : "GEMINI_API_KEY";

      const payload = {
        provider: voiceProv,
        capability: "tts",
        model: activeTtsModel,
        voice_id: voiceId,
        api_key: formSettings[keyEnvName] || undefined,
      };

      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      const rawPreview = data.audio_preview || data.audioPreviewUrl || data.audio_data;
      if (res.ok && rawPreview) {
        const audioSrc = rawPreview.startsWith("data:") ? rawPreview : `data:audio/wav;base64,${rawPreview}`;
        const audio = new Audio(audioSrc);
        currentAudioRef.current = audio;
        audio.onended = () => {
          setPreviewingVoice(null);
          currentAudioRef.current = null;
        };
        audio.onerror = (e) => {
          console.error("Audio preview playback failed:", e);
          setPreviewingVoice(null);
          currentAudioRef.current = null;
          setToast({ message: "Failed to play audio preview", type: "error" });
        };
        await audio.play();
      } else {
        setPreviewingVoice(null);
        setToast({ message: data.message || "Audio preview unavailable for this voice", type: "error" });
      }
    } catch (err: any) {
      setPreviewingVoice(null);
      setToast({ message: err.message || "Voice preview error", type: "error" });
    }
  };

  const handleTestLiveEngine = async (engine: "gemini_live" | "openai_realtime") => {
    setIsTestingLive(true);
    setLiveTestResult(null);

    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
    }

    try {
      const bodyPayload =
        engine === "gemini_live"
          ? {
              engine: "gemini_live",
              model: formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live",
              voice_id: formSettings["GEMINI_LIVE_VOICE"] || "Charon",
              thinking_level: formSettings["GEMINI_LIVE_THINKING_LEVEL"] || "LOW",
            }
          : {
              engine: "openai_realtime",
              model: formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini",
              voice_id: formSettings["OPENAI_REALTIME_VOICE"] || "marin",
              base_url: formSettings["OPENAI_REALTIME_BASE_URL"] || undefined,
            };

      const res = await authFetch("/api/admin/voice/test-live", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyPayload),
      });

      const data = await res.json();
      if (!res.ok) {
        const errMsg = data?.detail || data?.message || "Live stream test failed";
        setLiveTestResult({ engine, success: false, message: errMsg });
        setToast({ message: errMsg, type: "error" });
        return;
      }

      setLiveTestResult({ ...data, engine });

      const rawPreview = data.audio_preview || data.audioPreviewUrl || data.audio_data;
      if (data.success && rawPreview) {
        const audioSrc = rawPreview.startsWith("data:") ? rawPreview : `data:audio/wav;base64,${rawPreview}`;
        const audio = new Audio(audioSrc);
        currentAudioRef.current = audio;
        audio.play().catch((e) => console.log("Audio autoplay prevented:", e));
      } else if (!data.success) {
        setToast({ message: data.message || "Live stream test failed", type: "error" });
      }
    } catch (err: any) {
      const msg = err.message || "Failed to connect to Live WebSocket";
      setLiveTestResult({ engine, success: false, message: msg });
      setToast({ message: msg, type: "error" });
    } finally {
      setIsTestingLive(false);
    }
  };

  const fetchPersonaPreview = async (overrideSettings?: Record<string, string>) => {
    const src = overrideSettings || formSettings;
    setPreviewLoading(true);
    try {
      const params = new URLSearchParams({
        agent_name: src["AGENT_NAME"] || "",
        agent_description: src["AGENT_DESCRIPTION"] || "",
        speaking_style: src["SPEAKING_STYLE"] || "friendly",
        custom_speaking_style_desc: src["CUSTOM_SPEAKING_STYLE_DESC"] || "",
        agent_greeting: src["AGENT_GREETING"] || "",
        agent_behavior_instructions: src["AGENT_BEHAVIOR_INSTRUCTIONS"] || "",
        custom_system_prompt: src["CUSTOM_SYSTEM_PROMPT"] || "",
        voice_delivery_notes: src["VOICE_DELIVERY_NOTES"] || "",
      });
      const res = await authFetch(`/api/admin/persona/preview?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setCompiledPreviews(data.prompts || {});
      }
    } catch (err) {
      console.warn("Failed to load compiled persona preview:", err);
    } finally {
      setPreviewLoading(false);
    }
  };

  useEffect(() => {
    if (!previewOpen) return;
    const timer = setTimeout(() => {
      fetchPersonaPreview(formSettings);
    }, 180);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    previewOpen,
    formSettings["AGENT_NAME"],
    formSettings["AGENT_DESCRIPTION"],
    formSettings["SPEAKING_STYLE"],
    formSettings["CUSTOM_SPEAKING_STYLE_DESC"],
    formSettings["AGENT_GREETING"],
    formSettings["AGENT_BEHAVIOR_INSTRUCTIONS"],
    formSettings["CUSTOM_SYSTEM_PROMPT"],
    formSettings["VOICE_DELIVERY_NOTES"],
  ]);

  const handleResetPrompt = async () => {
    if (!window.confirm("Are you sure you want to reset the custom prompt and agent behavior to default?")) {
      return;
    }

    try {
      const res = await authFetch("/api/settings/reset-prompt", { method: "POST" });
      if (res.ok) {
        setFormSettings((prev) => ({
          ...prev,
          CUSTOM_SYSTEM_PROMPT: "",
          AGENT_BEHAVIOR_INSTRUCTIONS: "",
          SPEAKING_STYLE: "professional",
        }));
        setToast({ message: "Agent prompt and behavior reset to default", type: "success" });
      } else {
        throw new Error("Reset prompt failed");
      }
    } catch (err: any) {
      setToast({ message: err.message || "Failed to reset prompt", type: "error" });
    }
  };

  const isDirty = useMemo(() => {
    return Object.keys(formSettings).some((k) => {
      const orig = initialSettings[k] || "";
      const curr = formSettings[k] || "";
      return orig !== curr;
    });
  }, [formSettings, initialSettings]);

  const handleSave = async () => {
    setIsSaving(true);
    try {
      const payload: Record<string, string> = {};
      Object.keys(formSettings).forEach((k) => {
        const val = formSettings[k];
        if (k.includes("KEY") || k.includes("SECRET")) {
          const trimmedVal = (val || "").trim();
          if (trimmedVal && !trimmedVal.includes("...") && !/^[*•]+$/.test(trimmedVal)) {
            payload[k] = trimmedVal;
          }
        } else {
          payload[k] = val;
        }
      });

      payload["LLM_PROVIDER"] = selectedProvider;
      payload["VOICE_PROVIDER"] =
        formSettings["VOICE_PROVIDER"] || (selectedProvider === "local" ? "disabled" : selectedProvider);
      payload["LOCAL_LLM_URL"] = formSettings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434";
      payload["LOCAL_LLM_API_KEY"] = formSettings["LOCAL_LLM_API_KEY"] || "";
      payload["LOCAL_LLM_MODEL"] = formSettings["LOCAL_LLM_MODEL"] || "gemma3:1b";
      payload["LOCAL_CHAT_RUNTIME"] = formSettings["LOCAL_CHAT_RUNTIME"] || "ollama";
      payload["LOCAL_DISABLE_THINKING"] = formSettings["LOCAL_DISABLE_THINKING"] !== "false" ? "true" : "false";
      payload["LOCAL_SCRUB_THINK_TAGS"] = formSettings["LOCAL_SCRUB_THINK_TAGS"] !== "false" ? "true" : "false";
      payload["LOCAL_MAX_TOKENS"] = formSettings["LOCAL_MAX_TOKENS"] || "200";
      payload["LOCAL_NUM_CTX"] = formSettings["LOCAL_NUM_CTX"] || "4096";
      payload["OFFLINE_EMBED_MODEL"] = formSettings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b";
      payload["OFFLINE_RERANK_ENABLED"] = formSettings["OFFLINE_RERANK_ENABLED"] !== "false" ? "true" : "false";
      payload["OFFLINE_RERANK_MODEL"] = formSettings["OFFLINE_RERANK_MODEL"] || "BAAI/bge-reranker-v2-m3";
      payload["OFFLINE_RERANK_THRESHOLD"] = formSettings["OFFLINE_RERANK_THRESHOLD"] || "0.35";

      payload["VOICE_ENGINE_MODE"] = voiceEngineMode;
      payload["VOICE_MODE"] = isGeminiLiveMode ? "gemini_live" : "standard";
      payload["GEMINI_LIVE_ENABLED"] = isGeminiLiveMode ? "true" : "false";

      if (formSettings["GEMINI_LIVE_MODEL"]) {
        payload["GEMINI_LIVE_MODEL"] = formSettings["GEMINI_LIVE_MODEL"];
      }
      if (formSettings["GEMINI_LIVE_VOICE"]) {
        payload["GEMINI_LIVE_VOICE"] = formSettings["GEMINI_LIVE_VOICE"];
      }
      if (formSettings["GEMINI_LIVE_THINKING_LEVEL"]) {
        payload["GEMINI_LIVE_THINKING_LEVEL"] = formSettings["GEMINI_LIVE_THINKING_LEVEL"];
      }

      const deliveryNotes = formSettings["VOICE_DELIVERY_NOTES"] ?? "";
      payload["VOICE_DELIVERY_NOTES"] = deliveryNotes;
      payload["GEMINI_LIVE_SYSTEM_INSTRUCTION"] = deliveryNotes;
      payload["CUSTOM_SPEAKING_STYLE_DESC"] = formSettings["CUSTOM_SPEAKING_STYLE_DESC"] ?? "";

      if (formSettings["OPENAI_REALTIME_MODEL"]) {
        payload["OPENAI_REALTIME_MODEL"] = formSettings["OPENAI_REALTIME_MODEL"];
      }
      if (formSettings["OPENAI_REALTIME_VOICE"]) {
        payload["OPENAI_REALTIME_VOICE"] = formSettings["OPENAI_REALTIME_VOICE"];
      }
      if (formSettings["OPENAI_REALTIME_VAD_MODE"]) {
        payload["OPENAI_REALTIME_VAD_MODE"] = formSettings["OPENAI_REALTIME_VAD_MODE"];
      }
      if (formSettings["OPENAI_REALTIME_VAD_EAGERNESS"]) {
        payload["OPENAI_REALTIME_VAD_EAGERNESS"] = formSettings["OPENAI_REALTIME_VAD_EAGERNESS"];
      }
      payload["OPENAI_REALTIME_BASE_URL"] = formSettings["OPENAI_REALTIME_BASE_URL"] ?? "";

      if (isModularTtsMode) {
        const curTts = formSettings["TTS_MODEL"] || "";
        if (curTts.includes("live") || !curTts) {
          payload["TTS_MODEL"] = "gemini-3.8-flash-lite-tts";
          if (effectiveVoiceProvider === "gemini") {
            payload["GEMINI_TTS_MODEL"] = "gemini-3.8-flash-lite-tts";
          }
        }
      }

      if (selectedProvider === "local") {
        const localM = formSettings["LOCAL_LLM_MODEL"] || "gemma3:1b";
        payload["LLM_CHAT_MODEL"] = localM;
        payload["FAST_LLM_MODEL"] = localM;
      } else {
        const chosenLlm = formSettings["LLM_CHAT_MODEL"] || "";
        if (selectedProvider === "gemini" && chosenLlm) {
          payload["GEMINI_CHAT_MODEL"] = chosenLlm;
          payload["GEMINI_FAST_MODEL"] = chosenLlm;
        } else if (selectedProvider === "openai" && chosenLlm) {
          payload["OPENAI_CHAT_MODEL"] = chosenLlm;
          payload["OPENAI_FAST_MODEL"] = chosenLlm;
        } else if (selectedProvider === "openrouter" && chosenLlm) {
          payload["OPENROUTER_CHAT_MODEL"] = chosenLlm;
        } else if (selectedProvider === "cheaperinference" && chosenLlm) {
          payload["CHEAPER_INFERENCE_MODEL"] = chosenLlm;
        }
      }

      const modProv = payload["VOICE_PROVIDER"];
      if (modProv === "disabled") {
        payload["TTS_PROVIDER"] = "disabled";
        payload["STT_PROVIDER"] = "disabled";
      } else {
        payload["TTS_PROVIDER"] = modProv;
        payload["STT_PROVIDER"] = modProv;
        const chosenTts = formSettings["TTS_MODEL"] || "";
        if (chosenTts && !chosenTts.includes("live")) {
          if (modProv === "gemini") payload["GEMINI_TTS_MODEL"] = chosenTts;
          else if (modProv === "openai") payload["OPENAI_TTS_MODEL"] = chosenTts;
          else if (modProv === "openrouter") payload["OPENROUTER_TTS_MODEL"] = chosenTts;
        }
      }

      if (formSettings["TTS_VOICE_EN"]) {
        payload["TTS_VOICE_EN"] = formSettings["TTS_VOICE_EN"];
        payload["TTS_VOICE"] = formSettings["TTS_VOICE_EN"];
      }
      if (formSettings["TTS_VOICE_HI"]) payload["TTS_VOICE_HI"] = formSettings["TTS_VOICE_HI"];
      if (formSettings["TTS_VOICE_AR"]) payload["TTS_VOICE_AR"] = formSettings["TTS_VOICE_AR"];

      const res = await authFetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ settings: payload }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || "Failed to save settings");
      }

      const updatedSettings = { ...formSettings, ...payload };
      setInitialSettings(updatedSettings);
      setFormSettings(updatedSettings);
      setToast({ message: "Unified provider and voice control settings saved successfully!", type: "success" });
    } catch (err: any) {
      setToast({ message: err.message || "Failed to save settings", type: "error" });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDiscard = async () => {
    setFormSettings(initialSettings);
    const prevProv = (initialSettings["LLM_PROVIDER"] || "gemini").toLowerCase();
    const validPrev = SUPPORTED_PROVIDERS.some((p) => p.id === prevProv) ? prevProv : "gemini";
    activeProviderRef.current = validPrev;
    setSelectedProvider(validPrev);

    if (validPrev === "local") {
      await checkLocalStatus();
    } else {
      await fetchLlmModels(validPrev);
    }
    const modProv = initialSettings["TTS_PROVIDER"] && initialSettings["TTS_PROVIDER"] !== "disabled"
      ? initialSettings["TTS_PROVIDER"]
      : (validPrev === "local" ? "disabled" : validPrev);
    if (modProv && modProv !== "disabled") {
      const fetchedTts = await fetchTtsModels(modProv, initialSettings["TTS_MODEL"]);
      const resolvedTts = initialSettings["TTS_MODEL"] || (fetchedTts && fetchedTts[0]?.id) || "";
      if (resolvedTts) {
        await fetchVoices(modProv, resolvedTts, initialSettings);
      }
    }
  };

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4 text-content-muted">
        <RefreshCw className="w-8 h-8 animate-spin text-accent" />
        <p className="text-sm">Loading dynamic AI provider and local engine configurations...</p>
      </div>
    );
  }

  const activeLocalModel = formSettings["LOCAL_LLM_MODEL"] || "gemma3:1b";
  const isOllamaRunning = Boolean(localStatus?.online ?? localStatus?.running);
  const isEngineReady = isOllamaRunning && installedLocalModels.includes(activeLocalModel);

  const activeTextModelDisplay =
    selectedProvider === "local"
      ? activeLocalModel
      : formSettings["LLM_CHAT_MODEL"] || "default";

  const activeVoicePillLabel = isOpenAIRealtimeMode
    ? `OpenAI Realtime · ${formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini"}`
    : isGeminiLiveMode
      ? `Gemini Live · ${formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live"}`
      : isVoiceDisabled
        ? "Offline Text-Only"
        : `Modular TTS · ${activeTtsModel || effectiveVoiceProvider}`;

  const activeRagModelDisplay =
    selectedProvider === "local"
      ? formSettings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b"
      : formSettings["EMBEDDING_MODEL"] || "BAAI/bge-small-en-v1.5";

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-36">
      {toast && (
        <Toast
          message={toast.message}
          type={toast.type}
          onClose={() => setToast(null)}
        />
      )}

      {/* Overview Banner */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-success animate-pulse" />
            <h1 className="text-xl font-bold font-serif text-content-primary">
              AI Provider &amp; Voice Control Center
            </h1>
          </div>
          <p className="text-xs sm:text-sm text-content-muted mt-1 max-w-2xl">
            Configure dynamic cloud inference, high-speed local offline LLMs, provider-independent Live Voice engines, and private vector RAG pipelines.
          </p>
        </div>

        {/* Live Active Header Pills */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="px-2.5 py-1 rounded-full bg-accent/10 border border-accent/20 text-accent font-medium">
            LLM: {selectedProvider} · {activeTextModelDisplay}
          </span>
          <span className={`px-2.5 py-1 rounded-full border font-medium ${
            isOpenAIRealtimeMode
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-500 font-semibold"
              : isGeminiLiveMode
                ? "bg-indigo-500/10 border-indigo-500/30 text-indigo-500 font-semibold"
                : "bg-surface-hover border-border text-content-secondary"
          }`}>
            Voice: {activeVoicePillLabel}
          </span>
          <span className="px-2.5 py-1 rounded-full bg-surface-hover border border-border text-content-secondary font-medium">
            RAG: {activeRagModelDisplay}
          </span>
        </div>
      </div>

      {/* SECTION 1: PROVIDER CARDS (3+2 RESPONSIVE GRID, NO TITLE TRUNCATION) */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div
          onClick={() => toggleSection("provider")}
          className="flex items-center justify-between cursor-pointer select-none"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
              <span className="text-xs font-bold">1</span>
            </div>
            <div>
              <h2 className="text-sm font-semibold text-content-primary">
                Select Active Text &amp; RAG LLM Provider
              </h2>
              <p className="text-xs text-content-muted">
                Choose cloud gateways or run 100% offline local inference. Voice engines in Section 4 operate independently.
              </p>
            </div>
          </div>
          {sectionsOpen.provider ? (
            <ChevronUp className="w-4 h-4 text-content-muted" />
          ) : (
            <ChevronDown className="w-4 h-4 text-content-muted" />
          )}
        </div>

        {sectionsOpen.provider && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
            {SUPPORTED_PROVIDERS.map((prov) => {
              const isSelected = selectedProvider === prov.id;
              const hasKey = prov.id === "local" || Boolean(formSettings[prov.keyEnv]);

              return (
                <button
                  key={prov.id}
                  type="button"
                  onClick={() => handleSelectProvider(prov.id)}
                  className={`p-4 rounded-xl border text-left transition-all relative flex flex-col justify-between gap-2 ${isSelected
                    ? "border-accent bg-accent/5 ring-2 ring-accent/30 shadow-subtle"
                    : "border-border bg-canvas hover:bg-surface-hover"
                    }`}
                >
                  <div className="space-y-1.5">
                    <div className="text-sm font-bold text-content-primary leading-snug">
                      {prov.name}
                    </div>
                    <div>
                      {prov.id === "local" ? (
                        <span className="inline-block text-[10px] px-2 py-0.5 rounded-md bg-accent/10 text-accent border border-accent/20 font-medium">
                          {prov.badge}
                        </span>
                      ) : hasKey ? (
                        <span className="inline-block text-[10px] px-2 py-0.5 rounded-md bg-success/10 text-success border border-success/20 font-medium">
                          Configured
                        </span>
                      ) : (
                        <span className="inline-block text-[10px] px-2 py-0.5 rounded-md bg-warning/10 text-warning border border-warning/20 font-medium">
                          Key Needed
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-content-muted leading-relaxed line-clamp-2">
                      {prov.description}
                    </p>
                  </div>
                  <div className="text-[10px] text-accent font-mono truncate">
                    {prov.sub}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* SECTION 2: LOCAL LLM CONFIGURATION (Visible when 'local' is selected) */}
      {selectedProvider === "local" ? (
        <div className="p-6 rounded-2xl bg-surface border border-accent/30 shadow-subtle space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
                <span className="text-xs font-bold">2</span>
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-semibold text-content-primary">
                    Local LLM Engine Configuration
                  </h2>
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-accent/10 text-accent font-bold uppercase">
                    100% Offline
                  </span>
                </div>
                <p className="text-xs text-content-muted">
                  Control Ollama orchestration, hardware RAM presets, streaming model installation, or custom local endpoints.
                </p>
              </div>
            </div>

            <div className="flex items-center bg-canvas p-1 rounded-xl border border-border shrink-0">
              <button
                type="button"
                onClick={() => setLocalMode("simple")}
                className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-all ${localMode === "simple"
                  ? "bg-accent text-white shadow-subtle"
                  : "text-content-muted hover:text-content-primary"
                  }`}
              >
                Simple Mode (Recommended)
              </button>
              <button
                type="button"
                onClick={() => setLocalMode("advanced")}
                className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-all ${localMode === "advanced"
                  ? "bg-accent text-white shadow-subtle"
                  : "text-content-muted hover:text-content-primary"
                  }`}
              >
                Advanced Mode
              </button>
            </div>
          </div>

          {/* SIMPLE MODE */}
          {localMode === "simple" && (
            <div className="space-y-5">
              {localStatusError ? (
                <div className="p-6 rounded-xl bg-canvas border border-destructive/40 space-y-4">
                  <div className="flex items-start gap-3">
                    <div className="w-8 h-8 rounded-lg bg-destructive/10 text-destructive flex items-center justify-center shrink-0 mt-0.5">
                      <AlertTriangle className="w-5 h-5" />
                    </div>
                    <div className="space-y-1 flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-bold text-destructive">
                          Backend API Communication Error
                        </h3>
                        <span className="text-[10px] px-2 py-0.5 rounded bg-destructive/10 text-destructive font-mono font-semibold">
                          HTTP / Service Failure
                        </span>
                      </div>
                      <p className="text-xs text-content-secondary mt-1 leading-relaxed">
                        The web app could not communicate with the Local LLM backend service. This indicates an issue with the FastAPI server or proxy routing, not that Ollama is missing.
                      </p>
                      <div className="mt-2 p-2.5 rounded-lg bg-surface border border-destructive/20 font-mono text-xs text-destructive break-all">
                        {localStatusError}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-3 pt-2">
                    <button
                      type="button"
                      onClick={checkLocalStatus}
                      disabled={isCheckingStatus}
                      className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-destructive text-white text-xs font-semibold shadow-subtle hover:bg-destructive/90 transition-colors"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${isCheckingStatus ? "animate-spin" : ""}`} />
                      <span>Retry Status Check</span>
                    </button>
                  </div>
                </div>
              ) : !isOllamaRunning ? (
                <div className="p-6 rounded-xl bg-canvas border border-warning/30 space-y-4">
                  <div className="flex items-start gap-3">
                    <div className="w-8 h-8 rounded-lg bg-warning/10 text-warning flex items-center justify-center shrink-0 mt-0.5">
                      <AlertTriangle className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-content-primary">
                        Ollama Engine Not Detected
                      </h3>
                      <p className="text-xs text-content-muted mt-1 leading-relaxed">
                        To run local models offline with zero cloud latency, Ollama must be installed and active on your workstation (port 11434).
                      </p>
                      {localStatus?.error_detail && (
                        <div className="mt-2 p-2 rounded bg-surface border border-warning/20 font-mono text-[11px] text-content-muted break-all">
                          Diagnostic: {localStatus.error_detail}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-3 pt-2">
                    <a
                      href="https://ollama.com/download"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white text-xs font-semibold shadow-subtle hover:bg-accent-hover transition-colors"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Download Ollama</span>
                      <ExternalLink className="w-3 h-3 ml-0.5" />
                    </a>

                    <button
                      type="button"
                      onClick={checkLocalStatus}
                      disabled={isCheckingStatus}
                      className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-surface border border-border text-xs font-semibold text-content-primary hover:bg-surface-hover transition-colors"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${isCheckingStatus ? "animate-spin" : ""}`} />
                      <span>Check Again</span>
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-canvas border border-border">
                    <div className="flex items-center gap-2">
                      <span className="w-2.5 h-2.5 rounded-full bg-success" />
                      <span className="text-xs font-semibold text-content-primary">
                        Ollama Operational ({localStatus?.version || "active"})
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="text-xs px-2.5 py-1 rounded-full bg-accent/10 border border-accent/20 text-accent font-semibold font-mono flex items-center gap-1">
                        <HardDrive className="w-3 h-3" />
                        <span>{(hardwareInfo.total_ram_gb || hardwareInfo.ram_detected_gb || 16.0).toFixed(1)} GB RAM detected</span>
                      </span>
                    </div>
                  </div>

                  {isEngineReady && !showManageModels ? (
                    <div className="p-5 rounded-xl bg-success/5 border border-success/20 space-y-3">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <CheckCircle2 className="w-5 h-5 text-success" />
                          <div>
                            <span className="text-sm font-bold text-content-primary">
                              Local Engine Ready & Active
                            </span>
                            <div className="text-xs text-content-secondary font-mono mt-0.5">
                              Model: <span className="font-bold text-accent">{activeLocalModel}</span>
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={handleTestLocalConnection}
                            disabled={isTestingLocal}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface border border-border text-xs font-semibold text-content-primary hover:bg-surface-hover transition-colors"
                          >
                            <Gauge className="w-3.5 h-3.5 text-accent" />
                            <span>{isTestingLocal ? "Testing..." : "Test Speed"}</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => setShowManageModels(true)}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-hover text-xs font-semibold text-content-primary border border-border hover:bg-border transition-colors"
                          >
                            <Settings2 className="w-3.5 h-3.5" />
                            <span>Manage / Add Models</span>
                          </button>
                        </div>
                      </div>

                      <p className="text-xs text-content-muted leading-relaxed">
                        Optimal speed for real-time local inference with zero latency over loopback. Fully isolated from cloud telemetry.
                      </p>

                      {localTestResult && (
                        <div
                          className={`p-3 rounded-lg border text-xs flex items-center justify-between gap-3 ${localTestResult.tokens_per_sec !== undefined && localTestResult.tokens_per_sec < 15
                            ? "bg-warning/10 text-warning border-warning/20"
                            : "bg-success/10 text-success border-success/20"
                            }`}
                        >
                          <div className="flex items-center gap-2">
                            <Gauge className="w-4 h-4 shrink-0" />
                            <span>
                              {localTestResult.tokens_per_sec !== undefined && localTestResult.tokens_per_sec < 15
                                ? "Noticeable voice delay, smooth for text RAG"
                                : "Fast real-time responsiveness"}
                            </span>
                          </div>
                          {localTestResult.tokens_per_sec !== undefined && (
                            <span className="font-mono font-bold">
                              {localTestResult.tokens_per_sec.toFixed(1)} t/s ({Math.round(localTestResult.latency_ms || 0)}ms)
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold uppercase tracking-wider text-content-secondary">
                          Curated Hardware Presets
                        </span>
                        {showManageModels && (
                          <button
                            type="button"
                            onClick={() => setShowManageModels(false)}
                            className="text-xs text-accent hover:underline font-medium"
                          >
                            Done Managing
                          </button>
                        )}
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {catalogPresets.map((preset) => {
                          const ramVal = hardwareInfo.total_ram_gb || hardwareInfo.ram_detected_gb || 16;
                          const isRecommended =
                            hardwareInfo.recommended_preset === preset.id ||
                            hardwareInfo.recommended_preset_id === preset.id ||
                            hardwareInfo.recommended_model === preset.model ||
                            (ramVal < 12 && preset.model === "gemma3:1b") ||
                            (ramVal >= 12 && ramVal < 20 && preset.model === "qwen3.5:4b") ||
                            (ramVal >= 20 && preset.model === "qwen3:8b");

                          const isInstalled = installedLocalModels.includes(preset.model);
                          const isActive = activeLocalModel === preset.model;

                          return (
                            <div
                              key={preset.id}
                              className={`p-4 rounded-xl border flex flex-col justify-between transition-all relative ${isActive
                                ? "bg-accent/5 border-accent shadow-subtle ring-1 ring-accent"
                                : "bg-canvas border-border hover:border-accent/40"
                                }`}
                            >
                              <div>
                                <div className="flex items-center justify-between gap-1 mb-1">
                                  <span className="text-xs font-bold text-content-primary">
                                    {preset.name}
                                  </span>
                                  {isRecommended && (
                                    <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-accent text-white font-bold uppercase tracking-wider">
                                      Recommended
                                    </span>
                                  )}
                                </div>

                                <div className="flex items-center gap-2 text-[10px] text-content-muted font-mono mb-2">
                                  <span className="text-accent font-semibold">{preset.model}</span>
                                  <span>•</span>
                                  <span>{preset.size}</span>
                                  <span>•</span>
                                  <span>Min {preset.min_ram_gb || preset.min_ram || "8 GB"} RAM</span>
                                </div>

                                <p className="text-[11px] text-content-muted leading-relaxed">
                                  {preset.description}
                                </p>
                              </div>

                              <div className="mt-4 pt-3 border-t border-border flex items-center justify-between gap-2">
                                {isInstalled ? (
                                  isActive ? (
                                    <span className="text-xs font-semibold text-success flex items-center gap-1">
                                      <CheckCircle2 className="w-3.5 h-3.5" />
                                      Active Model
                                    </span>
                                  ) : (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setFormSettings((prev) => ({
                                          ...prev,
                                          LOCAL_LLM_MODEL: preset.model,
                                          LLM_CHAT_MODEL: preset.model,
                                          FAST_LLM_MODEL: preset.model,
                                          OFFLINE_EMBED_MODEL: preset.embedding_model || prev["OFFLINE_EMBED_MODEL"],
                                        }));
                                        setShowManageModels(false);
                                      }}
                                      className="px-3 py-1.5 rounded-lg bg-surface border border-border text-xs font-semibold text-content-primary hover:bg-surface-hover transition-colors"
                                    >
                                      Activate Model
                                    </button>
                                  )
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => handlePullModel(preset.model, preset.embedding_model)}
                                    disabled={isPulling}
                                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent text-white text-xs font-semibold hover:bg-accent-hover transition-colors disabled:opacity-50"
                                  >
                                    <Download className="w-3 h-3" />
                                    <span>Install & Activate</span>
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Streaming SSE Progress Bar */}
                  {isPulling && (
                    <div className="p-4 rounded-xl bg-accent/5 border border-accent/20 space-y-3 animate-in fade-in duration-150">
                      <div className="flex items-center justify-between text-xs">
                        <div className="flex items-center gap-2">
                          <RefreshCw className="w-4 h-4 animate-spin text-accent" />
                          <span className="font-semibold text-content-primary">{pullProgress.step}</span>
                        </div>
                        <span className="font-mono text-accent font-bold">
                          {Math.round(pullProgress.percent)}%
                        </span>
                      </div>

                      <div className="w-full bg-surface border border-border rounded-full h-2 overflow-hidden">
                        <div
                          className="bg-accent h-full transition-all duration-300 rounded-full"
                          style={{ width: `${Math.min(100, Math.max(0, pullProgress.percent))}%` }}
                        />
                      </div>

                      <div className="flex items-center justify-between text-[11px] text-content-muted font-mono">
                        <span>Pulls chat model & qwen3-embedding:0.6b</span>
                        {pullProgress.totalBytes > 0 && (
                          <span>
                            {(pullProgress.downloadedBytes / (1024 * 1024 * 1024)).toFixed(2)} GB /{" "}
                            {(pullProgress.totalBytes / (1024 * 1024 * 1024)).toFixed(2)} GB
                          </span>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* ADVANCED MODE */}
          {localMode === "advanced" && (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                  Quick Server Presets
                </label>
                <div className="flex flex-wrap items-center gap-2">
                  {SERVER_PRESET_PILLS.map((pill) => (
                    <button
                      key={pill.label}
                      type="button"
                      onClick={() => {
                        setFormSettings((prev) => ({
                          ...prev,
                          LOCAL_LLM_URL: pill.url,
                          LOCAL_CHAT_RUNTIME: pill.runtime,
                        }));
                      }}
                      className="px-3 py-1.5 rounded-lg bg-canvas border border-border hover:bg-surface-hover text-xs font-mono text-content-primary transition-colors"
                    >
                      {pill.label}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={handleAutoDetectServer}
                    disabled={isDetecting}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent/10 border border-accent/20 text-xs font-semibold text-accent hover:bg-accent/20 transition-colors"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isDetecting ? "animate-spin" : ""}`} />
                    <span>Auto-Detect Local Server</span>
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
                <div className="space-y-1.5">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                    Local Base URL (LOCAL_LLM_URL)
                  </label>
                  <input
                    type="text"
                    value={formSettings["LOCAL_LLM_URL"] || ""}
                    onChange={(e) =>
                      setFormSettings((prev) => ({ ...prev, LOCAL_LLM_URL: e.target.value }))
                    }
                    placeholder="http://127.0.0.1:11434"
                    className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent"
                  />
                  <p className="text-[11px] text-content-muted">
                    Supports Ollama, LM Studio (/v1), llama.cpp-server, and vLLM.
                  </p>
                </div>

                <SecretKeyField
                  label="Local API Key (Optional on localhost)"
                  name="LOCAL_LLM_API_KEY"
                  value={formSettings["LOCAL_LLM_API_KEY"] || ""}
                  onChange={(val) => setFormSettings((prev) => ({ ...prev, LOCAL_LLM_API_KEY: val }))}
                  placeholder="Optional authorization token..."
                  isConfigured={Boolean(formSettings["LOCAL_LLM_API_KEY"])}
                  description="Stored securely in vault. Only required if your custom server enforces bearer tokens."
                />
              </div>

              <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-border">
                <button
                  type="button"
                  onClick={handleTestLocalConnection}
                  disabled={isTestingLocal}
                  className="flex items-center gap-2 px-4 py-2 rounded-lg bg-surface-hover hover:bg-border text-xs font-semibold text-content-primary border border-border transition-colors"
                >
                  <Gauge className="w-3.5 h-3.5 text-accent" />
                  <span>{isTestingLocal ? "Testing..." : "Test Local Connection & Speed"}</span>
                </button>

                {localTestResult && (
                  <div
                    className={`flex items-center gap-2 text-xs px-3 py-1.5 rounded-lg border ${localTestResult.success
                      ? localTestResult.tokens_per_sec !== undefined && localTestResult.tokens_per_sec < 15
                        ? "bg-warning/10 text-warning border-warning/20"
                        : "bg-success/10 text-success border-success/20"
                      : "bg-error/10 text-error border-error/20"
                      }`}
                  >
                    {localTestResult.success ? (
                      <CheckCircle2 className="w-4 h-4 shrink-0" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                    )}
                    <span>
                      {localTestResult.tokens_per_sec !== undefined && localTestResult.tokens_per_sec < 15
                        ? "Noticeable voice delay, smooth for text RAG"
                        : localTestResult.message}
                    </span>
                    {localTestResult.tokens_per_sec !== undefined && (
                      <span className="font-mono font-bold ml-1">
                        ({localTestResult.tokens_per_sec.toFixed(1)} t/s, {Math.round(localTestResult.latency_ms || 0)}ms)
                      </span>
                    )}
                  </div>
                )}
              </div>

              {/* Model Compatibility Guide */}
              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => setShowCompatGuide(!showCompatGuide)}
                  className="text-xs text-accent hover:underline flex items-center gap-1 font-semibold"
                >
                  <HelpCircle className="w-3.5 h-3.5" />
                  <span>Model Compatibility Guide & Warnings</span>
                </button>

                {showCompatGuide && (
                  <div className="mt-3 p-4 rounded-xl bg-canvas border border-border space-y-3 text-xs leading-relaxed">
                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Raw Base Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Base/foundation models lacking chat tuning (e.g. raw <code className="text-accent font-mono">llama-3-8b</code>) will not follow conversational instructions and produce raw prompt continuations. Always choose Instruct/Chat models (e.g. <code className="text-accent font-mono">qwen3.5:4b</code>, <code className="text-accent font-mono">gemma3:1b</code>).
                        </p>
                      </div>
                    </div>

                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Speculator Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Draft speculator models cannot generate responses independently and will crash when targeted directly for chat completions.
                        </p>
                      </div>
                    </div>

                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Oversized MoE Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Mixture-of-Experts models exceeding system RAM/VRAM will swap heavily to disk pagefiles, causing extreme stutter (&lt;5 tokens/sec) that breaks real-time speech.
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      ) : (
        /* Cloud Credentials Section */
        <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
                <span className="text-xs font-bold">2</span>
              </div>
              <div>
                <h2 className="text-sm font-semibold text-content-primary">
                  {currentProviderMeta.name} API Configuration
                </h2>
                <p className="text-xs text-content-muted">
                  Enter your secure API credentials and verify network connectivity.
                </p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
            <SecretKeyField
              label={`${currentProviderMeta.name} API Key`}
              name={currentProviderMeta.keyEnv}
              value={formSettings[currentProviderMeta.keyEnv] || ""}
              onChange={(val) => {
                setFormSettings((prev) => ({
                  ...prev,
                  [currentProviderMeta.keyEnv]: val,
                }));
                setTestResult(null);
              }}
              placeholder={`Enter ${currentProviderMeta.name} API Key...`}
              isConfigured={isKeyConfigured}
              description="Stored securely through backend write-only vault. Never exposed in plaintext."
            />

            {currentProviderMeta.baseUrlEnv ? (
              <div className="space-y-1.5">
                <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                  Custom Base URL (Optional)
                </label>
                <input
                  type="text"
                  value={formSettings[currentProviderMeta.baseUrlEnv] || ""}
                  onChange={(e) =>
                    setFormSettings((prev) => ({
                      ...prev,
                      [currentProviderMeta.baseUrlEnv!]: e.target.value,
                    }))
                  }
                  placeholder={currentProviderMeta.defaultBaseUrl}
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent"
                />
                <p className="text-[11px] text-content-muted">
                  Default: {currentProviderMeta.defaultBaseUrl}
                </p>
              </div>
            ) : (
              <div className="p-3.5 rounded-xl bg-canvas border border-border text-xs text-content-muted flex items-center gap-3">
                <ShieldCheck className="w-5 h-5 text-accent shrink-0" />
                <span>
                  Direct Google Vertex / AI Studio integration utilizes high-speed native protocol routing.
                </span>
              </div>
            )}
          </div>

          <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-border mt-4">
            <button
              type="button"
              onClick={handleTestConnection}
              disabled={testingConnection || (!activeApiKey && !isKeyConfigured)}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-surface-hover hover:bg-border text-xs font-semibold text-content-primary border border-border transition-colors disabled:opacity-50"
            >
              {testingConnection ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Validating Credentials...</span>
                </>
              ) : (
                <>
                  <Key className="w-3.5 h-3.5 text-accent" />
                  <span>Test {currentProviderMeta.name} Connection</span>
                </>
              )}
            </button>

            {testResult && (
              <div
                className={`flex items-center gap-2 text-xs px-3 py-1.5 rounded-lg border ${testResult.success
                  ? "bg-success/10 text-success border-success/20"
                  : "bg-error/10 text-error border-error/20"
                  }`}
              >
                {testResult.success ? (
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                )}
                <span>{testResult.message}</span>
                {testResult.latency_ms !== undefined && (
                  <span className="font-mono text-[10px] ml-1 opacity-80">
                    ({Math.round(testResult.latency_ms)}ms)
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SECTION 3: LLM MODEL SELECTION */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div
          onClick={() => toggleSection("llm")}
          className="flex items-center justify-between cursor-pointer select-none"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
              <span className="text-xs font-bold">3</span>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-content-primary">
                  LLM Model Selection
                </h2>
                {loadingLlm && <RefreshCw className="w-3 h-3 animate-spin text-accent" />}
              </div>
              <p className="text-xs text-content-muted">
                {selectedProvider === "local"
                  ? "Local model runtime parameters, thinking suppression, and offline vector index settings."
                  : `Dynamically fetched text and RAG reasoning models for ${currentProviderMeta.name}.`}
              </p>
            </div>
          </div>
          {sectionsOpen.llm ? (
            <ChevronUp className="w-4 h-4 text-content-muted" />
          ) : (
            <ChevronDown className="w-4 h-4 text-content-muted" />
          )}
        </div>

        {sectionsOpen.llm && (
          <div className="space-y-5 pt-2">
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                Primary Text Generation Model
              </label>

              {selectedProvider === "local" ? (
                <select
                  value={activeLocalModel}
                  onChange={(e) => {
                    const val = e.target.value;
                    setFormSettings((prev) => ({
                      ...prev,
                      LOCAL_LLM_MODEL: val,
                      LLM_CHAT_MODEL: val,
                      FAST_LLM_MODEL: val,
                    }));
                  }}
                  className="w-full px-3 py-2.5 bg-surface border border-border rounded-lg text-sm text-content-primary font-mono focus:border-accent transition-colors"
                >
                  {Array.from(
                    new Set([
                      ...installedLocalModels,
                      ...catalogPresets.map((p) => p.model),
                      activeLocalModel,
                    ])
                  ).map((m) => (
                    <option key={m} value={m}>
                      {m} {installedLocalModels.includes(m) ? "• (Installed)" : "• (Preset)"}
                    </option>
                  ))}
                </select>
              ) : llmModels.length > 0 ? (
                <select
                  value={formSettings["LLM_CHAT_MODEL"] || (llmModels[0]?.id || "")}
                  onChange={(e) =>
                    setFormSettings((prev) => ({
                      ...prev,
                      LLM_CHAT_MODEL: e.target.value,
                      FAST_LLM_MODEL: e.target.value,
                    }))
                  }
                  className="w-full px-3 py-2.5 bg-surface border border-border rounded-lg text-sm text-content-primary font-mono focus:border-accent transition-colors"
                >
                  {llmModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name || m.id} {m.context_window ? `(${m.context_window.toLocaleString()} ctx)` : ""} {m.recommended_tier ? `• [${m.recommended_tier}]` : ""}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={formSettings["LLM_CHAT_MODEL"] || ""}
                  onChange={(e) =>
                    setFormSettings((prev) => ({
                      ...prev,
                      LLM_CHAT_MODEL: e.target.value,
                      FAST_LLM_MODEL: e.target.value,
                    }))
                  }
                  placeholder="e.g. gemini-3.1-flash-lite or gpt-4o-mini"
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent"
                />
              )}
            </div>

            {/* LOCAL VOICE SAFETY GUARDRAILS */}
            {selectedProvider === "local" && (
              <div className="p-4 rounded-xl bg-canvas border border-border space-y-4">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-content-primary">
                  <ShieldCheck className="w-4 h-4 text-accent" />
                  <span>Local Voice Safety Guardrails</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <label className="flex items-start justify-between gap-3 p-3 rounded-lg bg-surface border border-border cursor-pointer select-none">
                    <div>
                      <span className="text-xs font-semibold text-content-primary block">
                        Disable Thinking Tokens
                      </span>
                      <span className="text-[11px] text-content-muted leading-relaxed block mt-0.5">
                        Passes <code className="text-accent font-mono">think: false</code> to suppress long internal monologues from streaming into speech.
                      </span>
                    </div>
                    <input
                      type="checkbox"
                      checked={formSettings["LOCAL_DISABLE_THINKING"] !== "false"}
                      onChange={(e) =>
                        setFormSettings((prev) => ({
                          ...prev,
                          LOCAL_DISABLE_THINKING: e.target.checked ? "true" : "false",
                        }))
                      }
                      className="mt-1 w-4 h-4 text-accent rounded border-border focus:ring-accent"
                    />
                  </label>

                  <label className="flex items-start justify-between gap-3 p-3 rounded-lg bg-surface border border-border cursor-pointer select-none">
                    <div>
                      <span className="text-xs font-semibold text-content-primary block">
                        Strip &lt;think&gt; Stream Tags
                      </span>
                      <span className="text-[11px] text-content-muted leading-relaxed block mt-0.5">
                        Regex-filters any leaked <code className="text-accent font-mono">&lt;think&gt;...&lt;/think&gt;</code> tokens before sending audio packets to TTS.
                      </span>
                    </div>
                    <input
                      type="checkbox"
                      checked={formSettings["LOCAL_SCRUB_THINK_TAGS"] !== "false"}
                      onChange={(e) =>
                        setFormSettings((prev) => ({
                          ...prev,
                          LOCAL_SCRUB_THINK_TAGS: e.target.checked ? "true" : "false",
                        }))
                      }
                      className="mt-1 w-4 h-4 text-accent rounded border-border focus:ring-accent"
                    />
                  </label>

                  <div className="space-y-1.5 p-3 rounded-lg bg-surface border border-border">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      Max Output Tokens (Voice Brevity)
                    </label>
                    <input
                      type="number"
                      min={50}
                      max={4096}
                      step={50}
                      value={formSettings["LOCAL_MAX_TOKENS"] || "200"}
                      onChange={(e) =>
                        setFormSettings((prev) => ({ ...prev, LOCAL_MAX_TOKENS: e.target.value }))
                      }
                      className="w-full px-3 py-1.5 bg-canvas border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                    />
                    <p className="text-[10px] text-content-muted">
                      Default 200 tokens. Enforces concise 1-2 sentence conversational voice replies.
                    </p>
                  </div>

                  <div className="space-y-1.5 p-3 rounded-lg bg-surface border border-border">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      Context Window (num_ctx)
                    </label>
                    <input
                      type="number"
                      min={2048}
                      max={131072}
                      step={1024}
                      value={formSettings["LOCAL_NUM_CTX"] || "4096"}
                      onChange={(e) =>
                        setFormSettings((prev) => ({ ...prev, LOCAL_NUM_CTX: e.target.value }))
                      }
                      className="w-full px-3 py-1.5 bg-canvas border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                    />
                    <p className="text-[10px] text-content-muted">
                      Context buffer allocated in engine VRAM/RAM (default 4096).
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* COLLAPSIBLE LOCAL OFFLINE RAG SETTINGS */}
            {selectedProvider === "local" && (
              <div className="p-4 rounded-xl bg-canvas border border-border space-y-4">
                <div
                  onClick={() => setOfflineRagOpen(!offlineRagOpen)}
                  className="flex items-center justify-between cursor-pointer select-none"
                >
                  <div className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-accent" />
                    <span className="text-xs font-bold uppercase tracking-wider text-content-primary">
                      Local Offline RAG Settings (Qdrant + FastEmbed + Cross-Encoder)
                    </span>
                  </div>
                  {offlineRagOpen ? (
                    <ChevronUp className="w-4 h-4 text-content-muted" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-content-muted" />
                  )}
                </div>

                {offlineRagOpen && (
                  <div className="space-y-4 pt-1 border-t border-border mt-2">
                    <div className="space-y-1.5">
                      <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                        Embedding Model (OFFLINE_EMBED_MODEL)
                      </label>
                      <select
                        value={formSettings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b"}
                        onChange={(e) =>
                          setFormSettings((prev) => ({
                            ...prev,
                            OFFLINE_EMBED_MODEL: e.target.value,
                          }))
                        }
                        className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                      >
                        {OFFLINE_EMBED_PRESETS.map((emb) => (
                          <option key={emb.id} value={emb.id}>
                            {emb.name}
                          </option>
                        ))}
                      </select>

                      <div className="p-2.5 rounded-lg bg-warning/10 border border-warning/20 text-[11px] text-warning flex items-start gap-2">
                        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                        <span>
                          Notice: Changing embedding model creates a separate Qdrant index and requires re-indexing local documents.
                        </span>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="space-y-2 p-3 rounded-lg bg-surface border border-border">
                        <label className="flex items-center justify-between cursor-pointer select-none">
                          <span className="text-xs font-semibold text-content-primary">
                            Cross-Encoder Reranking
                          </span>
                          <input
                            type="checkbox"
                            checked={formSettings["OFFLINE_RERANK_ENABLED"] !== "false"}
                            onChange={(e) =>
                              setFormSettings((prev) => ({
                                ...prev,
                                OFFLINE_RERANK_ENABLED: e.target.checked ? "true" : "false",
                              }))
                            }
                            className="w-4 h-4 text-accent rounded border-border focus:ring-accent"
                          />
                        </label>
                        <p className="text-[11px] text-content-muted">
                          Second-stage semantic cross-attention over top-K retrieved chunks.
                        </p>

                        {formSettings["OFFLINE_RERANK_ENABLED"] !== "false" && (
                          <select
                            value={formSettings["OFFLINE_RERANK_MODEL"] || "BAAI/bge-reranker-v2-m3"}
                            onChange={(e) =>
                              setFormSettings((prev) => ({
                                ...prev,
                                OFFLINE_RERANK_MODEL: e.target.value,
                              }))
                            }
                            className="w-full px-2.5 py-1.5 mt-2 bg-canvas border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                          >
                            {RERANKER_MODELS.map((rm) => (
                              <option key={rm.id} value={rm.id}>
                                {rm.name}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>

                      <div className="space-y-2 p-3 rounded-lg bg-surface border border-border">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-content-primary">
                            Score Threshold (OFFLINE_RERANK_THRESHOLD)
                          </span>
                          <span className="text-xs font-mono font-bold text-accent">
                            {parseFloat(formSettings["OFFLINE_RERANK_THRESHOLD"] || "0.35").toFixed(2)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min="0.10"
                          max="0.80"
                          step="0.05"
                          value={formSettings["OFFLINE_RERANK_THRESHOLD"] || "0.35"}
                          onChange={(e) =>
                            setFormSettings((prev) => ({
                              ...prev,
                              OFFLINE_RERANK_THRESHOLD: e.target.value,
                            }))
                          }
                          className="w-full accent-accent cursor-pointer"
                        />
                        <p className="text-[11px] text-content-muted">
                          Chunks scoring below this threshold are discarded to prevent hallucinated speech grounding.
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* SECTION 4: UNIFIED VOICE ENGINE ARCHITECTURE (INDEPENDENT OF TEXT LLM PROVIDER) */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-5">
        <div
          onClick={() => toggleSection("voiceEngine")}
          className="flex items-center justify-between cursor-pointer select-none"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
              <span className="text-xs font-bold">4</span>
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-semibold text-content-primary">
                  Voice Engine Architecture
                </h2>
                <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-accent/10 text-accent border border-accent/20">
                  Independent of Text LLM Provider
                </span>
                {(loadingTts || loadingVoices) && <RefreshCw className="w-3 h-3 animate-spin text-accent" />}
              </div>
              <p className="text-xs text-content-muted">
                Pair any Text/RAG LLM provider above with Standard Modular TTS, Gemini Multimodal Live, or OpenAI Realtime Live.
              </p>
            </div>
          </div>
          {sectionsOpen.voiceEngine ? (
            <ChevronUp className="w-4 h-4 text-content-muted" />
          ) : (
            <ChevronDown className="w-4 h-4 text-content-muted" />
          )}
        </div>

        {sectionsOpen.voiceEngine && (
          <div className="space-y-5 pt-2">
            {/* 3-Card Voice Engine Selector */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {/* Card 1: Standard Modular TTS */}
              <button
                type="button"
                onClick={() => {
                  setFormSettings((prev) => ({
                    ...prev,
                    VOICE_ENGINE_MODE: "modular_tts",
                    VOICE_MODE: "standard",
                    GEMINI_LIVE_ENABLED: "false",
                    ...(prev["TTS_MODEL"]?.includes("live") ? { TTS_MODEL: "gemini-3.8-flash-lite-tts" } : {}),
                  }));
                  setLiveTestResult(null);
                }}
                className={`p-4 rounded-xl border text-left transition-all flex flex-col justify-between gap-2 ${
                  isModularTtsMode
                    ? "border-accent bg-accent/10 ring-2 ring-accent/30 shadow-subtle"
                    : "border-border bg-canvas hover:bg-surface-hover text-content-secondary"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Volume2 className="w-4 h-4 text-accent shrink-0" />
                      <span className="text-xs font-bold text-content-primary">
                        Standard Modular TTS
                      </span>
                    </div>
                    {isModularTtsMode && (
                      <span className="px-2 py-0.5 text-[9px] font-bold rounded-full bg-accent text-white uppercase tracking-wider shrink-0">
                        Active
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-content-muted leading-relaxed">
                    STT &rarr; RAG/LLM &rarr; TTS pipeline with multilingual EN/HI/AR voice mapping and document citations.
                  </p>
                </div>
                <span className="text-[10px] font-mono text-accent">
                  {isVoiceDisabled ? "Text-Only (Voice Disabled)" : `Provider: ${effectiveVoiceProvider}`}
                </span>
              </button>

              {/* Card 2: Gemini Multimodal Live */}
              <button
                type="button"
                onClick={() => {
                  setFormSettings((prev) => ({
                    ...prev,
                    VOICE_ENGINE_MODE: "gemini_live",
                    VOICE_MODE: "gemini_live",
                    GEMINI_LIVE_ENABLED: "true",
                  }));
                  setLiveTestResult(null);
                }}
                className={`p-4 rounded-xl border text-left transition-all flex flex-col justify-between gap-2 ${
                  isGeminiLiveMode
                    ? "border-indigo-500 bg-indigo-500/10 ring-2 ring-indigo-500/30 shadow-subtle"
                    : "border-border bg-canvas hover:bg-surface-hover text-content-secondary"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Radio className={`w-4 h-4 text-indigo-500 shrink-0 ${isGeminiLiveMode ? "animate-pulse" : ""}`} />
                      <span className="text-xs font-bold text-content-primary">
                        Gemini Multimodal Live
                      </span>
                    </div>
                    {isGeminiLiveMode && (
                      <span className="px-2 py-0.5 text-[9px] font-bold rounded-full bg-indigo-500 text-white uppercase tracking-wider shrink-0">
                        Active
                      </span>
                    )}
                  </div>
                  <div>
                    <span className={`inline-block text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                      geminiKeyConfigured
                        ? "bg-success/10 text-success border-success/20"
                        : "bg-warning/10 text-warning border-warning/20"
                    }`}>
                      {geminiKeyConfigured ? "Key Configured" : "Gemini Key Required"}
                    </span>
                  </div>
                  <p className="text-[11px] text-content-muted leading-relaxed">
                    Google bidi WebSocket speech-to-speech with native RAG tool calling &amp; optional extended thinking.
                  </p>
                </div>
                <span className="text-[10px] font-mono text-indigo-500">
                  {formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live"}
                </span>
              </button>

              {/* Card 3: OpenAI Realtime Live */}
              <button
                type="button"
                onClick={() => {
                  setFormSettings((prev) => ({
                    ...prev,
                    VOICE_ENGINE_MODE: "openai_realtime",
                    VOICE_MODE: "standard",
                    GEMINI_LIVE_ENABLED: "false",
                  }));
                  setLiveTestResult(null);
                }}
                className={`p-4 rounded-xl border text-left transition-all flex flex-col justify-between gap-2 ${
                  isOpenAIRealtimeMode
                    ? "border-emerald-500 bg-emerald-500/10 ring-2 ring-emerald-500/30 shadow-subtle"
                    : "border-border bg-canvas hover:bg-surface-hover text-content-secondary"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Zap className={`w-4 h-4 text-emerald-500 shrink-0 ${isOpenAIRealtimeMode ? "animate-pulse" : ""}`} />
                      <span className="text-xs font-bold text-content-primary">
                        OpenAI Realtime Live
                      </span>
                    </div>
                    {isOpenAIRealtimeMode && (
                      <span className="px-2 py-0.5 text-[9px] font-bold rounded-full bg-emerald-500 text-white uppercase tracking-wider shrink-0">
                        Active
                      </span>
                    )}
                  </div>
                  <div>
                    <span className={`inline-block text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                      openaiKeyConfigured
                        ? "bg-success/10 text-success border-success/20"
                        : "bg-warning/10 text-warning border-warning/20"
                    }`}>
                      {openaiKeyConfigured ? "Key Configured" : "OpenAI Key Required"}
                    </span>
                  </div>
                  <p className="text-[11px] text-content-muted leading-relaxed">
                    OpenAI GA Realtime WebSocket (gpt-realtime-2.1) with Semantic VAD &amp; Qdrant KB tool grounding.
                  </p>
                </div>
                <span className="text-[10px] font-mono text-emerald-500">
                  {formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini"}
                </span>
              </button>
            </div>

            {/* ACTIVE ENGINE CONFIGURATION PANEL */}
            {isModularTtsMode && (
              <div className="p-5 rounded-xl bg-canvas border border-border space-y-5">
                <div className="space-y-2">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                    Modular Voice Synthesis Provider
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
                    <button
                      type="button"
                      onClick={() => {
                        setFormSettings((prev) => ({
                          ...prev,
                          VOICE_PROVIDER: "disabled",
                          TTS_PROVIDER: "disabled",
                          STT_PROVIDER: "disabled",
                        }));
                      }}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        isVoiceDisabled
                          ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                          : "border-border bg-surface hover:bg-surface-hover text-content-primary"
                      }`}
                    >
                      <div className="flex items-center gap-1.5 text-xs font-bold">
                        <VolumeX className="w-3.5 h-3.5 text-accent" />
                        <span>Disabled</span>
                      </div>
                      <div className="text-[10px] text-content-muted mt-0.5">
                        Text-only RAG mode
                      </div>
                    </button>

                    {[
                      { id: "gemini", title: "Google Gemini", sub: "Flash Lite TTS", defModel: "gemini-3.8-flash-lite-tts" },
                      { id: "openai", title: "OpenAI TTS", sub: "TTS-1 / HD", defModel: "tts-1" },
                      { id: "openrouter", title: "OpenRouter", sub: "ElevenLabs & Audio", defModel: "elevenlabs/eleven-v4-turbo" },
                      { id: "cheaperinference", title: "CheaperInference", sub: "Buffered Audio", defModel: "gemini-3.8-flash-lite-tts" },
                    ].map((vp) => (
                      <button
                        key={vp.id}
                        type="button"
                        onClick={async () => {
                          setFormSettings((prev) => ({
                            ...prev,
                            VOICE_PROVIDER: vp.id,
                            TTS_PROVIDER: vp.id,
                            STT_PROVIDER: vp.id,
                            TTS_MODEL: vp.defModel,
                          }));
                          const fetched = await fetchTtsModels(vp.id, vp.defModel);
                          const chosenM = fetched?.[0]?.id || vp.defModel;
                          await fetchVoices(vp.id, chosenM);
                        }}
                        className={`p-3 rounded-xl border text-left transition-all ${
                          effectiveVoiceProvider === vp.id
                            ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                            : "border-border bg-surface hover:bg-surface-hover text-content-primary"
                        }`}
                      >
                        <div className="text-xs font-bold">{vp.title}</div>
                        <div className="text-[10px] text-content-muted mt-0.5">{vp.sub}</div>
                      </button>
                    ))}
                  </div>
                </div>

                {isVoiceDisabled ? (
                  <div className="p-4 rounded-xl bg-accent/5 border border-accent/20 flex items-start gap-3">
                    <VolumeX className="w-5 h-5 text-accent shrink-0 mt-0.5" />
                    <div className="text-xs text-content-secondary leading-relaxed">
                      <span className="font-semibold text-content-primary block">
                        Voice disabled — running text-only RAG
                      </span>
                      Text chat and RAG retrieval operate normally without synthesizing speech audio.
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="space-y-1.5">
                      <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                        Active Text-to-Speech Model
                      </label>
                      {ttsModels.length > 0 ? (
                        <select
                          value={formSettings["TTS_MODEL"] || (ttsModels[0]?.id || "")}
                          onChange={(e) => {
                            const newModel = e.target.value;
                            setFormSettings((prev) => ({
                              ...prev,
                              TTS_MODEL: newModel,
                            }));
                            fetchVoices(effectiveVoiceProvider, newModel);
                          }}
                          className="w-full px-3 py-2.5 bg-surface border border-border rounded-lg text-sm text-content-primary font-mono focus:border-accent transition-colors"
                        >
                          {ttsModels.map((m) => {
                            const desc =
                              m.description && m.description !== m.name && m.description !== m.id
                                ? ` • ${m.description}`
                                : "";
                            return (
                              <option key={m.id} value={m.id}>
                                {m.name || m.id}
                                {desc}
                              </option>
                            );
                          })}
                        </select>
                      ) : (
                        <input
                          type="text"
                          value={formSettings["TTS_MODEL"] || ""}
                          onChange={(e) =>
                            setFormSettings((prev) => ({
                              ...prev,
                              TTS_MODEL: e.target.value,
                            }))
                          }
                          placeholder="e.g. gemini-3.8-flash-lite-tts or tts-1"
                          className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent"
                        />
                      )}
                    </div>

                    {/* 3-Language Voice Personas & Audio Preview */}
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      {/* EN */}
                      <div className="p-4 rounded-xl bg-surface border border-border space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-content-primary flex items-center gap-1.5">
                            <Globe2 className="w-3.5 h-3.5 text-accent" />
                            <span>English (EN)</span>
                          </span>
                        </div>
                        <select
                          value={formSettings["TTS_VOICE_EN"] || (voices[0]?.id || "Kore")}
                          onChange={(e) => {
                            const val = e.target.value;
                            setFormSettings((prev) => ({
                              ...prev,
                              TTS_VOICE_EN: val,
                              TTS_VOICE: val,
                              ...(effectiveVoiceProvider === "gemini" ? { GEMINI_TTS_VOICE_EN: val } : {}),
                            }));
                          }}
                          className="w-full px-2.5 py-2 bg-canvas border border-border rounded-lg text-xs font-medium text-content-primary focus:border-accent"
                        >
                          {voices.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name} {v.gender ? `(${v.gender})` : ""}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={() => handlePreviewVoice(formSettings["TTS_VOICE_EN"] || voices[0]?.id || "Kore")}
                          className="w-full flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-canvas border border-border hover:bg-surface-hover text-xs font-medium text-content-secondary transition-colors"
                        >
                          {previewingVoice === (formSettings["TTS_VOICE_EN"] || voices[0]?.id || "Kore") ? (
                            <>
                              <Square className="w-3.5 h-3.5 text-error fill-error" />
                              <span>Stop Sample</span>
                            </>
                          ) : (
                            <>
                              <Play className="w-3.5 h-3.5 text-accent" />
                              <span>Preview EN Voice</span>
                            </>
                          )}
                        </button>
                      </div>

                      {/* HI */}
                      <div className="p-4 rounded-xl bg-surface border border-border space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-content-primary flex items-center gap-1.5">
                            <Globe2 className="w-3.5 h-3.5 text-accent" />
                            <span>Hindi / Hinglish (HI)</span>
                          </span>
                        </div>
                        <select
                          value={formSettings["TTS_VOICE_HI"] || (voices[0]?.id || "Puck")}
                          onChange={(e) => {
                            const val = e.target.value;
                            setFormSettings((prev) => ({
                              ...prev,
                              TTS_VOICE_HI: val,
                              ...(effectiveVoiceProvider === "gemini" ? { GEMINI_TTS_VOICE_HI: val } : {}),
                            }));
                          }}
                          className="w-full px-2.5 py-2 bg-canvas border border-border rounded-lg text-xs font-medium text-content-primary focus:border-accent"
                        >
                          {voices.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name} {v.gender ? `(${v.gender})` : ""}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={() => handlePreviewVoice(formSettings["TTS_VOICE_HI"] || voices[0]?.id || "Puck")}
                          className="w-full flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-canvas border border-border hover:bg-surface-hover text-xs font-medium text-content-secondary transition-colors"
                        >
                          {previewingVoice === (formSettings["TTS_VOICE_HI"] || voices[0]?.id || "Puck") ? (
                            <>
                              <Square className="w-3.5 h-3.5 text-error fill-error" />
                              <span>Stop Sample</span>
                            </>
                          ) : (
                            <>
                              <Play className="w-3.5 h-3.5 text-accent" />
                              <span>Preview HI Voice</span>
                            </>
                          )}
                        </button>
                      </div>

                      {/* AR */}
                      <div className="p-4 rounded-xl bg-surface border border-border space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-content-primary flex items-center gap-1.5">
                            <Globe2 className="w-3.5 h-3.5 text-accent" />
                            <span>Arabic (AR)</span>
                          </span>
                        </div>
                        <select
                          value={formSettings["TTS_VOICE_AR"] || (voices[0]?.id || "Leda")}
                          onChange={(e) => {
                            const val = e.target.value;
                            setFormSettings((prev) => ({
                              ...prev,
                              TTS_VOICE_AR: val,
                              ...(effectiveVoiceProvider === "gemini" ? { GEMINI_TTS_VOICE_AR: val } : {}),
                            }));
                          }}
                          className="w-full px-2.5 py-2 bg-canvas border border-border rounded-lg text-xs font-medium text-content-primary focus:border-accent"
                        >
                          {voices.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name} {v.gender ? `(${v.gender})` : ""}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={() => handlePreviewVoice(formSettings["TTS_VOICE_AR"] || voices[0]?.id || "Leda")}
                          className="w-full flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-canvas border border-border hover:bg-surface-hover text-xs font-medium text-content-secondary transition-colors"
                        >
                          {previewingVoice === (formSettings["TTS_VOICE_AR"] || voices[0]?.id || "Leda") ? (
                            <>
                              <Square className="w-3.5 h-3.5 text-error fill-error" />
                              <span>Stop Sample</span>
                            </>
                          ) : (
                            <>
                              <Play className="w-3.5 h-3.5 text-accent" />
                              <span>Preview AR Voice</span>
                            </>
                          )}
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            {isGeminiLiveMode && (
              <div className="p-5 rounded-xl bg-indigo-500/5 border border-indigo-500/30 space-y-4">
                {!geminiKeyConfigured && (
                  <div className="p-3 rounded-lg bg-warning/10 border border-warning/30 text-xs text-warning flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>
                      Google Gemini API key is required in the Vault to activate Gemini Multimodal Live. Select Google Gemini in Section 1 to save a key.
                    </span>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {[
                    {
                      id: "gemini-3.8-live",
                      badge: "Ultra-Low Latency",
                      badgeCls: "bg-emerald-500/20 text-emerald-500",
                      desc: "Direct voice-to-voice streaming with sub-second response latency. Optimized for fast turn-taking.",
                    },
                    {
                      id: "gemini-3.8-live-extended-thinking",
                      badge: "Extended Reasoning",
                      badgeCls: "bg-indigo-500/20 text-indigo-500",
                      desc: "Performs multi-step internal chain-of-thought reasoning while streaming 24kHz natural speech output.",
                    },
                  ].map((m) => {
                    const active = (formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live") === m.id;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setFormSettings((prev) => ({ ...prev, GEMINI_LIVE_MODEL: m.id }))}
                        className={`p-4 rounded-xl border text-left transition-all ${
                          active
                            ? "border-indigo-500 bg-indigo-500/10 shadow-sm"
                            : "border-border bg-surface hover:border-indigo-500/40"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-bold text-content-primary font-mono">{m.id}</span>
                          <span className={`px-2 py-0.5 text-[9px] font-bold rounded-full ${m.badgeCls}`}>
                            {m.badge}
                          </span>
                        </div>
                        <p className="text-xs text-content-muted leading-relaxed">{m.desc}</p>
                      </button>
                    );
                  })}
                </div>

                {(formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live") === "gemini-3.8-live-extended-thinking" && (
                  <div className="space-y-1.5 p-3.5 rounded-xl bg-surface border border-border">
                    <div className="flex items-center justify-between">
                      <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                        Thinking Budget Level
                      </label>
                      <span className="text-[11px] text-indigo-500 font-medium">
                        {formSettings["GEMINI_LIVE_THINKING_LEVEL"] || "LOW"}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-2 pt-1">
                      {[
                        { id: "LOW", desc: "Fast inline reasoning" },
                        { id: "MEDIUM", desc: "Balanced latency" },
                        { id: "HIGH", desc: "Deep multi-step" },
                      ].map((lvl) => {
                        const active = (formSettings["GEMINI_LIVE_THINKING_LEVEL"] || "LOW") === lvl.id;
                        return (
                          <button
                            key={lvl.id}
                            type="button"
                            onClick={() => setFormSettings((prev) => ({ ...prev, GEMINI_LIVE_THINKING_LEVEL: lvl.id }))}
                            className={`p-2.5 rounded-lg border text-left transition-all ${
                              active
                                ? "border-indigo-500 bg-indigo-500/15 text-indigo-500 font-bold"
                                : "border-border bg-canvas text-content-secondary hover:bg-surface-hover"
                            }`}
                          >
                            <div className="text-xs font-semibold">{lvl.id}</div>
                            <div className="text-[10px] text-content-muted truncate">{lvl.desc}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
                  <div className="space-y-1.5">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      Gemini Live Voice Persona
                    </label>
                    <select
                      value={formSettings["GEMINI_LIVE_VOICE"] || "Charon"}
                      onChange={(e) => setFormSettings((prev) => ({ ...prev, GEMINI_LIVE_VOICE: e.target.value }))}
                      className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-medium text-content-primary focus:border-indigo-500"
                    >
                      {[
                        { id: "Charon", name: "Charon (Authoritative, Grounded)" },
                        { id: "Kore", name: "Kore (Warm, Professional)" },
                        { id: "Puck", name: "Puck (Energetic, Clear)" },
                        { id: "Fenrir", name: "Fenrir (Deep, Resonant)" },
                        { id: "Aoede", name: "Aoede (Narrative, Articulate)" },
                        { id: "Leda", name: "Leda (Calm, Reassuring)" },
                      ].map((v) => (
                        <option key={v.id} value={v.id}>{v.name}</option>
                      ))}
                    </select>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      type="button"
                      onClick={() => handleTestLiveEngine("gemini_live")}
                      disabled={isTestingLive || !geminiKeyConfigured}
                      className="flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-indigo-500 to-purple-600 hover:from-indigo-600 hover:to-purple-700 text-white text-xs font-semibold shadow-sm transition-all disabled:opacity-50"
                    >
                      {isTestingLive ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          <span>Testing Gemini Live...</span>
                        </>
                      ) : (
                        <>
                          <Play className="w-3.5 h-3.5 fill-white" />
                          <span>Test Gemini Live Audio Stream</span>
                        </>
                      )}
                    </button>
                    {liveTestResult?.engine === "gemini_live" && liveTestResult.latency_ms !== undefined && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-indigo-500/10 text-indigo-500 border border-indigo-500/20">
                        {liveTestResult.latency_ms}ms
                      </span>
                    )}
                  </div>
                </div>

                {liveTestResult?.engine === "gemini_live" && (
                  <div
                    className={`text-xs flex items-center gap-1.5 px-3 py-2 rounded-lg ${
                      liveTestResult.success
                        ? "bg-emerald-500/10 text-emerald-500 border border-emerald-500/20"
                        : "bg-destructive/10 text-destructive border border-destructive/20"
                    }`}
                  >
                    {liveTestResult.success ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
                    <span>{liveTestResult.message}</span>
                  </div>
                )}
              </div>
            )}

            {isOpenAIRealtimeMode && (
              <div className="p-5 rounded-xl bg-emerald-500/5 border border-emerald-500/30 space-y-4">
                {!openaiKeyConfigured && (
                  <div className="p-3 rounded-lg bg-warning/10 border border-warning/30 text-xs text-warning flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>
                      OpenAI API key is required in the Vault to activate OpenAI Realtime Live. Select OpenAI in Section 1 to save a key.
                    </span>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {[
                    {
                      id: "gpt-realtime-2.1-mini",
                      badge: "Recommended · Low Cost",
                      badgeCls: "bg-emerald-500/20 text-emerald-500",
                      desc: "Fast, low-cost GA Realtime speech-to-speech ($10/$20 audio, $0.60/$2.40 text per 1M tokens).",
                    },
                    {
                      id: "gpt-realtime-2.1",
                      badge: "Flagship Accuracy",
                      badgeCls: "bg-accent/20 text-accent",
                      desc: "Highest reasoning & acoustic quality ($32/$64 audio, $4/$24 text per 1M tokens).",
                    },
                  ].map((m) => {
                    const active = (formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini") === m.id;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setFormSettings((prev) => ({ ...prev, OPENAI_REALTIME_MODEL: m.id }))}
                        className={`p-4 rounded-xl border text-left transition-all ${
                          active
                            ? "border-emerald-500 bg-emerald-500/10 shadow-sm"
                            : "border-border bg-surface hover:border-emerald-500/40"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-xs font-bold text-content-primary font-mono">{m.id}</span>
                          <span className={`px-2 py-0.5 text-[9px] font-bold rounded-full ${m.badgeCls}`}>
                            {m.badge}
                          </span>
                        </div>
                        <p className="text-xs text-content-muted leading-relaxed">{m.desc}</p>
                      </button>
                    );
                  })}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      OpenAI Realtime Voice
                    </label>
                    <select
                      value={formSettings["OPENAI_REALTIME_VOICE"] || "marin"}
                      onChange={(e) => setFormSettings((prev) => ({ ...prev, OPENAI_REALTIME_VOICE: e.target.value }))}
                      className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-medium text-content-primary focus:border-emerald-500"
                    >
                      {OPENAI_REALTIME_VOICES.map((v) => (
                        <option key={v.id} value={v.id}>{v.name}</option>
                      ))}
                    </select>
                    <p className="text-[11px] text-content-muted">
                      OpenAI locks voice after first audio output; changes apply automatically to new sessions.
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      Turn Detection (VAD Mode)
                    </label>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { id: "semantic_vad", label: "Semantic VAD", desc: "Context-aware turn end" },
                        { id: "server_vad", label: "Server VAD", desc: "Acoustic silence timer" },
                      ].map((vad) => {
                        const active = (formSettings["OPENAI_REALTIME_VAD_MODE"] || "semantic_vad") === vad.id;
                        return (
                          <button
                            key={vad.id}
                            type="button"
                            onClick={() => setFormSettings((prev) => ({ ...prev, OPENAI_REALTIME_VAD_MODE: vad.id }))}
                            className={`p-2 rounded-lg border text-left transition-all ${
                              active
                                ? "border-emerald-500 bg-emerald-500/15 text-emerald-500 font-bold"
                                : "border-border bg-surface text-content-secondary hover:bg-surface-hover"
                            }`}
                          >
                            <div className="text-xs font-semibold">{vad.label}</div>
                            <div className="text-[10px] text-content-muted truncate">{vad.desc}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>

                {(formSettings["OPENAI_REALTIME_VAD_MODE"] || "semantic_vad") === "semantic_vad" && (
                  <div className="space-y-1.5 p-3.5 rounded-xl bg-surface border border-border">
                    <div className="flex items-center justify-between">
                      <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                        Semantic VAD Eagerness
                      </label>
                      <span className="text-[11px] text-emerald-500 font-mono">
                        {formSettings["OPENAI_REALTIME_VAD_EAGERNESS"] || "auto"}
                      </span>
                    </div>
                    <div className="grid grid-cols-4 gap-2 pt-1">
                      {(["auto", "low", "medium", "high"] as const).map((lvl) => {
                        const active = (formSettings["OPENAI_REALTIME_VAD_EAGERNESS"] || "auto") === lvl;
                        return (
                          <button
                            key={lvl}
                            type="button"
                            onClick={() => setFormSettings((prev) => ({ ...prev, OPENAI_REALTIME_VAD_EAGERNESS: lvl }))}
                            className={`py-1.5 px-2 rounded-lg border text-xs capitalize transition-all ${
                              active
                                ? "border-emerald-500 bg-emerald-500/15 text-emerald-500 font-bold"
                                : "border-border bg-canvas text-content-secondary hover:bg-surface-hover"
                            }`}
                          >
                            {lvl}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
                  <div className="space-y-1.5">
                    <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                      Realtime Base URL (Optional)
                    </label>
                    <input
                      type="text"
                      value={formSettings["OPENAI_REALTIME_BASE_URL"] || ""}
                      onChange={(e) => setFormSettings((prev) => ({ ...prev, OPENAI_REALTIME_BASE_URL: e.target.value }))}
                      placeholder="https://api.openai.com/v1"
                      className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-mono text-content-primary focus:border-emerald-500"
                    />
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      type="button"
                      onClick={() => handleTestLiveEngine("openai_realtime")}
                      disabled={isTestingLive || !openaiKeyConfigured}
                      className="flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-all disabled:opacity-50"
                    >
                      {isTestingLive ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          <span>Testing OpenAI Realtime...</span>
                        </>
                      ) : (
                        <>
                          <Play className="w-3.5 h-3.5 fill-white" />
                          <span>Test OpenAI Realtime Stream</span>
                        </>
                      )}
                    </button>
                    {liveTestResult?.engine === "openai_realtime" && liveTestResult.latency_ms !== undefined && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                        {liveTestResult.latency_ms}ms
                      </span>
                    )}
                  </div>
                </div>

                {liveTestResult?.engine === "openai_realtime" && (
                  <div
                    className={`text-xs flex items-center gap-1.5 px-3 py-2 rounded-lg ${
                      liveTestResult.success
                        ? "bg-emerald-500/10 text-emerald-500 border border-emerald-500/20"
                        : "bg-destructive/10 text-destructive border border-destructive/20"
                    }`}
                  >
                    {liveTestResult.success ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
                    <span>{liveTestResult.message}</span>
                  </div>
                )}
              </div>
            )}

            {/* Collapsible Inactive Engine Summaries */}
            <div className="border-t border-border pt-3">
              <button
                type="button"
                onClick={() => setShowInactiveEngines((v) => !v)}
                className="flex items-center gap-2 text-xs font-medium text-content-muted hover:text-content-primary transition-colors"
              >
                {showInactiveEngines ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                <span>
                  {showInactiveEngines ? "Hide inactive voice engine settings" : "Inspect inactive voice engine settings"}
                </span>
              </button>
              {showInactiveEngines && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3 text-xs text-content-muted">
                  {!isModularTtsMode && (
                    <div className="p-3 rounded-lg bg-canvas border border-border">
                      <div className="font-semibold text-content-primary">Standard Modular TTS (Standby)</div>
                      <div className="mt-1 font-mono">
                        Provider: {effectiveVoiceProvider} · Model: {activeTtsModel || "default"}
                      </div>
                    </div>
                  )}
                  {!isGeminiLiveMode && (
                    <div className="p-3 rounded-lg bg-canvas border border-border">
                      <div className="font-semibold text-content-primary">Gemini Multimodal Live (Standby)</div>
                      <div className="mt-1 font-mono">
                        Model: {formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live"} · Voice: {formSettings["GEMINI_LIVE_VOICE"] || "Charon"}
                      </div>
                    </div>
                  )}
                  {!isOpenAIRealtimeMode && (
                    <div className="p-3 rounded-lg bg-canvas border border-border">
                      <div className="font-semibold text-content-primary">OpenAI Realtime Live (Standby)</div>
                      <div className="mt-1 font-mono">
                        Model: {formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini"} · Voice: {formSettings["OPENAI_REALTIME_VOICE"] || "marin"}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* SECTION 5: AGENT IDENTITY, PERSONALITY & VOICE DELIVERY NOTES */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div
          onClick={() => toggleSection("persona")}
          className="flex items-center justify-between cursor-pointer select-none"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
              <span className="text-xs font-bold">5</span>
            </div>
            <div>
              <h2 className="text-sm font-semibold text-content-primary">
                Agent Identity &amp; Personality
              </h2>
              <p className="text-xs text-content-muted">
                Single source of truth compiled across Text Chat, Standard Voice, Gemini Live, and OpenAI Realtime.
              </p>
            </div>
          </div>
          {sectionsOpen.persona ? (
            <ChevronUp className="w-4 h-4 text-content-muted" />
          ) : (
            <ChevronDown className="w-4 h-4 text-content-muted" />
          )}
        </div>

        {sectionsOpen.persona && (
          <div className="space-y-4 pt-2">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label
                  title="Backend config key: AGENT_NAME"
                  className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
                >
                  Agent Name
                </label>
                <input
                  type="text"
                  value={formSettings["AGENT_NAME"] || ""}
                  onChange={(e) =>
                    setFormSettings((prev) => ({
                      ...prev,
                      AGENT_NAME: e.target.value,
                    }))
                  }
                  placeholder="e.g. VoiceRag Assistant"
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  title="Backend config key: AGENT_DESCRIPTION"
                  className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
                >
                  Role &amp; Description
                </label>
                <input
                  type="text"
                  value={formSettings["AGENT_DESCRIPTION"] || ""}
                  onChange={(e) =>
                    setFormSettings((prev) => ({
                      ...prev,
                      AGENT_DESCRIPTION: e.target.value,
                    }))
                  }
                  placeholder="e.g. Enterprise multilingual voice & knowledge assistant"
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent"
                />
              </div>
            </div>

            <div className="space-y-2">
              <label
                title="Backend config key: SPEAKING_STYLE"
                className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
              >
                Speaking Style
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {SPEAKING_STYLES.map((style) => {
                  const isCurrent =
                    (formSettings["SPEAKING_STYLE"] || "professional").toLowerCase() === style.id;

                  return (
                    <button
                      key={style.id}
                      type="button"
                      onClick={() =>
                        setFormSettings((prev) => ({
                          ...prev,
                          SPEAKING_STYLE: style.id,
                        }))
                      }
                      className={`p-3 rounded-xl border text-left transition-all ${isCurrent
                        ? "border-accent bg-accent/5 ring-1 ring-accent"
                        : "border-border bg-canvas hover:bg-surface-hover"
                        }`}
                    >
                      <div className="text-xs font-semibold text-content-primary">
                        {style.label}
                      </div>
                      <div className="text-[10px] text-content-muted mt-0.5">
                        {style.desc}
                      </div>
                    </button>
                  );
                })}
              </div>

              {(formSettings["SPEAKING_STYLE"] || "").toLowerCase() === "custom" && (
                <div className="pt-1 space-y-1.5">
                  <label
                    title="Backend config key: CUSTOM_SPEAKING_STYLE_DESC"
                    className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
                  >
                    Custom Speaking Style Description
                  </label>
                  <input
                    type="text"
                    value={formSettings["CUSTOM_SPEAKING_STYLE_DESC"] || ""}
                    onChange={(e) =>
                      setFormSettings((prev) => ({
                        ...prev,
                        CUSTOM_SPEAKING_STYLE_DESC: e.target.value,
                      }))
                    }
                    placeholder="e.g. crisp, calm, consultative, and concise"
                    className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent"
                  />
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <label
                title="Backend config key: AGENT_GREETING"
                className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
              >
                Initial In-Call Greeting
              </label>
              <input
                type="text"
                value={formSettings["AGENT_GREETING"] || ""}
                onChange={(e) =>
                  setFormSettings((prev) => ({
                    ...prev,
                    AGENT_GREETING: e.target.value,
                  }))
                }
                placeholder="Hello! How can I help you today?"
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent"
              />
            </div>

            <div className="space-y-1.5">
              <label
                title="Backend config key: AGENT_BEHAVIOR_INSTRUCTIONS"
                className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
              >
                Custom Behavior Instructions
              </label>
              <textarea
                rows={3}
                value={formSettings["AGENT_BEHAVIOR_INSTRUCTIONS"] || ""}
                onChange={(e) =>
                  setFormSettings((prev) => ({
                    ...prev,
                    AGENT_BEHAVIOR_INSTRUCTIONS: e.target.value,
                  }))
                }
                placeholder="e.g. Always acknowledge customer inquiries politely before answering. Never offer unsolicited promotions."
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
              />
            </div>

            <div className="space-y-1.5">
              <label
                title="Backend config key: VOICE_DELIVERY_NOTES"
                className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
              >
                Voice Delivery Notes (Optional)
              </label>
              <textarea
                rows={3}
                value={formSettings["VOICE_DELIVERY_NOTES"] || ""}
                onChange={(e) =>
                  setFormSettings((prev) => ({
                    ...prev,
                    VOICE_DELIVERY_NOTES: e.target.value,
                  }))
                }
                placeholder="e.g. Speak at a relaxed, natural pace and pause briefly before stating SLA numbers."
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
              />
              <p className="text-[11px] text-content-muted">
                Appended to the persona during Gemini Live &amp; OpenAI Realtime calls without overriding Speaking Style or Behavior Instructions.
              </p>
            </div>

            {/* Collapsible Preview Compiled Prompt Drawer */}
            <div className="border border-border rounded-xl bg-canvas overflow-hidden">
              <button
                type="button"
                onClick={() => setPreviewOpen((v) => !v)}
                className="w-full px-4 py-3 flex items-center justify-between text-xs font-semibold text-content-primary hover:bg-surface-hover transition-colors"
              >
                <span className="flex items-center gap-2">
                  <FileText className="w-4 h-4 text-accent" />
                  <span>Preview Compiled Prompt</span>
                </span>
                {previewOpen ? <ChevronUp className="w-4 h-4 text-content-muted" /> : <ChevronDown className="w-4 h-4 text-content-muted" />}
              </button>

              {previewOpen && (
                <div className="p-4 border-t border-border space-y-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(
                      [
                        { id: "text", label: "Text" },
                        { id: "voice", label: "Standard Voice" },
                        { id: "gemini_live", label: "Gemini Live" },
                        { id: "openai_realtime", label: "OpenAI Realtime" },
                      ] as const
                    ).map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setPreviewTab(tab.id)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                          previewTab === tab.id
                            ? "bg-accent text-white shadow-subtle"
                            : "bg-surface border border-border text-content-secondary hover:text-content-primary"
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>

                  <pre className="p-3 rounded-lg bg-surface border border-border text-[11px] font-mono text-content-secondary whitespace-pre-wrap max-h-72 overflow-y-auto leading-relaxed">
                    {previewLoading
                      ? "Compiling prompt preview..."
                      : compiledPreviews[previewTab] || "No compiled preview available."}
                  </pre>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* SECTION 6: SYSTEM AGENT PROMPT & PROTECTED CITATIONS */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div
          onClick={() => toggleSection("prompt")}
          className="flex items-center justify-between cursor-pointer select-none"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-accent/10 flex items-center justify-center text-accent">
              <span className="text-xs font-bold">6</span>
            </div>
            <div>
              <h2 className="text-sm font-semibold text-content-primary">
                System Agent Prompt
              </h2>
              <p className="text-xs text-content-muted">
                Advanced instruction overrides with built-in RAG grounding protection.
              </p>
            </div>
          </div>
          {sectionsOpen.prompt ? (
            <ChevronUp className="w-4 h-4 text-content-muted" />
          ) : (
            <ChevronDown className="w-4 h-4 text-content-muted" />
          )}
        </div>

        {sectionsOpen.prompt && (
          <div className="space-y-4 pt-2">
            <div className="p-3.5 rounded-xl bg-accent/5 border border-accent/20 flex items-start gap-3">
              <ShieldCheck className="w-5 h-5 text-accent shrink-0 mt-0.5" />
              <div className="text-xs space-y-1 text-content-secondary leading-relaxed">
                <span className="font-semibold text-content-primary">
                  Strict Grounding &amp; Anti-Hallucination Invariant (Layer 3):
                </span>
                <p>
                  Custom prompts always yield to Layer 3 RAG grounding and channel rules: Text Chat uses concise structured Markdown (~800 chars, or full detail when requested) with <code className="text-accent font-mono">[1]</code> citations, while Voice &amp; Live calls deliver spoken prose only (no Markdown or bracketed citations) with dynamic language mirroring (EN, HI, AR).
                </p>
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label
                  title="Backend config key: CUSTOM_SYSTEM_PROMPT"
                  className="block text-xs font-semibold uppercase tracking-wider text-content-secondary"
                >
                  Custom Prompt Instructions
                </label>
                <button
                  type="button"
                  onClick={handleResetPrompt}
                  className="flex items-center gap-1 text-xs text-error hover:underline font-medium"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Reset to Default</span>
                </button>
              </div>

              <textarea
                rows={5}
                value={formSettings["CUSTOM_SYSTEM_PROMPT"] || ""}
                onChange={(e) =>
                  setFormSettings((prev) => ({
                    ...prev,
                    CUSTOM_SYSTEM_PROMPT: e.target.value,
                  }))
                }
                placeholder="Add custom system instructions here (e.g. Speak with an executive demeanor, focus on policy summaries, etc.). Leave empty to use standard prompt."
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
              />
            </div>
          </div>
        )}
      </div>

      {/* STICKY BOTTOM PIPELINE BAR */}
      <div className="fixed bottom-0 left-0 right-0 z-30 bg-surface/95 backdrop-blur-md border-t border-border shadow-modal py-3 px-4 sm:px-8">
        <div className="max-w-5xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-content-muted">
            <span className="w-2 h-2 rounded-full bg-accent animate-pulse" />
            <span>Active Pipeline Flow:</span>
          </div>

          <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-content-primary">
            {isOpenAIRealtimeMode ? (
              <>
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  Microphone Audio
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-emerald-500" />
                <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-500 font-bold flex items-center gap-1.5">
                  <Zap className="w-3.5 h-3.5 animate-pulse" />
                  <span>OpenAI Realtime ({formSettings["OPENAI_REALTIME_MODEL"] || "gpt-realtime-2.1-mini"})</span>
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-emerald-500" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  VAD: {formSettings["OPENAI_REALTIME_VAD_MODE"] || "semantic_vad"}
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-emerald-500" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  24kHz Audio ({formSettings["OPENAI_REALTIME_VOICE"] || "marin"})
                </span>
              </>
            ) : isGeminiLiveMode ? (
              <>
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  Microphone Audio
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-indigo-500" />
                <span className="px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/30 text-indigo-500 font-bold flex items-center gap-1.5">
                  <Radio className="w-3.5 h-3.5 animate-pulse" />
                  <span>Gemini Live ({formSettings["GEMINI_LIVE_MODEL"] || "gemini-3.8-live"})</span>
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-indigo-500" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  24kHz Audio ({formSettings["GEMINI_LIVE_VOICE"] || "Charon"})
                </span>
              </>
            ) : isVoiceDisabled ? (
              <>
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  Text Input
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  RAG (Qdrant)
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-accent/10 border border-accent/20 text-accent font-semibold">
                  LLM ({selectedProvider}:{activeTextModelDisplay})
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  Streaming Text
                </span>
              </>
            ) : (
              <>
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  STT ({effectiveVoiceProvider})
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  RAG (Qdrant)
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-accent/10 border border-accent/20 text-accent font-semibold">
                  LLM ({selectedProvider}:{activeTextModelDisplay})
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  TTS ({effectiveVoiceProvider} / {formSettings["TTS_VOICE_EN"] || "Kore"})
                </span>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Global Sticky Save Bar (Positioned above the sticky pipeline bar) */}
      <div className="fixed bottom-14 left-1/2 -translate-x-1/2 z-40 w-full max-w-xl px-4 pointer-events-none">
        <div className="pointer-events-auto">
          <StickySaveBar
            isVisible={isDirty}
            onSave={handleSave}
            onDiscard={handleDiscard}
            isSaving={isSaving}
            message="Unsaved provider, local engine, or voice changes."
          />
        </div>
      </div>
    </div>
  );
}
