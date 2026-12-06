"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  Sparkles,
  Cpu,
  Volume2,
  Key,
  Globe2,
  Play,
  Square,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Shield,
  Layers,
  ChevronDown,
  ChevronUp,
  VolumeX,
  MessageSquare,
  UserCheck,
  Sliders,
  HelpCircle,
  HardDrive,
  Download,
  Server,
  Zap,
  Gauge,
  ArrowRight,
  Database,
  Settings2,
  ExternalLink,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { SecretKeyField } from "@/components/ui/SecretKeyField";
import { StickySaveBar } from "@/components/ui/StickySaveBar";
import { Toast } from "@/components/ui/Toast";
import { authFetch } from "@/lib/apiClient";

export type AIProviderId = "gemini" | "openai" | "openrouter" | "cheaperinference" | "local";

interface ProviderDef {
  id: AIProviderId;
  name: string;
  badge: string;
  description: string;
  keyEnv: string;
  baseUrlEnv?: string;
  defaultBaseUrl?: string;
  sub?: string;
}

const PROVIDERS: ProviderDef[] = [
  {
    id: "gemini",
    name: "Google Gemini",
    badge: "Official Native",
    sub: "Direct Vertex / AI Studio",
    description: "Multilingual LLM, native audio generation & prebuilt voice personas",
    keyEnv: "GEMINI_API_KEY",
  },
  {
    id: "openai",
    name: "OpenAI",
    badge: "Direct Official",
    sub: "GPT-4o, TTS-1, Whisper",
    description: "GPT-4o / GPT-4o-mini with official OpenAI Whisper STT and TTS-1",
    keyEnv: "OPENAI_API_KEY",
    baseUrlEnv: "OPENAI_BASE_URL",
    defaultBaseUrl: "https://api.openai.com/v1",
  },
  {
    id: "openrouter",
    name: "OpenRouter",
    badge: "Multi-Model Router",
    sub: "Universal Inference Gateway",
    description: "Global open model gateway with ElevenLabs & OpenAI audio fallbacks",
    keyEnv: "OPENROUTER_API_KEY",
    baseUrlEnv: "OPENROUTER_BASE_URL",
    defaultBaseUrl: "https://openrouter.ai/api/v1",
  },
  {
    id: "cheaperinference",
    name: "CheaperInference.com",
    badge: "Ultra Low Cost",
    sub: "High-Throughput Fast Cascade",
    description: "High-throughput, budget-friendly inference with OpenAI-compatible TTS",
    keyEnv: "CHEAPER_INFERENCE_API_KEY",
    baseUrlEnv: "CHEAPER_INFERENCE_BASE_URL",
    defaultBaseUrl: "https://api.cheaperinference.com/v1",
  },
  {
    id: "local",
    name: "Local LLM (Ollama / llama.cpp / LM Studio)",
    badge: "Local & Offline",
    sub: "100% Offline / Private PC Inference",
    description: "Run models locally on your PC via Ollama or custom local server with zero cloud dependence.",
    keyEnv: "LOCAL_LLM_API_KEY",
    baseUrlEnv: "LOCAL_LLM_URL",
    defaultBaseUrl: "http://127.0.0.1:11434",
  },
];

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
  { id: "Friendly", label: "Friendly & Conversational", desc: "Warm, approachable, like a helpful colleague" },
  { id: "Professional", label: "Professional", desc: "Crisp, courteous, articulate, and business-focused" },
  { id: "Formal", label: "Formal", desc: "Dignified, respectful, precise, and polite" },
  { id: "Casual", label: "Casual", desc: "Relaxed, easygoing, and down-to-earth" },
  { id: "Enthusiastic", label: "Enthusiastic", desc: "High-energy, upbeat, and encouraging" },
  { id: "Custom", label: "Custom Style", desc: "Define your own unique speaking characteristics" },
];

interface ModelItem {
  id: string;
  name: string;
  capability: string;
  context_window?: number;
  recommended_tier?: string | null;
  description?: string;
}

interface VoiceItem {
  id: string;
  name: string;
  description?: string;
  gender?: string;
  language?: string;
  provider?: string;
}

