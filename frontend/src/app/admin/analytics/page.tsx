"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  DollarSign,
  Download,
  Mic,
  Radio,
  RefreshCw,
  TrendingUp,
  Users,
  Volume2,
} from "lucide-react";
import { authFetch } from "@/lib/apiClient";
import { Badge, BadgeVariant } from "@/components/ui/Badge";
import { MetricCard } from "@/components/ui/MetricCard";
import { SegmentedControl } from "@/components/ui/SegmentedControl";

interface ModelMetric {
  capability: string;
  service_type: string;
  provider: string;
  model_id: string;
  pricing_status: string;
  unit_type: string;
  input_tokens: number;
  output_tokens: number;
  cached_tokens: number;
  thinking_tokens: number;
  audio_input_tokens: number;
  audio_output_tokens: number;
  audio_duration_seconds: number;
  character_count: number;
  billable_units: number;
  cost_usd: number;
  pct_of_total_spend: number;
  request_count: number;
}

interface OperationMetric {
  operation: string;
  capability: string;
  channel: string;
  request_count: number;
  input_tokens: number;
  output_tokens: number;
  thinking_tokens: number;
  audio_tokens: number;
  audio_duration_seconds: number;
  character_count: number;
  cost_usd: number;
}

interface UserQuotaBrief {
  has_quota_row: boolean;
  quota_mode: string;
  used_spend_usd: number;
  effective_max_spend_usd: number | null;
  spend_pct: number | null;
  used_tokens: number;
  effective_max_tokens: number | null;
  tokens_pct: number | null;
  status: string;
}

interface UserSpendMetric {
  user_id: string;
  user_email: string;
  user_name: string;
  request_count: number;
  total_tokens: number;
  cost_usd: number;
  quota?: UserQuotaBrief | null;
}

interface DailyMetric {
  date: string;
  cost_usd: number;
  total_tokens: number;
  audio_tokens: number;
  thinking_tokens: number;
  request_count: number;
}

interface AnalyticsOverview {
  total_cost_usd: number;
  stt_cost_usd: number;
  llm_cost_usd: number;
  live_model_cost_usd: number;
  tts_cost_usd: number;
  embedding_cost_usd: number;
  rerank_cost_usd: number;
  cost_per_conversation: number;
  cost_per_minute: number;
  total_conversations: number;
  total_requests: number;
  failed_requests: number;
  unpriced_request_count: number;
  unpriced_models: string[];
  local_free_requests: number;
  local_free_tokens: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cached_tokens: number;
  total_thinking_tokens: number;
  total_audio_input_tokens: number;
  total_audio_output_tokens: number;
  total_audio_duration_seconds: number;
  total_characters: number;
  model_breakdown: ModelMetric[];
  operation_breakdown: OperationMetric[];
  user_breakdown: UserSpendMetric[];
  daily_timeseries: DailyMetric[];
}

interface UserFilterOption {
  id: string;
  email: string;
  full_name: string;
}

interface AnalyticsApiResponse {
  range: string;
  capability: string;
  channel: string;
  user_id: string;
  overview: AnalyticsOverview;
  users_filter_options: UserFilterOption[];
}

interface UsageEventItem {
  id: number;
  timestamp: string;
  request_id: string;
  session_id: string | null;
  user_id: string | null;
  user_email: string;
  user_name: string;
  channel: string;
  capability: string;
  operation: string;
  provider: string;
  model_id: string;
  input_tokens: number;
  output_tokens: number;
  cached_tokens: number;
  thinking_tokens: number;
  audio_input_tokens: number;
  audio_output_tokens: number;
  audio_duration_seconds: number;
  character_count: number;
  billable_units: number;
  unit_type: string;
  cost_usd: number;
  pricing_status: string;
  usage_source: string;
  latency_ms: number;
  status: string;
  error_message: string | null;
}

interface EventsResponse {
  total: number;
  limit: number;
  offset: number;
  items: UsageEventItem[];
}

