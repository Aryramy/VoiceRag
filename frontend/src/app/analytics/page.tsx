"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import {
  DollarSign,
  TrendingUp,
  Cpu,
  Mic,
  Volume2,
  Activity,
  Layers,
  ArrowLeft,
  RefreshCw,
  Clock,
  CheckCircle2,
  AlertTriangle,
  ChevronRight,
  X,
  FileText,
  BarChart3,
  HelpCircle
} from "lucide-react";
import { AdminGuard } from "@/components/admin/AdminGuard";
import { authFetch } from "@/lib/apiClient";

interface ModelMetric {
  model_id: string;
  provider: string;
  service_type: string;
  input_tokens: number;
  output_tokens: number;
  audio_input_tokens: number;
  audio_output_tokens: number;
  cost_usd: number;
  request_count: number;
}

interface AnalyticsOverview {
  total_cost_usd: number;
  stt_cost_usd: number;
  llm_cost_usd: number;
  tts_cost_usd: number;
  cost_per_conversation: number;
  cost_per_minute: number;
  total_conversations: number;
  total_requests: number;
  failed_requests: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cached_tokens: number;
  total_audio_input_tokens: number;
  total_audio_output_tokens: number;
  total_audio_duration_seconds: number;
  model_breakdown: ModelMetric[];
}

interface ConversationSummary {
  conversation_id: string;
  total_requests: number;
  failed_requests: number;
  total_cost_usd: number;
  stt_cost_usd: number;
  llm_cost_usd: number;
  tts_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_audio_input_tokens: number;
  total_audio_output_tokens: number;
  total_audio_duration_seconds: number;
  first_activity: string;
  last_activity: string;
}

interface ApiUsageRecord {
  id: number;
  request_id: string;
  conversation_id: string;
  service_type: string;
  provider: string;
  model_id: string;
  timestamp: string;
  input_tokens: number;
  output_tokens: number;
  cached_tokens: number;
  audio_input_tokens: number;
  audio_output_tokens: number;
  audio_duration_seconds: number;
  character_count: number;
  cost_usd: number;
  pricing_version: string;
  is_estimated: number;
  status: string;
  error_message: string | null;
  metadata_json: string;
}

export default function AnalyticsDashboardPage() {
  return (
    <AdminGuard>
      <AnalyticsDashboardInner />
    </AdminGuard>
  );
}