export function UnifiedAiSettings() {
  const [initialSettings, setInitialSettings] = useState<Record<string, string>>({});
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null);

  const [selectedProvider, setSelectedProvider] = useState<AIProviderId>("gemini");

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

  const [isTesting, setIsTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    success: boolean;
    latency_ms: number;
    message: string;
  } | null>(null);

  const [llmModels, setLlmModels] = useState<ModelItem[]>([]);
  const [isFetchingLlm, setIsFetchingLlm] = useState(false);

  const [ttsModels, setTtsModels] = useState<ModelItem[]>([]);
  const [isFetchingTts, setIsFetchingTts] = useState(false);

  const [availableVoices, setAvailableVoices] = useState<VoiceItem[]>([]);
  const [isFetchingVoices, setIsFetchingVoices] = useState(false);

  const [playingVoiceId, setPlayingVoiceId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const [showPromptPreview, setShowPromptPreview] = useState(false);

  useEffect(() => {
    loadSettings();
  }, []);

  const loadSettings = async () => {
    setIsLoading(true);
    try {
      const res = await authFetch("/api/settings");
      if (!res.ok) throw new Error("Failed to load settings from server");
      const data = await res.json();

      const flat: Record<string, string> = {};
      if (data.categories) {
        data.categories.forEach((cat: any) => {
          cat.settings.forEach((item: any) => {
            flat[item.key] = item.value || "";
          });
        });
      }

      try {
        const agentRes = await authFetch("/api/settings/agent");
        if (agentRes.ok) {
          const agentData = await agentRes.json();
          flat["AGENT_NAME"] = agentData.agent_name || "Apex";
          flat["AGENT_DESCRIPTION"] = agentData.agent_description || "an enterprise AI voice assistant";
          flat["SPEAKING_STYLE"] = agentData.speaking_style || "Friendly";
          flat["AGENT_BEHAVIOR_INSTRUCTIONS"] = agentData.agent_behavior_instructions || "";
          flat["AGENT_GREETING"] = agentData.agent_greeting || "Hello! How can I help you today?";
          flat["CUSTOM_SYSTEM_PROMPT"] = agentData.custom_system_prompt || "";
        }
      } catch (e) {
        console.warn("Could not load /api/settings/agent:", e);
      }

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
      const existingVoice = flat["VOICE_PROVIDER"] || "";
      let defaultVoice = existingVoice;
      if (!defaultVoice) {
        if (flat["OPENAI_API_KEY"]) defaultVoice = "openai";
        else if (flat["GEMINI_API_KEY"]) defaultVoice = "gemini";
        else defaultVoice = flat["LLM_PROVIDER"] === "local" ? "disabled" : flat["TTS_PROVIDER"] || "gemini";
      }
      flat["VOICE_PROVIDER"] = defaultVoice;

      setInitialSettings(flat);
      setSettings(flat);

      const activeProv = (flat["LLM_PROVIDER"] || "gemini").toLowerCase();
      if (PROVIDERS.some((p) => p.id === activeProv)) {
        setSelectedProvider(activeProv as AIProviderId);
      }

      if (activeProv === "local") {
        await checkLocalStatus();
        await fetchCatalog();
      }
    } catch (err: any) {
      setToast({ message: err.message || "Failed to load settings", type: "error" });
    } finally {
      setIsLoading(false);
    }
  };

  const checkLocalStatus = async () => {
    setIsCheckingStatus(true);
    setLocalStatusError(null);
    try {
      const params = new URLSearchParams();
      const targetUrl = settings["LOCAL_LLM_URL"];
      const targetRt = settings["LOCAL_CHAT_RUNTIME"];
      const targetKey = settings["LOCAL_LLM_API_KEY"];
      if (targetUrl) params.set("url", targetUrl);
      if (targetRt) params.set("runtime", targetRt);
      if (targetKey && !targetKey.includes("...") && !targetKey.includes("*")) {
        params.set("api_key", targetKey);
      }
      const qs = params.toString();
      const res = await authFetch(`/api/local-llm/status${qs ? `?${qs}` : ""}`, {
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
          setLocalStatusError(null);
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
      step: `Step 1/2: Pulling chat model: ${modelToPull}...`,
      percent: 0,
      downloadedBytes: 0,
      totalBytes: 0,
      model: modelToPull,
    });

    try {
      const resChat = await authFetch("/api/local-llm/pull", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: modelToPull,
          url: settings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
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
          url: settings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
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

      setSettings((prev) => ({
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
        setSettings((prev) => ({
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
      const targetKey = settings["LOCAL_LLM_API_KEY"];
      const payload = {
        url: settings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434",
        model: settings["LOCAL_LLM_MODEL"] || "gemma3:1b",
        api_key: targetKey && !targetKey.includes("...") && !targetKey.includes("*") ? targetKey : undefined,
        runtime: settings["LOCAL_CHAT_RUNTIME"] || "ollama",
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

  const currentProviderDef = useMemo(() => {
    return PROVIDERS.find((p) => p.id === selectedProvider) || PROVIDERS[0];
  }, [selectedProvider]);

  const currentApiKey = settings[currentProviderDef.keyEnv] || "";
  const currentBaseUrl = currentProviderDef.baseUrlEnv
    ? settings[currentProviderDef.baseUrlEnv] || currentProviderDef.defaultBaseUrl || ""
    : "";

  const effectiveVoiceProvider =
    settings["VOICE_PROVIDER"] ||
    (selectedProvider === "local"
      ? (settings["OPENAI_API_KEY"] ? "openai" : settings["GEMINI_API_KEY"] ? "gemini" : "disabled")
      : selectedProvider);
  const isVoiceDisabled = effectiveVoiceProvider === "disabled";

  useEffect(() => {
    let isCancelled = false;
    if (selectedProvider === "local") return;

    async function fetchLlm() {
      setIsFetchingLlm(true);
      try {
        const headers: Record<string, string> = {};
        if (currentApiKey && !currentApiKey.includes("****")) {
          headers["x-api-key"] = currentApiKey;
        }

        const res = await authFetch(`/api/providers/${selectedProvider}/models?capability=llm`, {
          headers,
          cache: "no-store",
        });

        if (!isCancelled && res.ok) {
          const data = await res.json();
          setLlmModels(data.models || []);
        }
      } catch (e) {
        console.warn("Error fetching LLM models:", e);
      } finally {
        if (!isCancelled) setIsFetchingLlm(false);
      }
    }

    fetchLlm();
    return () => {
      isCancelled = true;
    };
  }, [selectedProvider]);

  useEffect(() => {
    let isCancelled = false;
    const voiceProv =
      selectedProvider === "local" ? settings["VOICE_PROVIDER"] : selectedProvider;
    if (!voiceProv || voiceProv === "disabled") {
      setTtsModels([]);
      return;
    }

    async function fetchTts() {
      setIsFetchingTts(true);
      try {
        const headers: Record<string, string> = {};
        const keyEnvName =
          voiceProv === "openai"
            ? "OPENAI_API_KEY"
            : voiceProv === "openrouter"
              ? "OPENROUTER_API_KEY"
              : "GEMINI_API_KEY";
        const voiceKey = settings[keyEnvName];
        if (voiceKey && !voiceKey.includes("****")) {
          headers["x-api-key"] = voiceKey;
        }

        const res = await authFetch(`/api/providers/${voiceProv}/models?capability=tts`, {
          headers,
          cache: "no-store",
        });

        if (!isCancelled && res.ok) {
          const data = await res.json();
          setTtsModels(data.models || []);
        }
      } catch (e) {
        console.warn("Error fetching TTS models:", e);
      } finally {
        if (!isCancelled) setIsFetchingTts(false);
      }
    }

    fetchTts();
    return () => {
      isCancelled = true;
    };
  }, [selectedProvider, settings["VOICE_PROVIDER"]]);

  const activeTtsModel = useMemo(() => {
    const voiceProv =
      selectedProvider === "local" ? settings["VOICE_PROVIDER"] : selectedProvider;
    if (voiceProv === "gemini") {
      return settings["GEMINI_TTS_MODEL"] || settings["TTS_MODEL"] || "gemini-3.8-flash-lite-tts";
    }
    if (voiceProv === "openrouter") {
      return settings["OPENROUTER_TTS_MODEL"] || settings["TTS_MODEL"] || "elevenlabs/eleven-v4-turbo";
    }
    return settings["TTS_MODEL"] || "tts-1";
  }, [selectedProvider, settings]);

  useEffect(() => {
    let isCancelled = false;
    const voiceProv =
      selectedProvider === "local" ? settings["VOICE_PROVIDER"] : selectedProvider;
    if (!voiceProv || voiceProv === "disabled") {
      setAvailableVoices([]);
      return;
    }

    async function fetchVoices() {
      setIsFetchingVoices(true);
      try {
        const headers: Record<string, string> = {};
        const keyEnvName =
          voiceProv === "openai"
            ? "OPENAI_API_KEY"
            : voiceProv === "openrouter"
              ? "OPENROUTER_API_KEY"
              : "GEMINI_API_KEY";
        const voiceKey = settings[keyEnvName];
        if (voiceKey && !voiceKey.includes("****")) {
          headers["x-api-key"] = voiceKey;
        }

        const query = activeTtsModel ? `?model=${encodeURIComponent(activeTtsModel)}` : "";
        const res = await authFetch(`/api/providers/${voiceProv}/voices${query}`, {
          headers,
          cache: "no-store",
        });

        if (!isCancelled && res.ok) {
          const data = await res.json();
          const fetchedVoices: VoiceItem[] = Array.isArray(data)
            ? data
            : Array.isArray(data.voices)
              ? data.voices
              : [];
          setAvailableVoices(fetchedVoices);

          if (fetchedVoices.length > 0) {
            const voiceIds = new Set(fetchedVoices.map((v) => v.id.toLowerCase()));
            setSettings((prev) => {
              const updates: Record<string, string> = {};
              const en = (prev["TTS_VOICE_EN"] || prev["TTS_VOICE"] || "").toLowerCase();
              const hi = (prev["TTS_VOICE_HI"] || "").toLowerCase();
              const ar = (prev["TTS_VOICE_AR"] || "").toLowerCase();

              if (!voiceIds.has(en)) {
                const enDef = voiceProv === "gemini" ? "Kore" : voiceProv === "openrouter" ? "george" : "alloy";
                updates["TTS_VOICE_EN"] = enDef;
                updates["TTS_VOICE"] = enDef;
              }
              if (!voiceIds.has(hi)) {
                const hiDef = voiceProv === "gemini" ? "Puck" : voiceProv === "openrouter" ? "rachel" : "nova";
                updates["TTS_VOICE_HI"] = hiDef;
              }
              if (!voiceIds.has(ar)) {
                const arDef = voiceProv === "gemini" ? "Leda" : voiceProv === "openrouter" ? "george" : "sage";
                updates["TTS_VOICE_AR"] = arDef;
              }
              return Object.keys(updates).length > 0 ? { ...prev, ...updates } : prev;
            });
          }
        }
      } catch (e) {
        console.warn("Error fetching voices:", e);
      } finally {
        if (!isCancelled) setIsFetchingVoices(false);
      }
    }

    fetchVoices();
    return () => {
      isCancelled = true;
    };
  }, [selectedProvider, settings["VOICE_PROVIDER"], activeTtsModel]);

  const updateSetting = (key: string, val: string) => {
    setSettings((prev) => ({
      ...prev,
      [key]: val,
    }));
  };

  const isDirty = useMemo(() => {
    return Object.keys(settings).some((k) => (settings[k] || "") !== (initialSettings[k] || ""));
  }, [settings, initialSettings]);

  const handleTestConnection = async () => {
    setIsTesting(true);
    setTestResult(null);

    try {
      const payload: Record<string, any> = {
        provider: selectedProvider,
        capability: "llm",
        api_key: currentApiKey && !currentApiKey.includes("****") ? currentApiKey : undefined,
        base_url: currentBaseUrl || undefined,
      };

      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      setTestResult({
        success: data.success ?? false,
        latency_ms: data.latency_ms ?? 0,
        message: data.message || (data.success ? "Connection operational" : "Connection failed"),
      });
    } catch (e: any) {
      setTestResult({
        success: false,
        latency_ms: 0,
        message: e.message || "Failed to reach backend test service",
      });
    } finally {
      setIsTesting(false);
    }
  };

  const handlePlayVoice = async (voiceId: string) => {
    if (playingVoiceId === voiceId) {
      if (audioRef.current) {
        audioRef.current.pause();
      }
      setPlayingVoiceId(null);
      return;
    }

    setPlayingVoiceId(voiceId);
    const voiceProv =
      selectedProvider === "local" ? settings["VOICE_PROVIDER"] : selectedProvider;

    try {
      const keyEnvName =
        voiceProv === "openai"
          ? "OPENAI_API_KEY"
          : voiceProv === "openrouter"
            ? "OPENROUTER_API_KEY"
            : "GEMINI_API_KEY";

      const payload: Record<string, any> = {
        provider: voiceProv,
        capability: "tts",
        model: activeTtsModel,
        voice_id: voiceId,
        api_key: settings[keyEnvName] && !settings[keyEnvName].includes("****") ? settings[keyEnvName] : undefined,
      };

      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) throw new Error("Audio synthesis preview failed");
      const data = await res.json();

      const rawPreview = data.audio_preview || data.audioPreviewUrl || data.audio_data;
      if (rawPreview) {
        const audioSrc = rawPreview.startsWith("data:") ? rawPreview : `data:audio/wav;base64,${rawPreview}`;
        const audio = new Audio(audioSrc);
        audioRef.current = audio;
        audio.onended = () => setPlayingVoiceId(null);
        audio.onerror = (e) => {
          console.error("Audio playback error:", e);
          setPlayingVoiceId(null);
          setToast({ message: "Failed to play audio preview", type: "error" });
        };
        await audio.play();
      } else {
        throw new Error(data.message || "No audio preview returned");
      }
    } catch (e: any) {
      setToast({ message: `Voice preview failed: ${e.message}`, type: "error" });
      setPlayingVoiceId(null);
    }
  };

  const handleSave = async () => {
    setIsSaving(true);
    try {
      const delta: Record<string, string> = {};
      Object.keys(settings).forEach((k) => {
        const val = settings[k] ?? "";
        if (k.endsWith("_KEY") && (val.includes("****") || val.includes("..."))) return;
        delta[k] = val;
      });

      delta["LLM_PROVIDER"] = selectedProvider;
      delta["VOICE_PROVIDER"] =
        settings["VOICE_PROVIDER"] ||
        (selectedProvider === "local"
          ? (settings["OPENAI_API_KEY"] ? "openai" : settings["GEMINI_API_KEY"] ? "gemini" : "disabled")
          : selectedProvider);
      delta["LOCAL_LLM_URL"] = settings["LOCAL_LLM_URL"] || "http://127.0.0.1:11434";
      const localKey = settings["LOCAL_LLM_API_KEY"] || "";
      if (localKey && !localKey.includes("...") && !localKey.includes("****")) {
        delta["LOCAL_LLM_API_KEY"] = localKey;
      }
      delta["LOCAL_LLM_MODEL"] = settings["LOCAL_LLM_MODEL"] || "gemma3:1b";
      delta["LOCAL_CHAT_RUNTIME"] = settings["LOCAL_CHAT_RUNTIME"] || "ollama";
      delta["LOCAL_DISABLE_THINKING"] = settings["LOCAL_DISABLE_THINKING"] !== "false" ? "true" : "false";
      delta["LOCAL_SCRUB_THINK_TAGS"] = settings["LOCAL_SCRUB_THINK_TAGS"] !== "false" ? "true" : "false";
      delta["LOCAL_MAX_TOKENS"] = settings["LOCAL_MAX_TOKENS"] || "200";
      delta["LOCAL_NUM_CTX"] = settings["LOCAL_NUM_CTX"] || "4096";
      delta["OFFLINE_EMBED_MODEL"] = settings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b";
      delta["OFFLINE_RERANK_ENABLED"] = settings["OFFLINE_RERANK_ENABLED"] !== "false" ? "true" : "false";
      delta["OFFLINE_RERANK_MODEL"] = settings["OFFLINE_RERANK_MODEL"] || "BAAI/bge-reranker-v2-m3";
      delta["OFFLINE_RERANK_THRESHOLD"] = settings["OFFLINE_RERANK_THRESHOLD"] || "0.35";

      if (selectedProvider === "local") {
        const localM = settings["LOCAL_LLM_MODEL"] || "gemma3:1b";
        delta["LLM_CHAT_MODEL"] = localM;
        delta["FAST_LLM_MODEL"] = localM;
        if (delta["VOICE_PROVIDER"] === "disabled") {
          delta["TTS_PROVIDER"] = "disabled";
          delta["STT_PROVIDER"] = "disabled";
        } else {
          delta["TTS_PROVIDER"] = delta["VOICE_PROVIDER"];
          delta["STT_PROVIDER"] = delta["VOICE_PROVIDER"];
        }
      } else {
        delta["TTS_PROVIDER"] = selectedProvider;
        delta["STT_PROVIDER"] = selectedProvider;
      }

      const res = await authFetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ settings: delta }),
      });

      if (!res.ok) throw new Error("Failed to save settings");

      const agentPayload = {
        agent_name: settings["AGENT_NAME"] || "Apex",
        agent_description: settings["AGENT_DESCRIPTION"] || "",
        speaking_style: settings["SPEAKING_STYLE"] || "Friendly",
        agent_behavior_instructions: settings["AGENT_BEHAVIOR_INSTRUCTIONS"] || "",
        agent_greeting: settings["AGENT_GREETING"] || "Hello! How can I help you today?",
        custom_system_prompt: settings["CUSTOM_SYSTEM_PROMPT"] || "",
      };

      await authFetch("/api/settings/agent", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(agentPayload),
      });

      const updated = { ...settings, ...delta };
      setInitialSettings(updated);
      setSettings(updated);
      setToast({ message: "Unified provider, local engine & voice settings saved successfully!", type: "success" });
    } catch (e: any) {
      setToast({ message: e.message || "Save error occurred", type: "error" });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDiscard = () => {
    setSettings({ ...initialSettings });
    const origProv = (initialSettings["LLM_PROVIDER"] || "gemini").toLowerCase();
    if (PROVIDERS.some((p) => p.id === origProv)) {
      setSelectedProvider(origProv as AIProviderId);
    }
    setTestResult(null);
    setLocalTestResult(null);
  };

  const handleResetAgentPrompt = async () => {
    if (!confirm("Reset Agent Personality & System Prompt to factory defaults?")) return;

    try {
      const res = await authFetch("/api/settings/agent/reset", { method: "POST" });
      if (!res.ok) throw new Error("Failed to reset agent instructions");
      const data = await res.json();

      setSettings((prev) => ({
        ...prev,
        AGENT_NAME: data.settings?.AGENT_NAME || "Apex",
        AGENT_DESCRIPTION: data.settings?.AGENT_DESCRIPTION || "an enterprise AI voice assistant",
        SPEAKING_STYLE: data.settings?.SPEAKING_STYLE || "Friendly",
        AGENT_BEHAVIOR_INSTRUCTIONS: "",
        AGENT_GREETING: "Hello! How can I help you today?",
        CUSTOM_SYSTEM_PROMPT: "",
      }));

      setToast({ message: "Agent personality reset to factory defaults", type: "success" });
    } catch (e: any) {
      setToast({ message: e.message || "Reset failed", type: "error" });
    }
  };

  const compiledPromptPreview = useMemo(() => {
    const name = settings["AGENT_NAME"] || "Apex";
    const desc = settings["AGENT_DESCRIPTION"] ? ` (${settings["AGENT_DESCRIPTION"]})` : "";
    const style = settings["SPEAKING_STYLE"] || "Friendly";
    const behavior = settings["AGENT_BEHAVIOR_INSTRUCTIONS"]?.trim();
    const customPrompt = settings["CUSTOM_SYSTEM_PROMPT"]?.trim();

    let text = `You are ${name}${desc}, an AI voice assistant. Your speaking style is ${style}. You speak naturally like a helpful colleague on a phone call.`;
    if (behavior) text += `\n\nSPECIAL BEHAVIOR INSTRUCTIONS:\n${behavior}`;
    if (customPrompt) text += `\n\nCUSTOM AGENT INSTRUCTIONS:\n${customPrompt}`;
    text += `\n\n[INVIOLABLE SAFETY, GROUNDING & CITATION RULES]\n1. Single-mode language mirroring (English, Colloquial Roman Hinglish, Arabic).\n2. Strict 1-2 sentence conversational limit (under 30 words).\n3. Zero Markdown bullets, bolding, or lists.\n4. Fail-closed grounding: answer solely from context.\n5. Append internal citation tags [chunk_id] to verified claims.`;

    return text;
  }, [settings]);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-3">
        <RefreshCw className="w-6 h-6 animate-spin text-accent" />
        <p className="text-xs text-content-muted">Loading unified AI provider & voice configurations...</p>
      </div>
    );
  }

  const activeLocalModel = settings["LOCAL_LLM_MODEL"] || "gemma3:1b";
  const isOllamaRunning = Boolean(localStatus?.online ?? localStatus?.running);
  const isEngineReady = isOllamaRunning && installedLocalModels.includes(activeLocalModel);

  return (
    <div className="space-y-8 max-w-5xl pb-36">
      {toast && (
        <Toast
          message={toast.message}
          type={toast.type}
          onClose={() => setToast(null)}
        />
      )}

      {/* Header */}
      <div className="border-b border-border pb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
            <Cpu className="w-4 h-4" />
          </div>
          <div>
            <h1 className="font-serif text-2xl font-bold text-content-primary">
              AI Provider, Models & Voice Control
            </h1>
            <p className="text-xs sm:text-sm text-content-muted mt-0.5">
              Unified dynamic configuration for LLM intelligence, speech synthesis, multilingual personas, and agent behavior.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="px-2.5 py-1 rounded-full bg-accent/10 border border-accent/20 text-accent font-medium">
            LLM: {selectedProvider === "local" ? `local (${activeLocalModel})` : selectedProvider}
          </span>
          <span className="px-2.5 py-1 rounded-full bg-surface-hover border border-border text-content-secondary font-medium">
            Voice: {isVoiceDisabled ? "Offline Text-Only" : effectiveVoiceProvider}
          </span>
          <span className="px-2.5 py-1 rounded-full bg-surface-hover border border-border text-content-secondary font-medium">
            RAG: {settings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b"}
          </span>
        </div>
      </div>

      {/* SECTION 1: 5-Card Provider Grid */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-5">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
              1
            </span>
            <h2 className="text-sm font-semibold text-content-primary">
              Select AI Provider
            </h2>
          </div>
          <span className="text-xs text-content-muted">
            Step 1 of 6
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {PROVIDERS.map((prov) => {
            const isSelected = selectedProvider === prov.id;
            const hasKey = prov.id === "local" || Boolean(settings[prov.keyEnv]);

            return (
              <button
                key={prov.id}
                type="button"
                onClick={async () => {
                  setSelectedProvider(prov.id);
                  updateSetting("LLM_PROVIDER", prov.id);
                  setTestResult(null);
                  setLocalTestResult(null);

                  if (prov.id === "local") {
                    const currentVoice = settings["VOICE_PROVIDER"];
                    if (!currentVoice) {
                      const fallbackVoice = settings["OPENAI_API_KEY"] ? "openai" : settings["GEMINI_API_KEY"] ? "gemini" : "disabled";
                      updateSetting("VOICE_PROVIDER", fallbackVoice);
                    }
                    await checkLocalStatus();
                    await fetchCatalog();
                  } else {
                    updateSetting("VOICE_PROVIDER", prov.id);
                    updateSetting("TTS_PROVIDER", prov.id === "cheaperinference" ? "openai" : prov.id);
                  }
                }}
                className={`flex flex-col text-left p-4 rounded-xl border transition-all duration-150 ${isSelected
                  ? "bg-accent/5 border-accent shadow-sm ring-1 ring-accent"
                  : "bg-surface-elevated hover:bg-surface-hover border-border"
                  }`}
              >
                <div className="flex items-center justify-between w-full mb-1.5">
                  <span className="text-sm font-semibold text-content-primary truncate mr-1">
                    {prov.name}
                  </span>
                  {isSelected ? (
                    <span className="w-2 h-2 rounded-full bg-accent" />
                  ) : hasKey ? (
                    <span className="w-1.5 h-1.5 rounded-full bg-success" title="Configured" />
                  ) : null}
                </div>

                <span className="inline-block text-[10px] font-medium uppercase tracking-wider text-accent mb-2">
                  {prov.badge}
                </span>

                <p className="text-xs text-content-muted leading-relaxed line-clamp-3">
                  {prov.description}
                </p>
              </button>
            );
          })}
        </div>
      </section>

      {/* SECTION 2: Local LLM Configuration OR Cloud Credentials */}
      {selectedProvider === "local" ? (
        <section className="p-6 rounded-2xl bg-surface border border-accent/30 shadow-subtle space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
            <div className="flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
                2
              </span>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-semibold text-content-primary">
                    Local LLM Configuration (Ollama / Local Server)
                  </h2>
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-accent/10 text-accent font-bold uppercase">
                    100% Offline
                  </span>
                </div>
                <p className="text-xs text-content-muted mt-0.5">
                  Hardware-aware presets, remote pull progress, and custom loopback endpoints.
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

          {/* Simple Mode */}
          {localMode === "simple" && (
            <div className="space-y-5">
              {localStatusError ? (
                <div className="p-6 rounded-xl bg-surface-elevated border border-destructive/40 space-y-4">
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
                <div className="p-6 rounded-xl bg-surface-elevated border border-warning/30 space-y-4">
                  <div className="flex items-start gap-3">
                    <div className="w-8 h-8 rounded-lg bg-warning/10 text-warning flex items-center justify-center shrink-0 mt-0.5">
                      <AlertTriangle className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-content-primary">
                        Ollama Engine Not Detected
                      </h3>
                      <p className="text-xs text-content-muted mt-1 leading-relaxed">
                        To run local models offline with zero cloud latency, Ollama must be installed and active on your PC (port 11434).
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
                  <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-surface-elevated border border-border">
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
                        Optimal speed for real-time local inference with zero latency over loopback.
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
                                : "bg-surface-elevated border-border hover:border-accent/40"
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
                                        updateSetting("LOCAL_LLM_MODEL", preset.model);
                                        updateSetting("LLM_CHAT_MODEL", preset.model);
                                        updateSetting("FAST_LLM_MODEL", preset.model);
                                        if (preset.embedding_model) {
                                          updateSetting("OFFLINE_EMBED_MODEL", preset.embedding_model);
                                        }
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

          {/* Advanced Mode */}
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
                        updateSetting("LOCAL_LLM_URL", pill.url);
                        updateSetting("LOCAL_CHAT_RUNTIME", pill.runtime);
                      }}
                      className="px-3 py-1.5 rounded-lg bg-surface-elevated border border-border hover:bg-surface-hover text-xs font-mono text-content-primary transition-colors"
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
                    value={settings["LOCAL_LLM_URL"] || ""}
                    onChange={(e) => updateSetting("LOCAL_LLM_URL", e.target.value)}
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
                  value={settings["LOCAL_LLM_API_KEY"] || ""}
                  onChange={(val) => updateSetting("LOCAL_LLM_API_KEY", val)}
                  placeholder="Optional authorization token..."
                  isConfigured={Boolean(settings["LOCAL_LLM_API_KEY"])}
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
                  <div className="mt-3 p-4 rounded-xl bg-surface-elevated border border-border space-y-3 text-xs leading-relaxed">
                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Raw Base Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Base foundation models without instruct/chat tuning will output raw continuation text instead of following conversational instructions.
                        </p>
                      </div>
                    </div>

                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Speculator Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Speculative decoding draft models cannot process conversational generation standalone.
                        </p>
                      </div>
                    </div>

                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-content-primary">Avoid Oversized MoE Models:</span>
                        <p className="text-content-muted mt-0.5">
                          Models exceeding system memory swap heavily to disk and produce high latencies unsuitable for live voice interaction.
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      ) : (
        /* Cloud Credentials Section */
        <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
                2
              </span>
              <h2 className="text-sm font-semibold text-content-primary">
                {currentProviderDef.name} Credentials & Connection
              </h2>
            </div>
            <span className="text-xs text-content-muted">
              Step 2 of 6
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <SecretKeyField
              label={`${currentProviderDef.name} API Key`}
              name={currentProviderDef.keyEnv}
              value={currentApiKey}
              onChange={(val) => updateSetting(currentProviderDef.keyEnv, val)}
              isConfigured={Boolean(currentApiKey)}
              placeholder={`Enter ${currentProviderDef.name} API Key`}
              description="Stored securely in encrypted write-only vault. Never sent in plain text responses."
            />

            {currentProviderDef.baseUrlEnv ? (
              <div className="space-y-1.5">
                <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                  Base URL Endpoint
                </label>
                <input
                  type="text"
                  value={currentBaseUrl}
                  onChange={(e) => updateSetting(currentProviderDef.baseUrlEnv!, e.target.value)}
                  placeholder={currentProviderDef.defaultBaseUrl}
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent transition-colors"
                />
                <p className="text-xs text-content-muted leading-relaxed">
                  Default: {currentProviderDef.defaultBaseUrl}
                </p>
              </div>
            ) : (
              <div className="p-3 rounded-xl bg-surface-elevated border border-border flex items-center gap-3">
                <Shield className="w-5 h-5 text-accent shrink-0" />
                <div className="text-xs text-content-muted leading-relaxed">
                  Google Gemini communicates directly via Google Cloud Generative Language gRPC/REST APIs.
                </div>
              </div>
            )}
          </div>

          <div className="pt-2 flex flex-wrap items-center justify-between gap-3 border-t border-border">
            <button
              type="button"
              onClick={handleTestConnection}
              disabled={isTesting || !currentApiKey}
              className="flex items-center gap-2 px-4 py-2 bg-surface-hover hover:bg-border text-content-primary text-xs font-semibold rounded-lg border border-border transition-colors disabled:opacity-50"
            >
              {isTesting ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  <span>Testing Connection...</span>
                </>
              ) : (
                <>
                  <Key className="w-3.5 h-3.5" />
                  <span>Test Connection</span>
                </>
              )}
            </button>

            {testResult && (
              <div
                className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium ${testResult.success
                  ? "bg-success/10 text-success border border-success/20"
                  : "bg-error/10 text-error border border-error/20"
                  }`}
              >
                {testResult.success ? (
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                )}
                <span>
                  {testResult.success
                    ? `Connected in ${testResult.latency_ms}ms`
                    : testResult.message}
                </span>
              </div>
            )}
          </div>
        </section>
      )}

      {/* SECTION 3: Step 3 – Dynamically Fetch LLM Models & Guardrails */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
              3
            </span>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-content-primary">
                Text Generation (LLM) Model & Safety Guardrails
              </h2>
              {isFetchingLlm && (
                <RefreshCw className="w-3 h-3 animate-spin text-accent" />
              )}
            </div>
          </div>
          <span className="text-xs text-content-muted">
            Step 3 of 6
          </span>
        </div>

        <p className="text-xs text-content-muted">
          {selectedProvider === "local"
            ? "Model selection and local voice latency guardrails for offline execution."
            : `Dynamically discovered from ${currentProviderDef.name}. Select your preferred model for RAG reasoning and multilingual answers.`}
        </p>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Selected LLM Model
            </label>

            {selectedProvider === "local" ? (
              <select
                value={activeLocalModel}
                onChange={(e) => {
                  const val = e.target.value;
                  updateSetting("LOCAL_LLM_MODEL", val);
                  updateSetting("LLM_CHAT_MODEL", val);
                  updateSetting("FAST_LLM_MODEL", val);
                }}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent"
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
            ) : (
              <select
                value={
                  selectedProvider === "gemini"
                    ? settings["GEMINI_CHAT_MODEL"] || "gemini-3.1-flash-lite"
                    : selectedProvider === "openrouter"
                      ? settings["OPENROUTER_CHAT_MODEL"] || "meta-llama/llama-3.1-8b-instruct"
                      : selectedProvider === "openai"
                        ? settings["OPENAI_CHAT_MODEL"] || "gpt-4o-mini"
                        : settings["CHEAPER_INFERENCE_MODEL"] || "deepseek-v4-flash-0731"
                }
                onChange={(e) => {
                  const val = e.target.value;
                  if (selectedProvider === "gemini") {
                    updateSetting("GEMINI_CHAT_MODEL", val);
                    updateSetting("GEMINI_FAST_MODEL", val);
                  } else if (selectedProvider === "openrouter") {
                    updateSetting("OPENROUTER_CHAT_MODEL", val);
                    updateSetting("OPENROUTER_FAST_MODEL", val);
                  } else if (selectedProvider === "openai") {
                    updateSetting("OPENAI_CHAT_MODEL", val);
                    updateSetting("OPENAI_FAST_MODEL", val);
                  } else {
                    updateSetting("CHEAPER_INFERENCE_MODEL", val);
                  }
                }}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
              >
                {llmModels.length > 0 ? (
                  llmModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name || m.id} {m.context_window ? `(${Math.round(m.context_window / 1000)}k ctx)` : ""}
                    </option>
                  ))
                ) : (
                  <option value="default">Loading available models...</option>
                )}
              </select>
            )}
          </div>

          {/* LOCAL VOICE SAFETY GUARDRAILS */}
          {selectedProvider === "local" && (
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-4">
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
                      Suppresses internal monologues (<code className="text-accent font-mono">think: false</code>) from stalling voice streams.
                    </span>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings["LOCAL_DISABLE_THINKING"] !== "false"}
                    onChange={(e) =>
                      updateSetting("LOCAL_DISABLE_THINKING", e.target.checked ? "true" : "false")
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
                      Regex-filters <code className="text-accent font-mono">&lt;think&gt;...&lt;/think&gt;</code> before dispatching audio chunks.
                    </span>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings["LOCAL_SCRUB_THINK_TAGS"] !== "false"}
                    onChange={(e) =>
                      updateSetting("LOCAL_SCRUB_THINK_TAGS", e.target.checked ? "true" : "false")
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
                    value={settings["LOCAL_MAX_TOKENS"] || "200"}
                    onChange={(e) => updateSetting("LOCAL_MAX_TOKENS", e.target.value)}
                    className="w-full px-3 py-1.5 bg-surface-elevated border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                  />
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
                    value={settings["LOCAL_NUM_CTX"] || "4096"}
                    onChange={(e) => updateSetting("LOCAL_NUM_CTX", e.target.value)}
                    className="w-full px-3 py-1.5 bg-surface-elevated border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
                  />
                </div>
              </div>
            </div>
          )}

          {/* LOCAL OFFLINE RAG SETTINGS */}
          {selectedProvider === "local" && (
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-4">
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
                      value={settings["OFFLINE_EMBED_MODEL"] || "qwen3-embedding:0.6b"}
                      onChange={(e) => updateSetting("OFFLINE_EMBED_MODEL", e.target.value)}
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
                          checked={settings["OFFLINE_RERANK_ENABLED"] !== "false"}
                          onChange={(e) =>
                            updateSetting("OFFLINE_RERANK_ENABLED", e.target.checked ? "true" : "false")
                          }
                          className="w-4 h-4 text-accent rounded border-border focus:ring-accent"
                        />
                      </label>

                      {settings["OFFLINE_RERANK_ENABLED"] !== "false" && (
                        <select
                          value={settings["OFFLINE_RERANK_MODEL"] || "BAAI/bge-reranker-v2-m3"}
                          onChange={(e) => updateSetting("OFFLINE_RERANK_MODEL", e.target.value)}
                          className="w-full px-2.5 py-1.5 mt-2 bg-surface-elevated border border-border rounded-lg text-xs font-mono text-content-primary focus:border-accent"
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
                          {parseFloat(settings["OFFLINE_RERANK_THRESHOLD"] || "0.35").toFixed(2)}
                        </span>
                      </div>
                      <input
                        type="range"
                        min="0.10"
                        max="0.80"
                        step="0.05"
                        value={settings["OFFLINE_RERANK_THRESHOLD"] || "0.35"}
                        onChange={(e) => updateSetting("OFFLINE_RERANK_THRESHOLD", e.target.value)}
                        className="w-full accent-accent cursor-pointer"
                      />
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      {/* SECTION 4: Step 4 – Companion Voice Engine & TTS Model */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
              4
            </span>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-content-primary">
                Text-to-Speech (TTS) Audio Engine
              </h2>
              {isFetchingTts && (
                <RefreshCw className="w-3 h-3 animate-spin text-accent" />
              )}
            </div>
          </div>
          <span className="text-xs text-content-muted">
            Step 4 of 6
          </span>
        </div>

        {(selectedProvider === "local" || selectedProvider === "cheaperinference") && (
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Voice Provider
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
              {selectedProvider === "local" && (
                <button
                  type="button"
                  onClick={() => {
                    updateSetting("VOICE_PROVIDER", "disabled");
                    updateSetting("TTS_PROVIDER", "disabled");
                  }}
                  className={`p-3 rounded-xl border text-left transition-all ${isVoiceDisabled
                    ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                    : "border-border bg-surface-elevated hover:bg-surface-hover text-content-primary"
                    }`}
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold">
                    <VolumeX className="w-4 h-4 text-accent" />
                    <span>Disabled (100% Offline RAG)</span>
                  </div>
                  <div className="text-[10px] text-content-muted mt-1">
                    Zero cloud keys required. Pure text.
                  </div>
                </button>
              )}

              <button
                type="button"
                onClick={() => {
                  updateSetting("VOICE_PROVIDER", "openai");
                  updateSetting("TTS_PROVIDER", "openai");
                  updateSetting("TTS_MODEL", "tts-1");
                }}
                className={`p-3 rounded-xl border text-left transition-all ${effectiveVoiceProvider === "openai"
                  ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                  : "border-border bg-surface-elevated hover:bg-surface-hover text-content-primary"
                  }`}
              >
                <div className="text-xs font-bold">OpenAI TTS</div>
                <div className="text-[10px] text-content-muted mt-0.5">
                  TTS-1 with alloy, echo, nova personas
                </div>
              </button>

              <button
                type="button"
                onClick={() => {
                  updateSetting("VOICE_PROVIDER", "gemini");
                  updateSetting("TTS_PROVIDER", "gemini");
                  updateSetting("TTS_MODEL", "gemini-3.8-flash-lite-tts");
                }}
                className={`p-3 rounded-xl border text-left transition-all ${effectiveVoiceProvider === "gemini"
                  ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                  : "border-border bg-surface-elevated hover:bg-surface-hover text-content-primary"
                  }`}
              >
                <div className="text-xs font-bold">Google Gemini Live TTS</div>
                <div className="text-[10px] text-content-muted mt-0.5">
                  High-fidelity multilingual audio
                </div>
              </button>

              <button
                type="button"
                onClick={() => {
                  updateSetting("VOICE_PROVIDER", "openrouter");
                  updateSetting("TTS_PROVIDER", "openrouter");
                  updateSetting("TTS_MODEL", "elevenlabs/eleven-v4-turbo");
                }}
                className={`p-3 rounded-xl border text-left transition-all ${effectiveVoiceProvider === "openrouter"
                  ? "border-accent bg-accent/10 ring-1 ring-accent text-accent font-semibold"
                  : "border-border bg-surface-elevated hover:bg-surface-hover text-content-primary"
                  }`}
              >
                <div className="text-xs font-bold">OpenRouter Audio</div>
                <div className="text-[10px] text-content-muted mt-0.5">
                  ElevenLabs v4 turbo & open voices
                </div>
              </button>
            </div>
          </div>
        )}

        {isVoiceDisabled ? (
          <div className="p-4 rounded-xl bg-accent/5 border border-accent/20 flex items-start gap-3">
            <VolumeX className="w-5 h-5 text-accent shrink-0 mt-0.5" />
            <div className="text-xs text-content-secondary leading-relaxed">
              <span className="font-semibold text-content-primary block">
                Voice disabled — running 100% offline text RAG (no cloud API keys required)
              </span>
              Prompts and document queries run entirely locally via loopback and streaming markdown text.
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                Selected TTS Model
              </label>

              <select
                value={activeTtsModel}
                onChange={(e) => updateSetting("TTS_MODEL", e.target.value)}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
              >
                {ttsModels.length > 0 ? (
                  ttsModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name || m.id}
                    </option>
                  ))
                ) : (
                  <option value="default">Loading available TTS models...</option>
                )}
              </select>
            </div>

            <div className="p-3 rounded-xl bg-surface-elevated border border-border flex items-center gap-3">
              <Volume2 className="w-5 h-5 text-accent shrink-0" />
              <div className="text-xs text-content-muted leading-relaxed">
                TTS models dictate available voices. Selecting a model updates the language bindings below.
              </div>
            </div>
          </div>
        )}
      </section>

      {/* SECTION 5: Multilingual Voice Personas (Hidden when Voice is Disabled) */}
      {!isVoiceDisabled && (
        <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-6">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-accent text-white flex items-center justify-center text-xs font-bold">
                5 & 6
              </span>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-content-primary">
                  Multilingual Voice Personas (EN, AR, HI)
                </h2>
                {isFetchingVoices && (
                  <RefreshCw className="w-3 h-3 animate-spin text-accent" />
                )}
              </div>
            </div>
            <span className="text-xs text-content-muted">
              Step 5 & 6 of 6
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {/* English Voice */}
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-content-primary flex items-center gap-1.5">
                  <Globe2 className="w-3.5 h-3.5 text-accent" />
                  English Voice
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface border border-border text-content-muted">
                  en
                </span>
              </div>

              <select
                value={settings["TTS_VOICE_EN"] || settings["TTS_VOICE"] || ""}
                onChange={(e) => {
                  const v = e.target.value;
                  updateSetting("TTS_VOICE_EN", v);
                  updateSetting("TTS_VOICE", v);
                }}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
              >
                <option value="">Select English Voice...</option>
                {availableVoices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name || v.id} {v.gender ? `(${v.gender})` : ""}
                  </option>
                ))}
              </select>

              {(settings["TTS_VOICE_EN"] || settings["TTS_VOICE"]) && (
                <button
                  type="button"
                  onClick={() => handlePlayVoice(settings["TTS_VOICE_EN"] || settings["TTS_VOICE"])}
                  className="w-full flex items-center justify-center gap-2 px-3 py-1.5 bg-surface hover:bg-surface-hover border border-border rounded-lg text-xs font-medium text-content-primary transition-colors"
                >
                  {playingVoiceId === (settings["TTS_VOICE_EN"] || settings["TTS_VOICE"]) ? (
                    <>
                      <Square className="w-3 h-3 text-accent fill-accent" />
                      <span>Stop Preview</span>
                    </>
                  ) : (
                    <>
                      <Play className="w-3 h-3 text-accent fill-accent" />
                      <span>Audition English Voice</span>
                    </>
                  )}
                </button>
              )}
            </div>

            {/* Arabic Voice */}
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-content-primary flex items-center gap-1.5">
                  <Globe2 className="w-3.5 h-3.5 text-accent" />
                  Arabic Voice
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface border border-border text-content-muted">
                  ar
                </span>
              </div>

              <select
                value={settings["TTS_VOICE_AR"] || ""}
                onChange={(e) => updateSetting("TTS_VOICE_AR", e.target.value)}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
              >
                <option value="">Select Arabic Voice...</option>
                {availableVoices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name || v.id} {v.gender ? `(${v.gender})` : ""}
                  </option>
                ))}
              </select>

              {settings["TTS_VOICE_AR"] && (
                <button
                  type="button"
                  onClick={() => handlePlayVoice(settings["TTS_VOICE_AR"])}
                  className="w-full flex items-center justify-center gap-2 px-3 py-1.5 bg-surface hover:bg-surface-hover border border-border rounded-lg text-xs font-medium text-content-primary transition-colors"
                >
                  {playingVoiceId === settings["TTS_VOICE_AR"] ? (
                    <>
                      <Square className="w-3 h-3 text-accent fill-accent" />
                      <span>Stop Preview</span>
                    </>
                  ) : (
                    <>
                      <Play className="w-3 h-3 text-accent fill-accent" />
                      <span>Audition Arabic Voice</span>
                    </>
                  )}
                </button>
              )}
            </div>

            {/* Hindi Voice */}
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-content-primary flex items-center gap-1.5">
                  <Globe2 className="w-3.5 h-3.5 text-accent" />
                  Hindi / Hinglish Voice
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface border border-border text-content-muted">
                  hi
                </span>
              </div>

              <select
                value={settings["TTS_VOICE_HI"] || settings["TTS_HINGLISH_VOICE"] || ""}
                onChange={(e) => {
                  updateSetting("TTS_VOICE_HI", e.target.value);
                  updateSetting("TTS_HINGLISH_VOICE", e.target.value);
                }}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
              >
                <option value="">Select Hindi Voice...</option>
                {availableVoices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name || v.id} {v.gender ? `(${v.gender})` : ""}
                  </option>
                ))}
              </select>

              {(settings["TTS_VOICE_HI"] || settings["TTS_HINGLISH_VOICE"]) && (
                <button
                  type="button"
                  onClick={() => handlePlayVoice(settings["TTS_VOICE_HI"] || settings["TTS_HINGLISH_VOICE"])}
                  className="w-full flex items-center justify-center gap-2 px-3 py-1.5 bg-surface hover:bg-surface-hover border border-border rounded-lg text-xs font-medium text-content-primary transition-colors"
                >
                  {playingVoiceId === (settings["TTS_VOICE_HI"] || settings["TTS_HINGLISH_VOICE"]) ? (
                    <>
                      <Square className="w-3 h-3 text-accent fill-accent" />
                      <span>Stop Preview</span>
                    </>
                  ) : (
                    <>
                      <Play className="w-3 h-3 text-accent fill-accent" />
                      <span>Audition Hindi Voice</span>
                    </>
                  )}
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {/* SECTION 6: Agent Identity, Personality & Speaking Style */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-6">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <UserCheck className="w-4 h-4 text-accent" />
            <h2 className="text-sm font-semibold text-content-primary">
              Agent Identity & Speaking Style
            </h2>
          </div>
          <span className="text-xs text-content-muted">Personality & Tone</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Agent Name
            </label>
            <input
              type="text"
              value={settings["AGENT_NAME"] || ""}
              onChange={(e) => updateSetting("AGENT_NAME", e.target.value)}
              placeholder="Apex"
              className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
            />
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Agent Description / Role
            </label>
            <input
              type="text"
              value={settings["AGENT_DESCRIPTION"] || ""}
              onChange={(e) => updateSetting("AGENT_DESCRIPTION", e.target.value)}
              placeholder="an enterprise AI voice assistant"
              className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
            />
          </div>
        </div>

        <div className="space-y-2">
          <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
            Speaking Style
          </label>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
            {SPEAKING_STYLES.map((st) => {
              const isSelected = (settings["SPEAKING_STYLE"] || "Friendly").toLowerCase() === st.id.toLowerCase();
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => updateSetting("SPEAKING_STYLE", st.id)}
                  className={`p-3 rounded-xl border text-left transition-all ${isSelected
                    ? "bg-accent/10 border-accent text-accent font-semibold shadow-sm"
                    : "bg-surface-elevated hover:bg-surface-hover border-border text-content-primary"
                    }`}
                >
                  <div className="text-xs font-semibold">{st.label}</div>
                  <div className="text-[11px] text-content-muted mt-0.5 line-clamp-1">{st.desc}</div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* SECTION 7: Agent Behavior & Custom System Prompt */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-6">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-accent" />
            <h2 className="text-sm font-semibold text-content-primary">
              Agent Behavior & Custom System Prompt
            </h2>
          </div>
          <button
            type="button"
            onClick={handleResetAgentPrompt}
            className="flex items-center gap-1.5 text-xs text-content-muted hover:text-error transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset to Factory Defaults</span>
          </button>
        </div>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Initial Voice Greeting Instructions
            </label>
            <input
              type="text"
              value={settings["AGENT_GREETING"] || ""}
              onChange={(e) => updateSetting("AGENT_GREETING", e.target.value)}
              placeholder="Hello! How can I help you today?"
              className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
            />
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
              Custom Behavior & Tone Instructions
            </label>
            <textarea
              rows={2}
              value={settings["AGENT_BEHAVIOR_INSTRUCTIONS"] || ""}
              onChange={(e) => updateSetting("AGENT_BEHAVIOR_INSTRUCTIONS", e.target.value)}
              placeholder="e.g., Focus on customer satisfaction, avoid technical jargon, provide reassuring guidance."
              className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm text-content-primary focus:border-accent transition-colors"
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
                Custom System Agent Prompt
              </label>
              <button
                type="button"
                onClick={() => setShowPromptPreview(!showPromptPreview)}
                className="text-xs text-accent hover:underline flex items-center gap-1"
              >
                {showPromptPreview ? (
                  <>
                    <span>Hide Final Assembled Prompt</span>
                    <ChevronUp className="w-3.5 h-3.5" />
                  </>
                ) : (
                  <>
                    <span>Preview Final Assembled Prompt</span>
                    <ChevronDown className="w-3.5 h-3.5" />
                  </>
                )}
              </button>
            </div>

            <textarea
              rows={4}
              value={settings["CUSTOM_SYSTEM_PROMPT"] || ""}
              onChange={(e) => updateSetting("CUSTOM_SYSTEM_PROMPT", e.target.value)}
              placeholder="Add your organization's specific instructions, domain guidelines, or response boundaries..."
              className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary focus:border-accent transition-colors"
            />
          </div>

          {showPromptPreview && (
            <div className="p-4 rounded-xl bg-surface-elevated border border-border space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-content-secondary">
                <Shield className="w-3.5 h-3.5 text-accent" />
                <span>Runtime Live Prompt Preview (with Core Inviolable Safety Guards)</span>
              </div>
              <pre className="p-3 rounded-lg bg-surface border border-border text-xs font-mono text-content-primary whitespace-pre-wrap leading-relaxed max-h-64 overflow-y-auto">
                {compiledPromptPreview}
              </pre>
            </div>
          )}

          <div className="p-3.5 rounded-xl bg-accent/5 border border-accent/20 flex items-start gap-3">
            <Shield className="w-4 h-4 text-accent mt-0.5 shrink-0" />
            <div className="text-xs text-content-secondary leading-relaxed">
              <span className="font-semibold text-content-primary">Inviolable Guardrails Active: </span>
              Fail-closed retrieval grounding, internal citation tracking tags <code className="font-mono text-accent">[chunk_id]</code>, strict single-mode language mirroring (EN, Roman Hinglish, Arabic), and 1-2 sentence voice brevity (&lt;30 words) are strictly preserved across all customizations.
            </div>
          </div>
        </div>
      </section>

      {/* STICKY BOTTOM PIPELINE BAR */}
      <div className="fixed bottom-0 left-0 right-0 z-30 bg-surface/95 backdrop-blur-md border-t border-border shadow-modal py-3 px-4 sm:px-8">
        <div className="max-w-5xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-content-muted">
            <span className="w-2 h-2 rounded-full bg-accent animate-pulse" />
            <span>Active Pipeline Flow:</span>
          </div>

          <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-content-primary">
            {selectedProvider === "local" ? (
              isVoiceDisabled ? (
                <>
                  <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                    Text Input
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-accent" />
                  <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                    Local RAG (Qdrant + BM25 + Reranker)
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-accent" />
                  <span className="px-2 py-0.5 rounded bg-accent/10 border border-accent/20 text-accent font-semibold">
                    Local LLM ({activeLocalModel})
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
                    LLM (local:{activeLocalModel})
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-accent" />
                  <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                    TTS ({effectiveVoiceProvider})
                  </span>
                </>
              )
            ) : (
              <>
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  STT ({selectedProvider})
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  RAG (Qdrant)
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-accent/10 border border-accent/20 text-accent font-semibold">
                  LLM ({selectedProvider}:{settings["LLM_CHAT_MODEL"] || "default"})
                </span>
                <ArrowRight className="w-3.5 h-3.5 text-accent" />
                <span className="px-2 py-0.5 rounded bg-surface border border-border text-content-secondary">
                  TTS ({selectedProvider} / {settings["TTS_VOICE_EN"] || "Puck"})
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
