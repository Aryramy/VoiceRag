"use client";

import React, { useState } from "react";
import {
  Cpu,
  Mic,
  Volume2,
  Database,
  Lock,
  Eye,
  EyeOff,
  ShieldCheck,
  ChevronDown,
  ChevronUp,
  Sparkles
} from "lucide-react";
import { CapabilityCard } from "./CapabilityCard";
import { ProviderSummary } from "./types";

interface ProvidersModelsTabProps {
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
  providers: ProviderSummary[];
  activeCollectionDim?: number;
}

export const ProvidersModelsTab: React.FC<ProvidersModelsTabProps> = ({
  formSettings,
  originalSettings,
  onFieldChange,
  providers,
  activeCollectionDim = 384,
}) => {
  const [showVault, setShowVault] = useState<boolean>(true);
  const [revealedKeys, setRevealedKeys] = useState<Record<string, boolean>>({});

  const toggleReveal = (key: string) => {
    setRevealedKeys((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const vaultKeys = [
    {
      key: "GEMINI_API_KEY",
      label: "Google Gemini API Key",
      provider: "Google Gemini",
      powers: "LLM Orchestration, Live STT, Native TTS, Embeddings",
    },
    {
      key: "OPENAI_API_KEY",
      label: "OpenAI API Key",
      provider: "OpenAI",
      powers: "GPT-4o, Whisper STT, OpenAI TTS, text-embedding-3",
    },
    {
      key: "OPENROUTER_API_KEY",
      label: "OpenRouter API Key",
      provider: "OpenRouter",
      powers: "Llama 3.1, Claude 3.5, ElevenLabs TTS, Fallback Routing",
    },
    {
      key: "CHEAPER_INFERENCE_API_KEY",
      label: "CheaperInference API Key",
      provider: "CheaperInference",
      powers: "DeepSeek V4 Flash, Buffered TTS Proxy, Low-Latency Cascade",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Tab Banner */}
      <div className="bg-gradient-to-r from-indigo-900/40 via-purple-900/20 to-slate-900/60 border border-indigo-500/20 rounded-xl p-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-indigo-500/20 text-indigo-400">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">Unified AI Provider Grid</h2>
            <p className="text-xs text-slate-400">
              Select and test independent providers for reasoning, speech, and embeddings with centralized credentials.
            </p>
          </div>
        </div>
      </div>

      {/* 4-Capability Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Card 1: LLM Orchestration */}
        <CapabilityCard
          capability="llm"
          title="LLM Orchestration & Reasoning"
          icon={Cpu}
          description="Primary dialogue engine and conversational reasoning"
          providerKey="LLM_PROVIDER"
          modelKey="GEMINI_CHAT_MODEL"
          fastModelKey="GEMINI_FAST_MODEL"
          baseUrlKey="CHEAPER_INFERENCE_BASE_URL"
          formSettings={formSettings}
          originalSettings={originalSettings}
          onFieldChange={onFieldChange}
          providers={providers}
          activeCollectionDim={activeCollectionDim}
        />

        {/* Card 2: Speech-to-Text */}
        <CapabilityCard
          capability="stt"
          title="Speech-to-Text (STT)"
          icon={Mic}
          description="Real-time WebRTC audio transcription & romanization"
          providerKey="STT_PROVIDER"
          modelKey="GEMINI_STT_MODEL"
          baseUrlKey="STT_BASE_URL"
          formSettings={formSettings}
          originalSettings={originalSettings}
          onFieldChange={onFieldChange}
          providers={providers}
          activeCollectionDim={activeCollectionDim}
        />

        {/* Card 3: Text-to-Speech */}
        <CapabilityCard
          capability="tts"
          title="Text-to-Speech (TTS)"
          icon={Volume2}
          description="Low-latency voice synthesis & multilingual persona output"
          providerKey="TTS_PROVIDER"
          modelKey="GEMINI_TTS_MODEL"
          baseUrlKey="CHEAPER_INFERENCE_BASE_URL"
          formSettings={formSettings}
          originalSettings={originalSettings}
          onFieldChange={onFieldChange}
          providers={providers}
          activeCollectionDim={activeCollectionDim}
        />

        {/* Card 4: Vector Embeddings */}
        <CapabilityCard
          capability="embedding"
          title="Vector Embeddings & Retrieval"
          icon={Database}
          description="Dense vector generation for Qdrant hybrid retrieval"
          providerKey="EMBEDDING_PROVIDER"
          modelKey="EMBEDDING_MODEL"
          formSettings={formSettings}
          originalSettings={originalSettings}
          onFieldChange={onFieldChange}
          providers={providers}
          activeCollectionDim={activeCollectionDim}
        />
      </div>

      {/* Shared Credential Vault Drawer */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl overflow-hidden shadow-lg">
        <button
          type="button"
          onClick={() => setShowVault(!showVault)}
          className="w-full px-5 py-4 flex items-center justify-between hover:bg-slate-800/40 transition-colors text-left"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
              <Lock className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-white">Shared Credential Vault</h3>
              <p className="text-xs text-slate-400">
                Credentials entered here automatically power LLM, STT, and TTS across the application without re-entry.
              </p>
            </div>
          </div>
          {showVault ? (
            <ChevronUp className="w-4 h-4 text-slate-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-slate-400" />
          )}
        </button>

        {showVault && (
          <div className="p-5 pt-2 border-t border-slate-800/60 grid grid-cols-1 md:grid-cols-2 gap-4">
            {vaultKeys.map((item) => {
              const val = formSettings[item.key] || "";
              const isSet = Boolean(val && val.trim());
              const isRevealed = revealedKeys[item.key];

              return (
                <div
                  key={item.key}
                  className="bg-slate-900/80 border border-slate-800 rounded-lg p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="text-xs font-semibold text-slate-200">{item.label}</span>
                      <p className="text-[10px] text-slate-500">{item.powers}</p>
                    </div>
                    {isSet ? (
                      <span className="flex items-center gap-1 text-[11px] text-emerald-400 font-medium">
                        <ShieldCheck className="w-3 h-3" /> Configured
                      </span>
                    ) : (
                      <span className="text-[11px] text-amber-400/80 font-medium">Unset</span>
                    )}
                  </div>

                  <div className="relative flex items-center">
                    <input
                      type={isRevealed ? "text" : "password"}
                      value={val}
                      placeholder={`Enter ${item.provider} API key...`}
                      onChange={(e) => onFieldChange(item.key, e.target.value)}
                      className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-white placeholder-slate-600 font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500 pr-10"
                    />
                    <button
                      type="button"
                      onClick={() => toggleReveal(item.key)}
                      className="absolute right-2.5 text-slate-400 hover:text-slate-200 transition-colors"
                    >
                      {isRevealed ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
