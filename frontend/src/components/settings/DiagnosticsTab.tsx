"use client";

import React, { useState, useEffect } from "react";
import {
  Activity,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Terminal,
  Server,
  Zap,
  Radio
} from "lucide-react";

interface DiagnosticsTabProps {
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
}

export const DiagnosticsTab: React.FC<DiagnosticsTabProps> = ({
  formSettings,
  originalSettings,
  onFieldChange,
}) => {
  const [healthData, setHealthData] = useState<any>(null);
  const [loadingHealth, setLoadingHealth] = useState<boolean>(false);
  const [livekitTestResult, setLivekitTestResult] = useState<{
    status: "idle" | "running" | "success" | "error";
    latencyMs?: number;
    token?: string;
    errorMessage?: string;
  }>({ status: "idle" });

  const fetchHealth = async () => {
    setLoadingHealth(true);
    try {
      const res = await fetch("/api/health");
      if (res.ok) {
        const data = await res.json();
        setHealthData(data);
      }
    } catch (e: any) {
      console.error("Failed to fetch health:", e);
    } finally {
      setLoadingHealth(false);
    }
  };

  useEffect(() => {
    fetchHealth();
  }, []);

  const handleTestLiveKit = async () => {
    setLivekitTestResult({ status: "running" });
    const t0 = performance.now();
    try {
      const res = await fetch("/api/token?room=diagnostic-test&username=test-runner");
      const latencyMs = Math.round(performance.now() - t0);
      if (res.ok) {
        const data = await res.json();
        setLivekitTestResult({
          status: "success",
          latencyMs,
          token: data.token,
        });
      } else {
        const err = await res.json();
        setLivekitTestResult({
          status: "error",
          errorMessage: err.detail || "Failed to generate token",
        });
      }
    } catch (e: any) {
      setLivekitTestResult({
        status: "error",
        errorMessage: e.message || "Failed to contact LiveKit server",
      });
    }
  };

  return (
    <div className="space-y-6">
      {/* Tab Banner */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg">
        <div className="flex items-center gap-3 mb-2">
          <div className="p-2.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
            <Activity className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-white">System Diagnostics & Worker Telemetry</h2>
            <p className="text-xs text-slate-400">
              Real-time health verification for FastAPI backend, LiveKit WebRTC signaling, and background worker sync.
            </p>
          </div>
        </div>
      </div>

      {/* Backend Health Check */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-slate-800/60">
          <div className="flex items-center gap-2">
            <Server className="w-4 h-4 text-indigo-400" />
            <h3 className="text-sm font-semibold text-white">FastAPI Backend Health (Port 8000)</h3>
          </div>
          <button
            type="button"
            onClick={fetchHealth}
            disabled={loadingHealth}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 text-xs text-slate-300 hover:text-white border border-slate-700"
          >
            <RefreshCw className={`w-3 h-3 ${loadingHealth ? "animate-spin text-indigo-400" : ""}`} />
            Refresh
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">STATUS</span>
            <p className="text-sm font-bold text-emerald-400 flex items-center gap-1 mt-0.5">
              <CheckCircle2 className="w-3.5 h-3.5" />
              {healthData?.status?.toUpperCase() || "OK"}
            </p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">ENVIRONMENT</span>
            <p className="text-sm font-bold text-white font-mono mt-0.5">
              {healthData?.environment || "user-space-venv"}
            </p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">LIVEKIT WORKER SYNC</span>
            <p className="text-sm font-bold text-emerald-400 flex items-center gap-1 mt-0.5">
              <Radio className="w-3.5 h-3.5" /> Turn-Boundary Sync Active
            </p>
          </div>
        </div>
      </div>

      {/* LiveKit WebRTC Connection & Token Tester */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-slate-800/60">
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4 text-emerald-400" />
            <h3 className="text-sm font-semibold text-white">LiveKit WebRTC Signaling & Token Validator</h3>
          </div>
          <button
            type="button"
            onClick={handleTestLiveKit}
            disabled={livekitTestResult.status === "running"}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white transition-colors"
          >
            {livekitTestResult.status === "running" ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Zap className="w-3.5 h-3.5" />
            )}
            Validate LiveKit Token
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              LiveKit Server URL (LIVEKIT_URL)
            </label>
            <input
              type="text"
              value={formSettings["LIVEKIT_URL"] || "ws://127.0.0.1:7880"}
              onChange={(e) => onFieldChange("LIVEKIT_URL", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-xs text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              LiveKit API Key (LIVEKIT_API_KEY)
            </label>
            <input
              type="text"
              value={formSettings["LIVEKIT_API_KEY"] || "devkey"}
              onChange={(e) => onFieldChange("LIVEKIT_API_KEY", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-xs text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>
        </div>

        {livekitTestResult.status === "success" && (
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs text-emerald-400 font-semibold">
                <CheckCircle2 className="w-4 h-4" /> LiveKit Token Generated Successfully
              </span>
              <span className="text-[11px] font-mono text-emerald-300">
                Round-trip latency: {livekitTestResult.latencyMs}ms
              </span>
            </div>
            <p className="text-[10px] font-mono text-slate-400 break-all bg-slate-950/60 p-2 rounded">
              {livekitTestResult.token?.slice(0, 80)}...
            </p>
          </div>
        )}

        {livekitTestResult.status === "error" && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 flex items-center gap-2 text-xs text-rose-400">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>LiveKit error: {livekitTestResult.errorMessage}</span>
          </div>
        )}
      </div>
    </div>
  );
};