function AnalyticsDashboardInner() {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [drilldownRecords, setDrilldownRecords] = useState<ApiUsageRecord[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingDrilldown, setIsLoadingDrilldown] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchAnalytics = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [overviewRes, convosRes] = await Promise.all([
        authFetch("/api/analytics/overview"),
        authFetch("/api/analytics/conversations"),
      ]);

      if (!overviewRes.ok || !convosRes.ok) {
        throw new Error("Failed to fetch analytics data from backend");
      }

      const overviewData = await overviewRes.json();
      const convosData = await convosRes.json();

      setOverview(overviewData);
      setConversations(convosData.conversations || []);
    } catch (err: any) {
      console.error("Error loading analytics:", err);
      setError(err.message || "Failed to load analytics");
    } finally {
      setIsLoading(false);
    }
  };

  const openDrilldown = async (sessionId: string) => {
    setSelectedSessionId(sessionId);
    setIsLoadingDrilldown(true);
    try {
      const res = await authFetch(`/api/analytics/conversations?session_id=${encodeURIComponent(sessionId)}`);
      if (!res.ok) throw new Error("Failed to load conversation details");
      const data = await res.json();
      setDrilldownRecords(data.records || []);
    } catch (err: any) {
      console.error("Error loading conversation records:", err);
      setDrilldownRecords([]);
    } finally {
      setIsLoadingDrilldown(false);
    }
  };

  useEffect(() => {
    fetchAnalytics();
  }, []);

  const totalCost = overview?.total_cost_usd || 0;
  const llmCost = overview?.llm_cost_usd || 0;
  const sttCost = overview?.stt_cost_usd || 0;
  const ttsCost = overview?.tts_cost_usd || 0;

  return (
    <main className="flex flex-col min-h-screen p-4 sm:p-8 relative overflow-hidden bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-slate-900 via-slate-950 to-black text-slate-100">
      {/* Background ambient lighting */}
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none" />

      {/* Header */}
      <header className="w-full max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between border-b border-slate-800/80 pb-5 mb-6 gap-4 z-10">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="p-2 rounded-xl bg-slate-900 border border-slate-800 hover:border-slate-700 text-slate-300 hover:text-white transition flex items-center gap-1.5 text-xs"
            title="Back to Workspace"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Workspace</span>
          </Link>
          <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-emerald-500 to-indigo-500 flex items-center justify-center shadow-lg shadow-emerald-500/20">
            <BarChart3 className="w-4 h-4 text-slate-950" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-slate-100 tracking-tight flex items-center gap-2">
              Usage & Cost Analytics
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
                Live Pricing (2026-03-v1)
              </span>
            </h1>
            <p className="text-xs text-slate-400">
              Provider-Independent Telemetry • Real-time STT, LLM & TTS Breakdown • Granular Token & Audio Tracking
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={fetchAnalytics}
            disabled={isLoading}
            className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs text-slate-300 hover:text-white transition disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      {error && (
        <div className="w-full max-w-7xl mx-auto mb-6 p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="w-full max-w-7xl mx-auto space-y-6 z-10 flex-1">
        {/* KPI Summary Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {/* Total Cost */}
          <div className="p-4 rounded-2xl bg-slate-900/80 border border-slate-800/80 shadow-sm relative overflow-hidden">
            <div className="flex items-center justify-between text-slate-400 text-xs mb-2">
              <span className="font-medium">Total Spend</span>
              <DollarSign className="w-4 h-4 text-emerald-400" />
            </div>
            <div className="text-2xl font-bold font-mono text-slate-100">
              ${totalCost.toFixed(6)}
            </div>
            <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[11px] text-slate-400">
              <span>Per Convo: <span className="font-mono text-emerald-400">${(overview?.cost_per_conversation || 0).toFixed(4)}</span></span>
              <span>Per Min: <span className="font-mono text-emerald-400">${(overview?.cost_per_minute || 0).toFixed(4)}</span></span>
            </div>
          </div>

          {/* LLM Cost */}
          <div className="p-4 rounded-2xl bg-slate-900/80 border border-slate-800/80 shadow-sm relative overflow-hidden">
            <div className="flex items-center justify-between text-slate-400 text-xs mb-2">
              <span className="font-medium">LLM Intelligence</span>
              <Cpu className="w-4 h-4 text-indigo-400" />
            </div>
            <div className="text-2xl font-bold font-mono text-indigo-300">
              ${llmCost.toFixed(6)}
            </div>
            <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[11px] text-slate-400 font-mono">
              <span>In: {(overview?.total_input_tokens || 0).toLocaleString()} tok</span>
              <span>Out: {(overview?.total_output_tokens || 0).toLocaleString()} tok</span>
            </div>
          </div>

          {/* STT Cost */}
          <div className="p-4 rounded-2xl bg-slate-900/80 border border-slate-800/80 shadow-sm relative overflow-hidden">
            <div className="flex items-center justify-between text-slate-400 text-xs mb-2">
              <span className="font-medium">Speech-to-Text (STT)</span>
              <Mic className="w-4 h-4 text-amber-400" />
            </div>
            <div className="text-2xl font-bold font-mono text-amber-300">
              ${sttCost.toFixed(6)}
            </div>
            <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[11px] text-slate-400">
              <span>Audio In Tokens:</span>
              <span className="font-mono text-amber-400">{(overview?.total_audio_input_tokens || 0).toLocaleString()}</span>
            </div>
          </div>

          {/* TTS Cost */}
          <div className="p-4 rounded-2xl bg-slate-900/80 border border-slate-800/80 shadow-sm relative overflow-hidden">
            <div className="flex items-center justify-between text-slate-400 text-xs mb-2">
              <span className="font-medium">Text-to-Speech (TTS)</span>
              <Volume2 className="w-4 h-4 text-cyan-400" />
            </div>
            <div className="text-2xl font-bold font-mono text-cyan-300">
              ${ttsCost.toFixed(6)}
            </div>
            <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[11px] text-slate-400">
              <span>Audio Output:</span>
              <span className="font-mono text-cyan-400">{(overview?.total_audio_duration_seconds || 0).toFixed(1)}s</span>
            </div>
          </div>
        </div>

        {/* Reliability & Modality Breakdown */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {/* Telemetry Stats */}
          <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
              <Activity className="w-4 h-4 text-indigo-400" />
              API Execution & Reliability
            </h3>
            <div className="grid grid-cols-2 gap-3 pt-2">
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-xs text-slate-400">Total Conversations</div>
                <div className="text-xl font-bold font-mono text-slate-200 mt-1">
                  {overview?.total_conversations || 0}
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-xs text-slate-400">API Requests</div>
                <div className="text-xl font-bold font-mono text-slate-200 mt-1">
                  {overview?.total_requests || 0}
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-xs text-slate-400">Success Rate</div>
                <div className="text-xl font-bold font-mono text-emerald-400 mt-1">
                  {overview && overview.total_requests > 0
                    ? `${(((overview.total_requests - overview.failed_requests) / overview.total_requests) * 100).toFixed(1)}%`
                    : "100%"}
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-xs text-slate-400">Failed / Retried</div>
                <div className="text-xl font-bold font-mono text-rose-400 mt-1">
                  {overview?.failed_requests || 0}
                </div>
              </div>
            </div>
          </div>

          {/* Multimodal Tokens Details */}
          <div className="lg:col-span-2 p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
              <Layers className="w-4 h-4 text-emerald-400" />
              Modality & Token Breakdown
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 pt-2">
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Prompt / Text Input</div>
                <div className="text-base font-bold font-mono text-indigo-400 mt-1">
                  {(overview?.total_input_tokens || 0).toLocaleString()} <span className="text-xs text-slate-500">tok</span>
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Candidates / Text Output</div>
                <div className="text-base font-bold font-mono text-indigo-300 mt-1">
                  {(overview?.total_output_tokens || 0).toLocaleString()} <span className="text-xs text-slate-500">tok</span>
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Cached Prompt Tokens</div>
                <div className="text-base font-bold font-mono text-emerald-400 mt-1">
                  {(overview?.total_cached_tokens || 0).toLocaleString()} <span className="text-xs text-slate-500">tok</span>
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Audio Input Modality</div>
                <div className="text-base font-bold font-mono text-amber-400 mt-1">
                  {(overview?.total_audio_input_tokens || 0).toLocaleString()} <span className="text-xs text-slate-500">tok</span>
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Audio Output Modality</div>
                <div className="text-base font-bold font-mono text-cyan-400 mt-1">
                  {(overview?.total_audio_output_tokens || 0).toLocaleString()} <span className="text-xs text-slate-500">tok</span>
                </div>
              </div>
              <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800/80">
                <div className="text-[11px] text-slate-400">Total Audio Synthesized</div>
                <div className="text-base font-bold font-mono text-cyan-300 mt-1">
                  {(overview?.total_audio_duration_seconds || 0).toFixed(1)}s <span className="text-xs text-slate-500">({((overview?.total_audio_duration_seconds || 0) / 60).toFixed(2)} min)</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Provider and Model Breakdown Table */}
        <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-indigo-400" />
              Provider & Model Cost Comparison
            </h3>
            <span className="text-[11px] text-slate-500">
              Aggregated across all system calls
            </span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-800/80">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/80 text-slate-400 uppercase font-mono text-[10px] tracking-wider border-b border-slate-800">
                <tr>
                  <th className="p-3">Provider</th>
                  <th className="p-3">Service</th>
                  <th className="p-3">Model ID</th>
                  <th className="p-3 text-right">Requests</th>
                  <th className="p-3 text-right">Input Tokens</th>
                  <th className="p-3 text-right">Output Tokens</th>
                  <th className="p-3 text-right">Audio Tokens</th>
                  <th className="p-3 text-right">Cost (USD)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {overview?.model_breakdown && overview.model_breakdown.length > 0 ? (
                  overview.model_breakdown.map((m, idx) => (
                    <tr key={`${m.provider}-${m.model_id}-${idx}`} className="hover:bg-slate-800/30 transition">
                      <td className="p-3 font-sans font-medium text-slate-300">{m.provider}</td>
                      <td className="p-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] uppercase font-semibold ${
                          m.service_type === "llm"
                            ? "bg-indigo-500/10 text-indigo-400 border border-indigo-500/20"
                            : m.service_type === "stt"
                            ? "bg-amber-500/10 text-amber-400 border border-amber-500/20"
                            : "bg-cyan-500/10 text-cyan-400 border border-cyan-500/20"
                        }`}>
                          {m.service_type}
                        </span>
                      </td>
                      <td className="p-3 text-slate-300">{m.model_id}</td>
                      <td className="p-3 text-right text-slate-400">{m.request_count}</td>
                      <td className="p-3 text-right text-slate-400">{m.input_tokens.toLocaleString()}</td>
                      <td className="p-3 text-right text-slate-400">{m.output_tokens.toLocaleString()}</td>
                      <td className="p-3 text-right text-slate-400">
                        {(m.audio_input_tokens + m.audio_output_tokens).toLocaleString()}
                      </td>
                      <td className="p-3 text-right font-bold text-emerald-400">${m.cost_usd.toFixed(6)}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="p-6 text-center text-slate-500 font-sans">
                      No provider usage recorded yet. Start a voice or chat conversation to record telemetry.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Conversation Session Drilldown Table */}
        <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-2">
              <Clock className="w-4 h-4 text-emerald-400" />
              Conversation Session Explorer
            </h3>
            <span className="text-[11px] text-slate-500">
              Click &quot;Inspect Calls&quot; to view granular provider request/response logs
            </span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-800/80">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/80 text-slate-400 uppercase font-mono text-[10px] tracking-wider border-b border-slate-800">
                <tr>
                  <th className="p-3">Session ID</th>
                  <th className="p-3">First Activity</th>
                  <th className="p-3 text-right">Requests</th>
                  <th className="p-3 text-right">Audio Duration</th>
                  <th className="p-3 text-right">LLM Cost</th>
                  <th className="p-3 text-right">STT Cost</th>
                  <th className="p-3 text-right">TTS Cost</th>
                  <th className="p-3 text-right">Total Cost</th>
                  <th className="p-3 text-center">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {conversations.length > 0 ? (
                  conversations.map((c) => (
                    <tr key={c.conversation_id} className="hover:bg-slate-800/30 transition">
                      <td className="p-3 font-medium text-slate-200 truncate max-w-[180px]" title={c.conversation_id}>
                        {c.conversation_id}
                      </td>
                      <td className="p-3 text-slate-400 text-[11px]">{c.first_activity}</td>
                      <td className="p-3 text-right text-slate-300">{c.total_requests}</td>
                      <td className="p-3 text-right text-slate-400">{c.total_audio_duration_seconds.toFixed(1)}s</td>
                      <td className="p-3 text-right text-indigo-400">${c.llm_cost_usd.toFixed(6)}</td>
                      <td className="p-3 text-right text-amber-400">${c.stt_cost_usd.toFixed(6)}</td>
                      <td className="p-3 text-right text-cyan-400">${c.tts_cost_usd.toFixed(6)}</td>
                      <td className="p-3 text-right font-bold text-emerald-400">${c.total_cost_usd.toFixed(6)}</td>
                      <td className="p-3 text-center">
                        <button
                          onClick={() => openDrilldown(c.conversation_id)}
                          className="px-2.5 py-1 rounded bg-slate-800 hover:bg-indigo-600 text-[11px] font-sans text-slate-200 hover:text-white transition"
                        >
                          Inspect Calls
                        </button>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={9} className="p-6 text-center text-slate-500 font-sans">
                      No conversation sessions found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Granular Inspection Modal */}
      {selectedSessionId && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-5xl max-h-[85vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/60">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-indigo-400" />
                <h3 className="text-sm font-bold text-slate-100">
                  Granular Provider Telemetry: <span className="font-mono text-indigo-400">{selectedSessionId}</span>
                </h3>
              </div>
              <button
                onClick={() => setSelectedSessionId(null)}
                className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-200 transition"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-4 flex-1 overflow-y-auto space-y-4">
              {isLoadingDrilldown ? (
                <div className="p-12 text-center text-slate-400 text-xs flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>Loading telemetry records...</span>
                </div>
              ) : drilldownRecords.length > 0 ? (
                <div className="overflow-x-auto rounded-xl border border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-950 text-slate-400 uppercase font-mono text-[10px] tracking-wider border-b border-slate-800">
                      <tr>
                        <th className="p-2.5">Time</th>
                        <th className="p-2.5">Type</th>
                        <th className="p-2.5">Provider / Model</th>
                        <th className="p-2.5 text-right">In Tokens</th>
                        <th className="p-2.5 text-right">Out Tokens</th>
                        <th className="p-2.5 text-right">Audio (s / tok)</th>
                        <th className="p-2.5 text-right">Cost (USD)</th>
                        <th className="p-2.5 text-center">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 font-mono text-[11px]">
                      {drilldownRecords.map((r) => (
                        <tr key={r.id} className="hover:bg-slate-800/40">
                          <td className="p-2.5 text-slate-400">{r.timestamp.split(" ")[1] || r.timestamp}</td>
                          <td className="p-2.5">
                            <span className={`px-1.5 py-0.5 rounded text-[9px] uppercase font-bold ${
                              r.service_type === "llm"
                                ? "text-indigo-400 bg-indigo-500/10"
                                : r.service_type === "stt"
                                ? "text-amber-400 bg-amber-500/10"
                                : "text-cyan-400 bg-cyan-500/10"
                            }`}>
                              {r.service_type}
                            </span>
                          </td>
                          <td className="p-2.5 text-slate-300">
                            {r.provider} / <span className="text-slate-400">{r.model_id}</span>
                          </td>
                          <td className="p-2.5 text-right text-slate-400">{r.input_tokens}</td>
                          <td className="p-2.5 text-right text-slate-400">{r.output_tokens}</td>
                          <td className="p-2.5 text-right text-slate-400">
                            {r.audio_duration_seconds > 0
                              ? `${r.audio_duration_seconds.toFixed(2)}s`
                              : `${r.audio_input_tokens + r.audio_output_tokens} tok`}
                          </td>
                          <td className="p-2.5 text-right font-bold text-emerald-400">${r.cost_usd.toFixed(6)}</td>
                          <td className="p-2.5 text-center">
                            {r.status === "success" ? (
                              <span className="text-emerald-400 text-[10px]">OK</span>
                            ) : (
                              <span className="text-rose-400 text-[10px]" title={r.error_message || ""}>FAIL</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="p-12 text-center text-slate-500 text-xs font-sans">
                  No individual calls logged for this session.
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

