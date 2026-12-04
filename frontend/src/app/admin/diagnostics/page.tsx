"use client";

import React, { useState, useEffect } from "react";
import {
  Activity,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RefreshCw,
  Server,
  Database,
  Radio,
  Cpu,
  Shield,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";

interface DiagnosticInfo {
  status: string;
  qdrant_healthy: boolean;
  sqlite_healthy: boolean;
  livekit_healthy: boolean;
  llm_provider: string;
  tts_provider: string;
  active_collection: string;
  total_documents: number;
  total_chunks: number;
  uptime_seconds?: number;
}

export default function AdminDiagnosticsPage() {
  const [diag, setDiag] = useState<DiagnosticInfo | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const fetchDiagnostics = async () => {
    setIsLoading(true);
    try {
      const res = await fetch("/api/admin/diagnostics");
      if (res.ok) {
        const data = await res.json();
        setDiag(data);
      }
    } catch (err) {
      console.error("Failed to load diagnostics:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDiagnostics();
  }, []);

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-5xl pb-20">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            System Diagnostics & Core Heartbeats
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Live status verification for vector storage, database persistence, and WebRTC streaming.
          </p>
        </div>

        <button
          onClick={fetchDiagnostics}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>Test Heartbeat</span>
        </button>
      </div>

      {/* Services Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Qdrant */}
        <div className="p-5 rounded-xl border border-border bg-surface shadow-subtle space-y-3">
          <div className="flex items-center justify-between">
            <div className="p-2 rounded-lg bg-accent/10 text-accent">
              <Database className="w-5 h-5" />
            </div>
            {diag?.qdrant_healthy ? (
              <Badge variant="approved">Online</Badge>
            ) : (
              <Badge variant="error">Offline</Badge>
            )}
          </div>
          <div className="font-semibold text-sm text-content-primary">
            Qdrant Vector DB
          </div>
          <div className="text-xs text-content-muted space-y-1">
            <div>Collection: <span className="font-mono text-content-primary">{diag?.active_collection || "internal_sla_collection"}</span></div>
            <div>Indexed Chunks: <span className="font-mono text-content-primary">{diag?.total_chunks || 0}</span></div>
          </div>
        </div>

        {/* SQLite */}
        <div className="p-5 rounded-xl border border-border bg-surface shadow-subtle space-y-3">
          <div className="flex items-center justify-between">
            <div className="p-2 rounded-lg bg-accent/10 text-accent">
              <Server className="w-5 h-5" />
            </div>
            {diag?.sqlite_healthy ? (
              <Badge variant="approved">Online</Badge>
            ) : (
              <Badge variant="error">Degraded</Badge>
            )}
          </div>
          <div className="font-semibold text-sm text-content-primary">
            SQLite Database
          </div>
          <div className="text-xs text-content-muted space-y-1">
            <div>Documents: <span className="font-mono text-content-primary">{diag?.total_documents || 0}</span></div>
            <div>Session Storage: <span className="text-success font-medium">Ready</span></div>
          </div>
        </div>

        {/* LiveKit */}
        <div className="p-5 rounded-xl border border-border bg-surface shadow-subtle space-y-3">
          <div className="flex items-center justify-between">
            <div className="p-2 rounded-lg bg-accent/10 text-accent">
              <Radio className="w-5 h-5" />
            </div>
            {diag?.livekit_healthy ? (
              <Badge variant="approved">Connected</Badge>
            ) : (
              <Badge variant="neutral">Ready</Badge>
            )}
          </div>
          <div className="font-semibold text-sm text-content-primary">
            LiveKit WebRTC Worker
          </div>
          <div className="text-xs text-content-muted space-y-1">
            <div>TTS Engine: <span className="font-mono text-content-primary">{diag?.tts_provider || "gemini"}</span></div>
            <div>LLM Provider: <span className="font-mono text-content-primary">{diag?.llm_provider || "openrouter"}</span></div>
          </div>
        </div>
      </div>

      {/* System Grounding Status */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <h2 className="text-sm font-semibold text-content-primary flex items-center gap-2">
          <Shield className="w-4 h-4 text-success" />
          <span>Active Grounding Architecture</span>
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs text-content-muted leading-relaxed">
          <div className="p-3 rounded-lg bg-canvas border border-border">
            <div className="font-medium text-content-primary mb-1">
              Decoupled Reranker & Strictness Cutoff
            </div>
            BAAI/bge-reranker-base performs hybrid re-ranking. Queries below calibrated gate threshold are intercepted and failed closed with zero hallucinated output.
          </div>
          <div className="p-3 rounded-lg bg-canvas border border-border">
            <div className="font-medium text-content-primary mb-1">
              Multi-Provider TTS Voice Isolation
            </div>
            Language-aware voice personas enforce exact provider models with automatic fallback recovery if an upstream service limits availability.
          </div>
        </div>
      </div>
    </div>
  );
}