function fmtUsd(value: number | undefined | null, decimals = 4): string {
  const num = Number(value || 0);
  if (num > 0 && num < 0.0001) {
    return num.toFixed(6);
  }
  return num.toFixed(decimals);
}

function fmtInt(value: number | undefined | null): string {
  return Number(value || 0).toLocaleString();
}

function pricingBadgeVariant(status: string): BadgeVariant {
  switch (status) {
    case "exact":
      return "success";
    case "estimated":
      return "info";
    case "local_free":
      return "neutral";
    case "unpriced":
      return "warning";
    default:
      return "idle";
  }
}

function pricingLabel(status: string): string {
  switch (status) {
    case "exact":
      return "Exact";
    case "estimated":
      return "Estimated";
    case "local_free":
      return "Local Free";
    case "unpriced":
      return "Unpriced";
    default:
      return status || "Estimated";
  }
}

const LEDGER_PAGE_SIZE = 25;

export default function AdminAnalyticsPage() {
  const [range, setRange] = useState<string>("today");
  const [capability, setCapability] = useState<string>("all");
  const [channel, setChannel] = useState<string>("all");
  const [userId, setUserId] = useState<string>("all");
  const [ledgerOffset, setLedgerOffset] = useState<number>(0);

  const [analytics, setAnalytics] = useState<AnalyticsApiResponse | null>(null);
  const [eventsData, setEventsData] = useState<EventsResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const buildFilterQuery = useCallback(
    (extraParams?: Record<string, string | number>) => {
      const params = new URLSearchParams();
      params.set("range", range);
      if (capability !== "all") params.set("capability", capability);
      if (channel !== "all") params.set("channel", channel);
      if (userId !== "all") params.set("user_id", userId);
      if (extraParams) {
        for (const [k, v] of Object.entries(extraParams)) {
          params.set(k, String(v));
        }
      }
      return params.toString();
    },
    [range, capability, channel, userId]
  );

  const fetchAll = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const overviewQs = buildFilterQuery();
      const eventsQs = buildFilterQuery({ limit: LEDGER_PAGE_SIZE, offset: ledgerOffset });
      const [overviewRes, eventsRes] = await Promise.all([
        authFetch(`/api/admin/analytics?${overviewQs}`),
        authFetch(`/api/admin/analytics/events?${eventsQs}`),
      ]);

      if (!overviewRes.ok) {
        throw new Error(`Analytics request failed (${overviewRes.status})`);
      }
      const overviewJson: AnalyticsApiResponse = await overviewRes.json();
      setAnalytics(overviewJson);

      if (eventsRes.ok) {
        const eventsJson: EventsResponse = await eventsRes.json();
        setEventsData(eventsJson);
      }
    } catch (err: any) {
      console.error("Failed to load analytics:", err);
      setLoadError(err?.message || "Failed to load analytics telemetry.");
    } finally {
      setIsLoading(false);
    }
  }, [buildFilterQuery, ledgerOffset]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  // Reset pagination whenever filters change
  const handleFilterChange = (setter: (val: string) => void, val: string) => {
    setLedgerOffset(0);
    setter(val);
  };

  const handleExportCsv = async () => {
    setIsExporting(true);
    try {
      const qs = buildFilterQuery();
      const res = await authFetch(`/api/admin/analytics/export?${qs}`);
      if (!res.ok) {
        throw new Error(`Export failed (${res.status})`);
      }
      const csvText = await res.text();
      const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `voicerag-usage-${range}.csv`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Failed to export CSV:", err);
    } finally {
      setIsExporting(false);
    }
  };

  const ov = analytics?.overview;
  const maxDailyCost = useMemo(() => {
    const days = ov?.daily_timeseries || [];
    return days.reduce((acc, d) => Math.max(acc, Number(d.cost_usd || 0)), 0);
  }, [ov?.daily_timeseries]);

  const totalEvents = eventsData?.total || 0;
  const pageStart = totalEvents === 0 ? 0 : ledgerOffset + 1;
  const pageEnd = Math.min(totalEvents, ledgerOffset + (eventsData?.items?.length || 0));

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-7xl pb-20">
      {/* Header & Filter Bar */}
      <div className="flex flex-col gap-4 border-b border-border pb-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="font-serif text-2xl font-bold text-content-primary">
              Usage, Cost &amp; Token Analytics
            </h1>
            <p className="text-sm text-content-secondary mt-1">
              Track spend, text/audio/cached/thinking tokens, audio seconds, and local volume across providers.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <SegmentedControl
              size="sm"
              value={range}
              onChange={(val) => handleFilterChange(setRange, val)}
              options={[
                { value: "today", label: "Today" },
                { value: "7d", label: "7D" },
                { value: "30d", label: "30D" },
                { value: "all", label: "All Time" },
              ]}
            />
            <button
              onClick={fetchAll}
              disabled={isLoading}
              className="p-2 rounded-lg border border-border bg-surface text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors disabled:opacity-50"
              title="Refresh analytics"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin text-accent" : ""}`} />
            </button>
            <button
              onClick={handleExportCsv}
              disabled={isExporting}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface text-xs font-semibold text-content-primary hover:bg-surface-hover transition-colors disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{isExporting ? "Exporting..." : "Export CSV"}</span>
            </button>
          </div>
        </div>

        {/* Multi-Dimensional Filter Controls */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
          <label className="flex flex-col gap-1 text-xs">
            <span className="font-semibold uppercase tracking-wider text-content-muted">
              Capability
            </span>
            <select
              value={capability}
              onChange={(e) => handleFilterChange(setCapability, e.target.value)}
              className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-content-primary focus:outline-none focus:border-accent"
            >
              <option value="all">All Capabilities</option>
              <option value="llm">LLM (Text / Chat / Routing)</option>
              <option value="live_model">Live Voice (Realtime Audio)</option>
              <option value="stt">STT (Speech-to-Text)</option>
              <option value="tts">TTS (Text-to-Speech)</option>
              <option value="embedding">Embeddings</option>
              <option value="rerank">Reranker</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs">
            <span className="font-semibold uppercase tracking-wider text-content-muted">
              Channel
            </span>
            <select
              value={channel}
              onChange={(e) => handleFilterChange(setChannel, e.target.value)}
              className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-content-primary focus:outline-none focus:border-accent"
            >
              <option value="all">All Channels</option>
              <option value="text">Text Chat RAG</option>
              <option value="voice_live">Voice Call (Live Realtime)</option>
              <option value="voice_modular">Voice Call (Modular STT/LLM/TTS)</option>
              <option value="ingestion">KB Ingestion &amp; Reindex</option>
              <option value="system">System / Voice Previews</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs">
            <span className="font-semibold uppercase tracking-wider text-content-muted">
              User Attribution
            </span>
            <select
              value={userId}
              onChange={(e) => handleFilterChange(setUserId, e.target.value)}
              className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-content-primary focus:outline-none focus:border-accent"
            >
              <option value="all">All Users</option>
              <option value="__unattributed__">System / Unattributed</option>
              {(analytics?.users_filter_options || []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name ? `${u.full_name} (${u.email})` : u.email}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {/* Error State */}
      {loadError && (
        <div className="rounded-xl border border-danger/30 bg-danger/10 p-4 text-sm text-danger flex items-center gap-3">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <span>{loadError}</span>
        </div>
      )}

      {/* Unpriced Model Honesty Banner */}
      {ov && (ov.unpriced_request_count || 0) > 0 && (
        <div className="rounded-xl border border-warning/40 bg-warning-subtle p-4 text-xs sm:text-sm text-warning flex items-start gap-3">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
          <div>
            <span className="font-semibold">
              {fmtInt(ov.unpriced_request_count)} call(s) used unpriced cloud model(s):{" "}
            </span>
            <span className="font-mono text-xs">
              {(ov.unpriced_models || []).join(", ") || "unknown"}
            </span>
            <span className="block text-xs opacity-90 mt-0.5">
              These rows record token/unit counts with Pricing Status &quot;Unpriced&quot; and report $0.0000 spend rather than fabricating rates.
            </span>
          </div>
        </div>
      )}

      {/* 6 Modality KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MetricCard
          title="Total Spend"
          value={`$${fmtUsd(ov?.total_cost_usd)}`}
          subtext={`${fmtInt(ov?.total_requests)} calls • ${fmtInt(ov?.total_conversations)} sessions${
            (ov?.failed_requests || 0) > 0 ? ` • ${fmtInt(ov?.failed_requests)} err` : ""
          }`}
          icon={<DollarSign className="w-4 h-4 text-accent" />}
        />
        <MetricCard
          title="LLM Cost"
          value={`$${fmtUsd(ov?.llm_cost_usd)}`}
          subtext={`${fmtInt(ov?.total_input_tokens)} in / ${fmtInt(ov?.total_output_tokens)} out • ${fmtInt(ov?.total_cached_tokens)} cache • ${fmtInt(ov?.total_thinking_tokens)} think`}
          icon={<Cpu className="w-4 h-4 text-accent" />}
        />
        <MetricCard
          title="Live Voice Cost"
          value={`$${fmtUsd(ov?.live_model_cost_usd)}`}
          subtext={`${fmtInt(ov?.total_audio_input_tokens)} audio-in / ${fmtInt(ov?.total_audio_output_tokens)} audio-out tok`}
          icon={<Radio className="w-4 h-4 text-accent" />}
        />
        <MetricCard
          title="TTS Cost"
          value={`$${fmtUsd(ov?.tts_cost_usd)}`}
          subtext={`${fmtInt(ov?.total_characters)} chars • $${fmtUsd(ov?.cost_per_conversation)}/session`}
          icon={<Volume2 className="w-4 h-4 text-accent" />}
        />
        <MetricCard
          title="STT Cost"
          value={`$${fmtUsd(ov?.stt_cost_usd)}`}
          subtext={`${Number(ov?.total_audio_duration_seconds || 0).toFixed(1)}s audio • $${fmtUsd(ov?.cost_per_minute)}/min`}
          icon={<Mic className="w-4 h-4 text-accent" />}
        />
        <MetricCard
          title="Embeddings & Local"
          value={`$${fmtUsd((ov?.embedding_cost_usd || 0) + (ov?.rerank_cost_usd || 0))}`}
          subtext={`${fmtInt(ov?.local_free_requests)} local free calls • ${fmtInt(ov?.local_free_tokens)} local tok`}
          icon={<Database className="w-4 h-4 text-accent" />}
        />
      </div>

      {/* Model & Capability Consumption Matrix */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted flex items-center gap-2">
            <BarChart3 className="w-3.5 h-3.5 text-accent" />
            <span>Consumption by Model &amp; Capability</span>
          </h2>
          <span className="text-xs text-content-muted">
            {ov?.model_breakdown?.length || 0} model stream(s)
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-2.5 px-3">Capability</th>
                <th className="py-2.5 px-3">Provider</th>
                <th className="py-2.5 px-3">Model</th>
                <th className="py-2.5 px-3">Calls</th>
                <th className="py-2.5 px-3">Text (In / Out / Think / Cache)</th>
                <th className="py-2.5 px-3">Audio / Chars</th>
                <th className="py-2.5 px-3">Pricing</th>
                <th className="py-2.5 px-3 text-right">Spend (% Total)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {!ov?.model_breakdown || ov.model_breakdown.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-content-muted">
                    No usage recorded for this filter selection.
                  </td>
                </tr>
              ) : (
                ov.model_breakdown.map((row, idx) => {
                  const audioTok = (row.audio_input_tokens || 0) + (row.audio_output_tokens || 0);
                  const mediaParts: string[] = [];
                  if (audioTok > 0) mediaParts.push(`${fmtInt(audioTok)} audio tok`);
                  if (row.audio_duration_seconds > 0) mediaParts.push(`${row.audio_duration_seconds.toFixed(1)}s`);
                  if (row.character_count > 0) mediaParts.push(`${fmtInt(row.character_count)} ch`);
                  return (
                    <tr key={idx} className="hover:bg-surface-hover/50 transition-colors">
                      <td className="py-2.5 px-3 font-semibold uppercase text-[11px] text-accent">
                        {row.capability || row.service_type}
                      </td>
                      <td className="py-2.5 px-3 text-content-secondary">{row.provider}</td>
                      <td className="py-2.5 px-3 font-mono text-[11px]">{row.model_id}</td>
                      <td className="py-2.5 px-3 font-mono">{fmtInt(row.request_count)}</td>
                      <td className="py-2.5 px-3 font-mono text-[11px]">
                        {fmtInt(row.input_tokens)} / {fmtInt(row.output_tokens)} / {fmtInt(row.thinking_tokens)} / {fmtInt(row.cached_tokens)}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[11px] text-content-secondary">
                        {mediaParts.length > 0 ? mediaParts.join(" • ") : "—"}
                      </td>
                      <td className="py-2.5 px-3">
                        <Badge variant={pricingBadgeVariant(row.pricing_status)}>
                          {pricingLabel(row.pricing_status)}
                        </Badge>
                      </td>
                      <td className="py-2.5 px-3 font-mono font-medium text-right whitespace-nowrap">
                        ${fmtUsd(row.cost_usd)}{" "}
                        <span className="text-[10px] text-content-muted">
                          ({Number(row.pct_of_total_spend || 0).toFixed(1)}%)
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Operations & Users Two-Column Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Spend & Tokens by Operation/Feature */}
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted flex items-center gap-2">
            <TrendingUp className="w-3.5 h-3.5 text-accent" />
            <span>Spend &amp; Tokens by Operation / Feature</span>
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-content-primary">
              <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
                <tr>
                  <th className="py-2 px-3">Operation</th>
                  <th className="py-2 px-3">Channel</th>
                  <th className="py-2 px-3">Calls</th>
                  <th className="py-2 px-3">Tokens (Text / Think / Aud)</th>
                  <th className="py-2 px-3 text-right">Spend</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {!ov?.operation_breakdown || ov.operation_breakdown.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-content-muted">
                      No operation telemetry recorded.
                    </td>
                  </tr>
                ) : (
                  ov.operation_breakdown.map((op, idx) => (
                    <tr key={idx} className="hover:bg-surface-hover/50 transition-colors">
                      <td className="py-2 px-3 font-mono text-[11px] font-medium">
                        {op.operation}
                      </td>
                      <td className="py-2 px-3 text-content-secondary text-[11px]">{op.channel}</td>
                      <td className="py-2 px-3 font-mono">{fmtInt(op.request_count)}</td>
                      <td className="py-2 px-3 font-mono text-[11px]">
                        {fmtInt(op.input_tokens + op.output_tokens)} / {fmtInt(op.thinking_tokens)} / {fmtInt(op.audio_tokens)}
                      </td>
                      <td className="py-2 px-3 font-mono font-medium text-right">
                        ${fmtUsd(op.cost_usd)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Spend by User */}
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted flex items-center gap-2">
            <Users className="w-3.5 h-3.5 text-accent" />
            <span>Spend by User</span>
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-content-primary">
              <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
                <tr>
                  <th className="py-2 px-3">User</th>
                  <th className="py-2 px-3">Calls</th>
                  <th className="py-2 px-3">Quota Usage</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3 text-right">Spend</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {!ov?.user_breakdown || ov.user_breakdown.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-content-muted">
                      No user attribution recorded yet.
                    </td>
                  </tr>
                ) : (
                  ov.user_breakdown.map((u, idx) => {
                    const q = u.quota;
                    const qBadge =
                      !q || q.status === "unlimited"
                        ? "bg-surface-subtle text-content-muted border-border"
                        : q.status === "blocked" || q.status === "paused"
                        ? "bg-danger/10 text-danger-content border-danger/30"
                        : q.status === "warning" || q.status === "exceeded_soft"
                        ? "bg-warning/10 text-warning border-warning/30"
                        : "bg-success/10 text-success border-success/30";
                    return (
                      <tr
                        key={idx}
                        onClick={() => handleFilterChange(setUserId, u.user_id)}
                        className="hover:bg-surface-hover/50 transition-colors cursor-pointer"
                        title="Click to filter by this user"
                      >
                        <td className="py-2 px-3">
                          <div className="font-medium text-content-primary">{u.user_name}</div>
                          <div className="text-[11px] text-content-muted font-mono">{u.user_email}</div>
                        </td>
                        <td className="py-2 px-3 font-mono">{fmtInt(u.request_count)}</td>
                        <td className="py-2 px-3 text-[11px] font-mono">
                          {q && q.has_quota_row ? (
                            <div className="space-y-0.5">
                              <div className="text-content-secondary">
                                <span className="uppercase text-[10px] mr-1">{q.quota_mode === "lifetime" ? "credits" : q.quota_mode}</span>
                                {q.effective_max_spend_usd != null
                                  ? `$${q.used_spend_usd.toFixed(2)} / $${q.effective_max_spend_usd.toFixed(2)}`
                                  : q.effective_max_tokens != null
                                  ? `${fmtInt(q.used_tokens)} / ${fmtInt(q.effective_max_tokens)} tok`
                                  : "Unlimited"}
                              </div>
                            </div>
                          ) : (
                            <span className="text-content-muted">Unlimited</span>
                          )}
                        </td>
                        <td className="py-2 px-3">
                          <span className={`inline-flex px-1.5 py-0.5 rounded border text-[10px] font-mono uppercase ${qBadge}`}>
                            {q?.status ? q.status.replace("_", " ") : "system"}
                          </span>
                        </td>
                        <td className="py-2 px-3 font-mono font-medium text-right">
                          ${fmtUsd(u.cost_usd)}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Daily Spend & Token Trend Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted">
          Daily Spend &amp; Token Trend
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-2.5 px-3">Date (UTC)</th>
                <th className="py-2.5 px-3">Calls</th>
                <th className="py-2.5 px-3">Text Tokens</th>
                <th className="py-2.5 px-3">Audio Tokens</th>
                <th className="py-2.5 px-3">Thinking Tokens</th>
                <th className="py-2.5 px-3 w-40">Trend</th>
                <th className="py-2.5 px-3 text-right">Spend (USD)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {!ov?.daily_timeseries || ov.daily_timeseries.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-content-muted">
                    No daily trend data for this range.
                  </td>
                </tr>
              ) : (
                ov.daily_timeseries.map((day, idx) => {
                  const barPct = maxDailyCost > 0 ? Math.min(100, Math.round((day.cost_usd / maxDailyCost) * 100)) : 0;
                  return (
                    <tr key={idx} className="hover:bg-surface-hover/50 transition-colors">
                      <td className="py-2.5 px-3 font-mono">{day.date}</td>
                      <td className="py-2.5 px-3 font-mono">{fmtInt(day.request_count)}</td>
                      <td className="py-2.5 px-3 font-mono">{fmtInt(day.total_tokens)}</td>
                      <td className="py-2.5 px-3 font-mono">{fmtInt(day.audio_tokens)}</td>
                      <td className="py-2.5 px-3 font-mono">{fmtInt(day.thinking_tokens)}</td>
                      <td className="py-2.5 px-3">
                        <div className="h-2 w-full rounded-full bg-surface-subtle overflow-hidden">
                          <div
                            className="h-full bg-accent rounded-full transition-all"
                            style={{ width: `${Math.max(day.cost_usd > 0 ? 4 : 0, barPct)}%` }}
                          />
                        </div>
                      </td>
                      <td className="py-2.5 px-3 font-mono font-medium text-right">
                        ${fmtUsd(day.cost_usd)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Paginated Recent Usage Events Ledger */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted">
            Recent Usage Events Ledger
          </h2>
          <span className="text-xs text-content-muted font-mono">
            Showing {pageStart}–{pageEnd} of {fmtInt(totalEvents)} events
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-2.5 px-3">Timestamp (UTC)</th>
                <th className="py-2.5 px-3">Channel / Op</th>
                <th className="py-2.5 px-3">User</th>
                <th className="py-2.5 px-3">Provider / Model</th>
                <th className="py-2.5 px-3">Modalities</th>
                <th className="py-2.5 px-3">Pricing / Status</th>
                <th className="py-2.5 px-3 text-right">Latency</th>
                <th className="py-2.5 px-3 text-right">Cost (USD)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {!eventsData?.items || eventsData.items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-content-muted">
                    No usage events match these filters.
                  </td>
                </tr>
              ) : (
                eventsData.items.map((ev) => {
                  const modParts: string[] = [];
                  if (ev.input_tokens || ev.output_tokens) {
                    modParts.push(`txt ${fmtInt(ev.input_tokens)}/${fmtInt(ev.output_tokens)}`);
                  }
                  if (ev.audio_input_tokens || ev.audio_output_tokens) {
                    modParts.push(`aud ${fmtInt(ev.audio_input_tokens)}/${fmtInt(ev.audio_output_tokens)}`);
                  }
                  if (ev.thinking_tokens) modParts.push(`think ${fmtInt(ev.thinking_tokens)}`);
                  if (ev.cached_tokens) modParts.push(`cache ${fmtInt(ev.cached_tokens)}`);
                  if (ev.audio_duration_seconds > 0) modParts.push(`${ev.audio_duration_seconds.toFixed(1)}s`);
                  if (ev.character_count > 0) modParts.push(`${fmtInt(ev.character_count)} ch`);

                  return (
                    <tr key={ev.id} className="hover:bg-surface-hover/50 transition-colors">
                      <td className="py-2 px-3 font-mono text-[11px] whitespace-nowrap text-content-secondary">
                        {ev.timestamp ? ev.timestamp.replace("T", " ").replace("Z", "") : "—"}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-mono text-[11px] font-medium">{ev.operation}</div>
                        <div className="text-[10px] text-content-muted uppercase">
                          {ev.channel} • {ev.capability}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-[11px] text-content-secondary">
                        {ev.user_email}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-mono text-[11px]">{ev.model_id}</div>
                        <div className="text-[10px] text-content-muted">{ev.provider}</div>
                      </td>
                      <td className="py-2 px-3 font-mono text-[11px] text-content-secondary">
                        {modParts.length > 0 ? modParts.join(" • ") : "—"}
                      </td>
                      <td className="py-2 px-3">
                        <div className="flex items-center gap-1.5">
                          <Badge variant={pricingBadgeVariant(ev.pricing_status)}>
                            {pricingLabel(ev.pricing_status)}
                          </Badge>
                          {ev.status !== "success" && (
                            <Badge variant="danger">{ev.status}</Badge>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-3 font-mono text-[11px] text-right text-content-muted whitespace-nowrap">
                        {Number(ev.latency_ms || 0).toFixed(0)} ms
                      </td>
                      <td className="py-2 px-3 font-mono font-medium text-right whitespace-nowrap">
                        ${fmtUsd(ev.cost_usd, 6)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Controls */}
        <div className="flex items-center justify-between pt-2 border-t border-border">
          <button
            onClick={() => setLedgerOffset((prev) => Math.max(0, prev - LEDGER_PAGE_SIZE))}
            disabled={ledgerOffset === 0 || isLoading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-medium text-content-primary hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Previous</span>
          </button>
          <button
            onClick={() => setLedgerOffset((prev) => prev + LEDGER_PAGE_SIZE)}
            disabled={ledgerOffset + LEDGER_PAGE_SIZE >= totalEvents || isLoading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-medium text-content-primary hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none"
          >
            <span>Next</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
