"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import {
  DollarSign,
  MessageSquare,
  BookOpen,
  Activity,
  Cpu,
  SlidersHorizontal,
  BarChart3,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Users,
  ScrollText,
  Palette,
} from "lucide-react";
import { MetricCard } from "@/components/ui/MetricCard";
import { Badge } from "@/components/ui/Badge";
import { useBranding } from "@/context/BrandingContext";

interface OverviewData {
  analytics: {
    total_cost_usd: number;
    total_conversations: number;
    total_requests: number;
  };
  approvedDocsCount: number;
  totalDocsCount: number;
  diagnostics: {
    status: string;
    qdrant: boolean;
    sqlite: boolean;
  };
}

export default function AdminOverviewPage() {
  const { branding } = useBranding();
  const [data, setData] = useState<OverviewData | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const fetchData = async () => {
    setIsLoading(true);
    try {
      const [analyticsRes, docsRes, diagRes] = await Promise.all([
        fetch("/api/admin/analytics?range=30d"),
        fetch("/api/admin/documents"),
        fetch("/api/admin/diagnostics"),
      ]);

      const analytics = analyticsRes.ok ? await analyticsRes.json() : {};
      const ov = analytics.overview || analytics;
      const docs = docsRes.ok ? await docsRes.json() : { documents: [] };
      const diag = diagRes.ok ? await diagRes.json() : {};

      const approved = (docs.documents || []).filter((d: any) => d.is_approved).length;

      setData({
        analytics: {
          total_cost_usd: ov.total_cost_usd || 0,
          total_conversations: ov.total_conversations || 0,
          total_requests: ov.total_requests || 0,
        },
        approvedDocsCount: approved,
        totalDocsCount: (docs.documents || []).length,
        diagnostics: {
          status: diag.status || "healthy",
          qdrant: diag.qdrant_healthy ?? true,
          sqlite: diag.sqlite_healthy ?? true,
        },
      });
    } catch (err) {
      console.error("Failed to load overview data:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-6xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            {branding.admin_portal_title} Overview
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            System status, grounding telemetry, and administrative controls for {branding.app_title}.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={fetchData}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Primary Telemetry Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Spend (30d)"
          value={`$${(data?.analytics.total_cost_usd || 0).toFixed(4)}`}
          subtext="LLM, STT, and TTS aggregate"
        />
        <MetricCard
          title="Active Sessions"
          value={data?.analytics.total_conversations || 0}
          subtext="Total conversation threads"
        />
        <MetricCard
          title="Verified Knowledge Base"
          value={`${data?.approvedDocsCount || 0} / ${data?.totalDocsCount || 0}`}
          subtext="Approved grounding documents"
        />
        <MetricCard
          title="Core Services Health"
          value={data?.diagnostics.status === "healthy" ? "Operational" : "Degraded"}
          subtext="Qdrant, SQLite & LiveKit"
        />
      </div>

      {/* Control Plane Navigation Grid */}
      <div className="space-y-4">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-content-muted">
          Administrative Modules
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          <Link
            href="/admin/documents"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <BookOpen className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Knowledge Base & Approvals
              </div>
              <p className="text-xs text-content-muted">
                Review ingested files, toggle per-document approval for fail-closed RAG, or trigger blue-green index migration.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Manage documents →
            </div>
          </Link>

          <Link
            href="/admin/users"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <Users className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Users & Invitations
              </div>
              <p className="text-xs text-content-muted">
                Issue single-use invitations, manage Admin/User roles, and revoke compromised accounts.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Manage access →
            </div>
          </Link>

          <Link
            href="/admin/audit-logs"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <ScrollText className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Security Audit Logs
              </div>
              <p className="text-xs text-content-muted">
                Inspect immutable authentication, RBAC role changes, invitation lifecycle, and RAG abstention events.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Inspect audit trail →
            </div>
          </Link>

          <Link
            href="/admin/retrieval"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <SlidersHorizontal className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Retrieval & Fail-Closed Gates
              </div>
              <p className="text-xs text-content-muted">
                Tune reranker cutoff thresholds (0.28), chunk retention floors (0.15), and Gate 1/2/3 verification.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Configure thresholds →
            </div>
          </Link>

          <Link
            href="/admin/models"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <Cpu className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                AI Providers, Models & Voices
              </div>
              <p className="text-xs text-content-muted">
                Manage write-only API keys, LLM reasoning models, TTS synthesis, and multilingual personas across Gemini, OpenAI, OpenRouter, and CheaperInference.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Configure providers & voices →
            </div>
          </Link>

          <Link
            href="/admin/analytics"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <BarChart3 className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Usage, Spend & Tokens
              </div>
              <p className="text-xs text-content-muted">
                Inspect per-model token breakdown, audio duration, conversation cost metrics, and historical ranges.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              View cost analytics →
            </div>
          </Link>

          <Link
            href="/admin/diagnostics"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <Activity className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                System Diagnostics
              </div>
              <p className="text-xs text-content-muted">
                Test service heartbeats, check LiveKit token generation, and audit local memory/storage health.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Run diagnostics →
            </div>
          </Link>

          <Link
            href="/admin/branding"
            className="p-5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 transition-all group flex flex-col justify-between"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="p-2 rounded-lg bg-accent/10 text-accent">
                  <Palette className="w-5 h-5" />
                </div>
                <ArrowRight className="w-4 h-4 text-content-muted group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-semibold text-sm text-content-primary">
                Enterprise Branding &amp; Theme
              </div>
              <p className="text-xs text-content-muted">
                Customize logos, brand colors, workspace welcome prompts, AI disclaimers, and legal/support links.
              </p>
            </div>
            <div className="pt-4 text-[11px] font-medium text-accent">
              Customize branding →
            </div>
          </Link>
        </div>
      </div>
    </div>
  );
}
