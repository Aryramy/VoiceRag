"use client";

import React from "react";
import { Layers, Zap, ArrowRight, ShieldCheck, Cpu } from "lucide-react";

interface AutoRouterTabProps {
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
}

export const AutoRouterTab: React.FC<AutoRouterTabProps> = ({
  formSettings,
  originalSettings,
  onFieldChange,
}) => {
  const currentMode = formSettings["ROUTING_MODE"] || "smart_router";

  return (
    <div className="space-y-6">
      {/* Tab Banner */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg">
        <div className="flex items-center gap-3 mb-2">
          <div className="p-2.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
            <Layers className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-white">Smart Auto Router & Cascade Fallback</h2>
            <p className="text-xs text-slate-400">
              Configure intelligent multi-tier LLM failover, rate-limit protection, and latency optimization.
            </p>
          </div>
        </div>
      </div>

      {/* Routing Mode Radio Selector */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <h3 className="text-sm font-semibold text-white">Routing Strategy</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {/* Option 1: Smart Auto Router */}
          <div
            onClick={() => onFieldChange("ROUTING_MODE", "smart_router")}
            className={`cursor-pointer rounded-xl p-4 border transition-all ${
              currentMode === "smart_router"
                ? "bg-indigo-600/15 border-indigo-500 shadow-md shadow-indigo-500/10"
                : "bg-slate-900/60 border-slate-800 hover:border-slate-700"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold text-white">Smart Auto Router</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-medium">
                Recommended
              </span>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Autonomous 4-tier application cascade with zero user-perceived downtime and instant fallback.
            </p>
          </div>

          {/* Option 2: Manual Selection */}
          <div
            onClick={() => onFieldChange("ROUTING_MODE", "manual")}
            className={`cursor-pointer rounded-xl p-4 border transition-all ${
              currentMode === "manual"
                ? "bg-indigo-600/15 border-indigo-500 shadow-md shadow-indigo-500/10"
                : "bg-slate-900/60 border-slate-800 hover:border-slate-700"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold text-white">Strict Manual Selection</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 font-medium">
                Direct
              </span>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Always executes the exact model chosen in the AI Providers & Models tab without failover.
            </p>
          </div>

          {/* Option 3: OpenRouter Auto */}
          <div
            onClick={() => onFieldChange("ROUTING_MODE", "openrouter_auto")}
            className={`cursor-pointer rounded-xl p-4 border transition-all ${
              currentMode === "openrouter_auto"
                ? "bg-indigo-600/15 border-indigo-500 shadow-md shadow-indigo-500/10"
                : "bg-slate-900/60 border-slate-800 hover:border-slate-700"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold text-white">OpenRouter Algorithmic</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 font-medium">
                Upstream
              </span>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Delegates dynamic provider routing to OpenRouter's auto load balancer and provider ranking.
            </p>
          </div>
        </div>
      </div>

      {/* 4-Tier Application Cascade Flowchart */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <h3 className="text-sm font-semibold text-white flex items-center gap-2">
          <Zap className="w-4 h-4 text-amber-400" /> 4-Tier Application Cascade Cascade Flow
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1">
            <span className="text-[10px] font-mono font-semibold text-indigo-400">TIER 1 (PRIMARY)</span>
            <h4 className="text-xs font-semibold text-white">Google Gemini 3.1 Flash-Lite</h4>
            <p className="text-[11px] text-slate-400">Native sub-400ms inference with multilingual audio comprehension.</p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1">
            <span className="text-[10px] font-mono font-semibold text-sky-400">TIER 2 (FAILOVER)</span>
            <h4 className="text-xs font-semibold text-white">OpenRouter / OpenAI</h4>
            <p className="text-[11px] text-slate-400">Activates on 429 quota exhaustion or transient upstream error.</p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1">
            <span className="text-[10px] font-mono font-semibold text-amber-400">TIER 3 (TERTIARY)</span>
            <h4 className="text-xs font-semibold text-white">CheaperInference DeepSeek</h4>
            <p className="text-[11px] text-slate-400">High-throughput, ultra low-cost failover endpoint.</p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1">
            <span className="text-[10px] font-mono font-semibold text-emerald-400">TIER 4 (ABSTENTION)</span>
            <h4 className="text-xs font-semibold text-white">Localized Strict Fallback</h4>
            <p className="text-[11px] text-slate-400">Polite multilingual abstention response (EN, HI, AR).</p>
          </div>
        </div>
      </div>

      {/* CheaperInference Fallback Settings */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <h3 className="text-sm font-semibold text-white">CheaperInference Cascade Configuration</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              Fallback LLM Model (CHEAPER_INFERENCE_MODEL)
            </label>
            <input
              type="text"
              value={formSettings["CHEAPER_INFERENCE_MODEL"] || "deepseek-v4-flash-0731"}
              onChange={(e) => onFieldChange("CHEAPER_INFERENCE_MODEL", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              Base URL (CHEAPER_INFERENCE_BASE_URL)
            </label>
            <input
              type="text"
              value={formSettings["CHEAPER_INFERENCE_BASE_URL"] || "https://api.cheaperinference.com/v1"}
              onChange={(e) => onFieldChange("CHEAPER_INFERENCE_BASE_URL", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-sm text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>
        </div>
      </div>
    </div>
  );
};
