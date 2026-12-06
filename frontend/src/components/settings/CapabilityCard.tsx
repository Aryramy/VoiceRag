"use client";

import React, { useState, useEffect } from "react";
import {
  Cpu,
  Mic,
  Volume2,
  Database,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Zap,
  Key,
  ShieldCheck,
  ExternalLink,
  ChevronDown
} from "lucide-react";
import { CapabilityType, ProviderSummary, DiscoveredModel, TestConnectionResult } from "./types";
import { authFetch } from "@/lib/apiClient";

interface CapabilityCardProps {
  capability: CapabilityType;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  description: string;
  providerKey: string;
  modelKey: string;
  fastModelKey?: string;
  baseUrlKey?: string;
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
  providers: ProviderSummary[];
  activeCollectionDim?: number;
}

export const CapabilityCard: React.FC<CapabilityCardProps> = ({
  capability,
  title,
  icon: Icon,
  description,
  providerKey,
  modelKey,
  fastModelKey,
  baseUrlKey,
  formSettings,
  originalSettings,
  onFieldChange,
  providers,
  activeCollectionDim = 384,
}) => {
  const currentProviderId = (formSettings[providerKey] || "").toLowerCase().replace("_", "").replace("-", "");
  
  // Filter providers that support this capability
  const matchingProviders = providers.filter((p) =>
    p.capabilities.includes(capability)
  );

  const selectedProvider = matchingProviders.find(
    (p) => p.id.toLowerCase().replace("_", "").replace("-", "") === currentProviderId
  ) || matchingProviders[0];

  const effectiveProviderId = selectedProvider?.id || "gemini";

  const [models, setModels] = useState<DiscoveredModel[]>([]);
  const [loadingModels, setLoadingModels] = useState<boolean>(false);
  const [showKeyOverride, setShowKeyOverride] = useState<boolean>(false);
  const [testResult, setTestResult] = useState<TestConnectionResult>({ status: "idle" });

  // Fetch models dynamically whenever provider changes
  useEffect(() => {
    let isMounted = true;
    async function loadModels() {
      setLoadingModels(true);
      try {
        const res = await fetch(`/api/providers/${effectiveProviderId}/models?capability=${capability}`);
        if (res.ok) {
          const data = await res.json();
          if (isMounted) {
            const fetchedModels: DiscoveredModel[] = data.models || [];
            setModels(fetchedModels);

            // Auto-align selected model if current selection is invalid for this provider
            const currentSelected = formSettings[modelKey];
            if (fetchedModels.length > 0 && (!currentSelected || !fetchedModels.some((m) => m.id === currentSelected))) {
              onFieldChange(modelKey, fetchedModels[0].id);
            }
            if (fastModelKey) {
              const currentFast = formSettings[fastModelKey];
              if (fetchedModels.length > 0 && (!currentFast || !fetchedModels.some((m) => m.id === currentFast))) {
                onFieldChange(fastModelKey, fetchedModels[0].id);
              }
            }
          }
        }
      } catch (err) {
        console.error("Failed to load models for", effectiveProviderId, err);
      } finally {
        if (isMounted) setLoadingModels(false);
      }
    }
    loadModels();
    return () => {
      isMounted = false;
    };
  }, [effectiveProviderId, capability]);

  // Selected model
  const selectedModelId = formSettings[modelKey] || "";
  const currentModelMeta = models.find((m) => m.id === selectedModelId);

  // Check if provider has key in vault
  const authEnvKey = selectedProvider?.auth_env || "";
  const keyInForm = authEnvKey ? formSettings[authEnvKey] : "";
  const isKeyMasked = !keyInForm || keyInForm.includes("...") || keyInForm.includes("*");
  const hasConfiguredKey =
    selectedProvider?.requires_key === false ||
    selectedProvider?.key_configured ||
    Boolean(keyInForm && keyInForm.trim() && !isKeyMasked);

  const maskedKeyPreview = selectedProvider?.masked_key || (keyInForm ? "sk-...****" : "");

  // Connection Test
  const handleTestConnection = async () => {
    setTestResult({ status: "running" });
    try {
      const apiKeyToSend = isKeyMasked ? undefined : (keyInForm.trim() || undefined);
      
      // Determine appropriate base URL for the active provider
      let baseUrlToSend: string | undefined = undefined;
      if (effectiveProviderId === "cheaperinference") {
        baseUrlToSend = formSettings["CHEAPER_INFERENCE_BASE_URL"] || undefined;
      } else if (effectiveProviderId === "openrouter") {
        baseUrlToSend = formSettings["OPENROUTER_BASE_URL"] || undefined;
      } else if (effectiveProviderId === "openai") {
        baseUrlToSend = formSettings["OPENAI_BASE_URL"] || undefined;
      }

      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: effectiveProviderId,
          capability,
          model: selectedModelId,
          api_key: apiKeyToSend,
          base_url: baseUrlToSend,
        }),
      });
      const data = await res.json();
      if (data.success) {
        setTestResult({
          status: "success",
          latencyMs: data.latency_ms,
          message: data.message || "Connected successfully",
        });
      } else {
        setTestResult({
          status: "error",
          latencyMs: data.latency_ms,
          message: data.message || "Test connection failed",
        });
      }
    } catch (e: any) {
      setTestResult({
        status: "error",
        message: e.message || "Connection test failed",
      });
    }
  };

  // Dimension mismatch warning for Embeddings
  const isDimensionMismatch =
    capability === "embedding" &&
    currentModelMeta?.dimensions &&
    currentModelMeta.dimensions !== activeCollectionDim;

  return (
    <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg shadow-black/40 hover:border-slate-700/80 transition-all flex flex-col justify-between">
      <div>
        {/* Card Header */}
        <div className="flex items-center justify-between pb-3 mb-4 border-b border-slate-800/60">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
              <Icon className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white tracking-wide">{title}</h3>
              <p className="text-xs text-slate-400">{description}</p>
            </div>
          </div>
          <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700">
            {providerKey}
          </span>
        </div>

        {/* Step A: Provider Selector */}
        <div className="space-y-3 mb-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Provider Engine
            </label>
            <div className="relative">
              <select
                value={effectiveProviderId}
                onChange={(e) => {
                  onFieldChange(providerKey, e.target.value);
                  // Auto-select first model if available
                  const prov = matchingProviders.find((p) => p.id === e.target.value);
                  if (prov?.active_selection?.[capability]?.model) {
                    onFieldChange(modelKey, prov.active_selection[capability].model);
                  }
                }}
                className="w-full appearance-none bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-indigo-500 focus:border-indigo-500 pr-10"
              >
                {matchingProviders.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} {p.requires_key === false ? "(100% Offline / Free)" : ""}
                  </option>
                ))}
              </select>
              <ChevronDown className="w-4 h-4 text-slate-400 absolute right-3 top-2.5 pointer-events-none" />
            </div>
          </div>

          {/* Step B: Dynamic Model Selector */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-medium text-slate-300">
                Primary Model
              </label>
              {loadingModels && (
                <span className="flex items-center gap-1 text-[11px] text-indigo-400">
                  <RefreshCw className="w-3 h-3 animate-spin" /> Querying catalog...
                </span>
              )}
            </div>
            <div className="relative">
              <select
                value={selectedModelId}
                onChange={(e) => onFieldChange(modelKey, e.target.value)}
                disabled={loadingModels}
                className="w-full appearance-none bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-indigo-500 focus:border-indigo-500 pr-10 disabled:opacity-50"
              >
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} {m.dimensions ? `(${m.dimensions}d)` : ""}
                  </option>
                ))}
                {!models.some((m) => m.id === selectedModelId) && selectedModelId && (
                  <option value={selectedModelId}>{selectedModelId} (Custom configured)</option>
                )}
              </select>
              <ChevronDown className="w-4 h-4 text-slate-400 absolute right-3 top-2.5 pointer-events-none" />
            </div>

            {/* Model Metadata Badges */}
            {currentModelMeta && (
              <div className="flex flex-wrap gap-1.5 mt-2">
                {currentModelMeta.supports_streaming && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-medium">
                    Streaming Supported
                  </span>
                )}
                {currentModelMeta.context_window && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 font-medium">
                    {(currentModelMeta.context_window / 1000).toFixed(0)}k Context Window
                  </span>
                )}
                {currentModelMeta.dimensions && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20 font-medium">
                    {currentModelMeta.dimensions} Dimensions
                  </span>
                )}
                {currentModelMeta.supported_languages?.length ? (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700 font-medium">
                    Lang: {currentModelMeta.supported_languages.join(", ").toUpperCase()}
                  </span>
                ) : null}
              </div>
            )}
          </div>

          {/* Secondary Fast/Utility Model (For LLM Orchestration) */}
          {fastModelKey && (
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Fast / Routing Model (Translation & Entity Extraction)
              </label>
              <div className="relative">
                <select
                  value={formSettings[fastModelKey] || selectedModelId}
                  onChange={(e) => onFieldChange(fastModelKey, e.target.value)}
                  className="w-full appearance-none bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-indigo-500 focus:border-indigo-500 pr-10"
                >
                  {models.map((m) => (
                    <option key={`fast-${m.id}`} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
                <ChevronDown className="w-4 h-4 text-slate-400 absolute right-3 top-2.5 pointer-events-none" />
              </div>
            </div>
          )}

          {/* Step C: Smart Shared API Key Field */}
          {selectedProvider?.requires_key !== false && (
            <div className="mt-3 pt-3 border-t border-slate-800/60">
              {hasConfiguredKey && !showKeyOverride ? (
                <div className="flex items-center justify-between p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    <div>
                      <p className="text-xs font-medium text-emerald-300">
                        Shared Vault Key Active
                      </p>
                      <p className="text-[11px] font-mono text-emerald-400/80">
                        {maskedKeyPreview || "Key Verified"} ({authEnvKey})
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowKeyOverride(true)}
                    className="text-xs text-indigo-400 hover:text-indigo-300 underline font-medium"
                  >
                    Change Key
                  </button>
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-medium text-slate-300">
                      {selectedProvider?.name} API Key ({authEnvKey})
                    </label>
                    {hasConfiguredKey && (
                      <button
                        type="button"
                        onClick={() => setShowKeyOverride(false)}
                        className="text-[11px] text-slate-400 hover:text-slate-200"
                      >
                        Keep Shared Key
                      </button>
                    )}
                  </div>
                  <input
                    type="password"
                    placeholder="Enter API key (e.g. sk-... or AIza...)"
                    value={formSettings[authEnvKey] || ""}
                    onChange={(e) => onFieldChange(authEnvKey, e.target.value)}
                    className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 font-mono"
                  />
                </div>
              )}
            </div>
          )}

          {/* Base URL Override if provider is CheaperInference or custom */}
          {baseUrlKey && effectiveProviderId === "cheaperinference" && (
            <div className="mt-2">
              <label className="block text-xs font-medium text-slate-300 mb-1">
                Proxy Base URL ({baseUrlKey})
              </label>
              <input
                type="text"
                value={formSettings[baseUrlKey] || "https://api.cheaperinference.com/v1"}
                onChange={(e) => onFieldChange(baseUrlKey, e.target.value)}
                className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-xs text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>
          )}

          {/* Dimension Mismatch Warning Banner */}
          {isDimensionMismatch && (
            <div className="mt-3 p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <p className="text-xs font-semibold text-amber-300">
                  Embedding Dimension Change ({activeCollectionDim}d → {currentModelMeta?.dimensions}d)
                </p>
                <p className="text-[11px] text-amber-400/90 mt-0.5">
                  Saving will require a Blue-Green collection migration to prevent vector corruption.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Step D: Card Footer & Test Connection Button */}
      <div className="mt-4 pt-3 border-t border-slate-800/80 flex items-center justify-between">
        <button
          type="button"
          onClick={handleTestConnection}
          disabled={testResult.status === "running"}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 border border-slate-700 transition-colors disabled:opacity-50"
        >
          {testResult.status === "running" ? (
            <>
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-indigo-400" />
              Testing...
            </>
          ) : (
            <>
              <Zap className="w-3.5 h-3.5 text-amber-400" />
              Test Connection
            </>
          )}
        </button>

        {testResult.status === "success" && (
          <span className="flex items-center gap-1.5 text-xs text-emerald-400 font-medium">
            <CheckCircle2 className="w-3.5 h-3.5" />
            Connected ({testResult.latencyMs}ms)
          </span>
        )}

        {testResult.status === "error" && (
          <span className="flex items-center gap-1.5 text-xs text-rose-400 font-medium max-w-[200px] truncate" title={testResult.message}>
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            {testResult.message}
          </span>
        )}
      </div>
    </div>
  );
};
