"use client";

import React, { useState, useEffect } from "react";
import {
  BarChart3,
  DollarSign,
  TrendingUp,
  Cpu,
  Mic,
  Volume2,
  RefreshCw,
  Calendar,
} from "lucide-react";
import { MetricCard } from "@/components/ui/MetricCard";
import { SegmentedControl } from "@/components/ui/SegmentedControl";

interface ModelMetric {
  model_id: string;
  provider: string;
  service_type: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  request_count: number;
}

interface AnalyticsData {
  total_cost_usd: number;
  stt_cost_usd: number;
  llm_cost_usd: number;
  tts_cost_usd: number;
  total_conversations: number;
  total_requests: number;
  total_input_tokens: number;
  total_output_tokens: number;
  model_breakdown?: ModelMetric[];
  daily_breakdown?: Array<{
    date: string;
    total_cost: number;
    total_tokens: number;
    request_count: number;
  }>;
}

export default function AdminAnalyticsPage() {
  const [range, setRange] = useState<string>("30d");
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const fetchAnalytics = async (selectedRange: string) => {
    setIsLoading(true);
    try {
      const res = await fetch(`/api/admin/analytics?range=${encodeURIComponent(selectedRange)}`);
      if (res.ok) {
        const json = await res.json();
        setData(json);
      }
    } catch (err) {
      console.error("Failed to load analytics:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchAnalytics(range);
  }, [range]);

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-6xl pb-20">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            Usage, Cost & Token Analytics
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Live consumption telemetry across LLM synthesis, LiveKit STT capture, and TTS speech rendering.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <SegmentedControl
            value={range}
            onChange={(val) => setRange(val)}
            options={[
              { value: "24h", label: "24 Hours" },
              { value: "7d", label: "7 Days" },
              { value: "30d", label: "30 Days" },
              { value: "all", label: "All Time" },
            ]}
            size="sm"
          />

          <button
            onClick={() => fetchAnalytics(range)}
            disabled={isLoading}
            className="p-2 rounded-lg border border-border bg-surface hover:bg-surface-hover text-content-primary transition-colors"
            title="Refresh analytics"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Aggregate Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Spend"
          value={`$${(data?.total_cost_usd || 0).toFixed(4)}`}
          subtext={`${range.toUpperCase()} billing period`}
        />
        <MetricCard
          title="LLM Synthesis Cost"
          value={`$${(data?.llm_cost_usd || 0).toFixed(4)}`}
          subtext={`${((data?.total_input_tokens || 0) + (data?.total_output_tokens || 0)).toLocaleString()} tokens`}
        />
        <MetricCard
          title="TTS Voice Cost"
          value={`$${(data?.tts_cost_usd || 0).toFixed(4)}`}
          subtext="Speech rendering audio"
        />
        <MetricCard
          title="STT Input Cost"
          value={`$${(data?.stt_cost_usd || 0).toFixed(4)}`}
          subtext="Deepgram / Whisper live speech"
        />
      </div>

      {/* Model & Provider Breakdown Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted">
          Consumption by Model & Capability
        </h2>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-2.5 px-3">Service / Capability</th>
                <th className="py-2.5 px-3">Provider</th>
                <th className="py-2.5 px-3">Model</th>
                <th className="py-2.5 px-3">Requests</th>
                <th className="py-2.5 px-3">Input Tokens</th>
                <th className="py-2.5 px-3">Output Tokens</th>
                <th className="py-2.5 px-3 text-right">Cost (USD)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {!data?.model_breakdown || data.model_breakdown.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-content-muted">
                    No usage recorded for this timeframe.
                  </td>
                </tr>
              ) : (
                data.model_breakdown.map((row, idx) => (
                  <tr key={idx} className="hover:bg-surface-hover/50 transition-colors">
                    <td className="py-2.5 px-3 font-semibold uppercase text-[11px] text-accent">
                      {row.service_type}
                    </td>
                    <td className="py-2.5 px-3 text-content-muted">{row.provider}</td>
                    <td className="py-2.5 px-3 font-mono">{row.model_id}</td>
                    <td className="py-2.5 px-3 font-mono">{row.request_count}</td>
                    <td className="py-2.5 px-3 font-mono">{row.input_tokens.toLocaleString()}</td>
                    <td className="py-2.5 px-3 font-mono">{row.output_tokens.toLocaleString()}</td>
                    <td className="py-2.5 px-3 font-mono font-medium text-right">
                      ${row.cost_usd.toFixed(4)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Daily Timeseries Table */}
      {data?.daily_breakdown && data.daily_breakdown.length > 0 && (
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle space-y-3 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted">
            Daily Activity Timeseries
          </h2>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-content-primary">
              <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
                <tr>
                  <th className="py-2.5 px-3">Date</th>
                  <th className="py-2.5 px-3">Requests</th>
                  <th className="py-2.5 px-3">Tokens</th>
                  <th className="py-2.5 px-3 text-right">Cost (USD)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.daily_breakdown.map((day, idx) => (
                  <tr key={idx} className="hover:bg-surface-hover/50 transition-colors">
                    <td className="py-2.5 px-3 font-mono">{day.date}</td>
                    <td className="py-2.5 px-3 font-mono">{day.request_count}</td>
                    <td className="py-2.5 px-3 font-mono">{day.total_tokens.toLocaleString()}</td>
                    <td className="py-2.5 px-3 font-mono font-medium text-right">
                      ${day.total_cost.toFixed(4)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
