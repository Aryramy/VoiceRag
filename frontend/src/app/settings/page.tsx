"use client";

import React, { useState, useEffect, useMemo } from "react";
import Link from "next/link";
import {
  Sparkles,
  ArrowLeft,
  Save,
  RotateCcw,
  Layers,
  Globe2,
  Database,
  Activity,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
} from "lucide-react";

import { TabCategory, ProviderSummary, MigrationConflictInfo } from "@/components/settings/types";
import { UnifiedProviderSettings } from "@/components/settings/UnifiedProviderSettings";
import { ProvidersModelsTab } from "@/components/settings/ProvidersModelsTab";
import { AutoRouterTab } from "@/components/settings/AutoRouterTab";
import { VoicesTab } from "@/components/settings/VoicesTab";
import { RagTab } from "@/components/settings/RagTab";
import { DiagnosticsTab } from "@/components/settings/DiagnosticsTab";
import { MigrationModal } from "@/components/settings/MigrationModal";
import { AdminGuard } from "@/components/admin/AdminGuard";
import { useBranding } from "@/context/BrandingContext";
import { authFetch } from "@/lib/apiClient";

interface CategoryTabItem {
  id: TabCategory;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  description: string;
}

const CATEGORY_TABS: CategoryTabItem[] = [
  {
    id: "unified_ai",
    label: "AI Provider & Voice Control",
    icon: Sparkles,
    description: "Dynamic AI provider workflow, model discovery, voice configuration & agent persona",
  },
  {
    id: "auto_router",
    label: "Auto Router Cascade",
    icon: Layers,
    description: "Multi-tier application cascade, fallback models, & routing strategy",
  },
  {
    id: "rag",
    label: "RAG & Vector DB",
    icon: Database,
    description: "Retrieval strictness cutoff, Qdrant collection, & index migration",
  },
  {
    id: "diagnostics",
    label: "Diagnostics",
    icon: Activity,
    description: "Server health check, LiveKit token latency tester, & worker sync",
  },
];

export default function SettingsPage() {
  return (
    <AdminGuard>
      <SettingsPageInner />
    </AdminGuard>
  );
}

function SettingsPageInner() {
  const { branding } = useBranding();
  const [activeTab, setActiveTab] = useState<TabCategory>("unified_ai");
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Settings State: original loaded from server, and draft edited by user
  const [originalSettings, setOriginalSettings] = useState<Record<string, string>>({});
  const [formSettings, setFormSettings] = useState<Record<string, string>>({});

  // Providers Metadata
  const [providers, setProviders] = useState<ProviderSummary[]>([]);
  const [activeCollectionDim, setActiveCollectionDim] = useState<number>(384);

  // Migration Modal Conflict State
  const [migrationConflict, setMigrationConflict] = useState<MigrationConflictInfo>({
    isOpen: false,
    currentModel: "BAAI/bge-small-en-v1.5",
    currentDim: 384,
    targetModel: "text-embedding-3-small",
    targetDim: 1536,
    documentCount: 0,
  });

  // Load Settings and Providers on Mount
  useEffect(() => {
    fetchSettingsAndProviders();
  }, []);

  const fetchSettingsAndProviders = async () => {
    setIsLoading(true);
    try {
      // 1. Fetch settings
      const settingsRes = await authFetch("/api/settings");
      if (settingsRes.ok) {
        const data = await settingsRes.json();
        const flat: Record<string, string> = {};
        if (data.categories) {
          data.categories.forEach((cat: any) => {
            cat.settings.forEach((item: any) => {
              flat[item.key] = item.value || "";
            });
          });
        }
        setOriginalSettings(flat);
        setFormSettings(flat);
      }

      // 2. Fetch providers
      const provRes = await authFetch("/api/providers");
      if (provRes.ok) {
        const provData = await provRes.json();
        setProviders(provData.providers || []);
      }

      // 3. Fetch RAG collection status for dimension
      const ragRes = await authFetch("/api/rag/reindex/status");
      if (ragRes.ok) {
        const ragData = await ragRes.json();
        if (ragData.target_dim) {
          setActiveCollectionDim(ragData.target_dim);
        }
      }
    } catch (err: any) {
      console.error("Error loading settings:", err);
      setStatusMessage({ type: "error", text: err.message || "Failed to load settings." });
    } finally {
      setIsLoading(false);
    }
  };

  const handleFieldChange = (key: string, value: string) => {
    setFormSettings((prev) => ({
      ...prev,
      [key]: value,
    }));
  };

  // Determine dirty/modified keys
  const dirtyKeys = useMemo(() => {
    return Object.keys(formSettings).filter((key) => {
      const orig = originalSettings[key] || "";
      const curr = formSettings[key] || "";
      return orig !== curr;
    });
  }, [formSettings, originalSettings]);

  const hasUnsavedChanges = dirtyKeys.length > 0;

  const handleDiscardChanges = () => {
    setFormSettings(originalSettings);
    setStatusMessage({ type: "success", text: "All unsaved changes discarded." });
    setTimeout(() => setStatusMessage(null), 3000);
  };

  const handleSaveSettings = async () => {
    if (!hasUnsavedChanges) return;

    setIsSaving(true);
    setStatusMessage(null);

    try {
      const updates: Record<string, string> = {};
      dirtyKeys.forEach((k) => {
        updates[k] = formSettings[k];
      });

      const res = await authFetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ settings: updates }),
      });

      // Handle HTTP 409 Conflict for embedding dimension migration
      if (res.status === 409) {
        const errJson = await res.json().catch(() => ({}));
        const detail = errJson.detail || {};
        if (detail.migration_required) {
          setMigrationConflict({
            isOpen: true,
            currentModel: detail.current_model || "BAAI/bge-small-en-v1.5",
            currentDim: detail.current_dim || 384,
            targetModel: detail.target_model || "text-embedding-3-small",
            targetDim: detail.target_dim || 1536,
            documentCount: detail.document_count || 1,
          });
          setIsSaving(false);
          return;
        }
      }

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || `Save failed with status ${res.status}`);
      }

      const result = await res.json();
      setStatusMessage({
        type: "success",
        text: `Settings saved successfully! Updated ${result.updated_keys?.length || dirtyKeys.length} settings.`,
      });

      // Refresh to update masked state and sync
      await fetchSettingsAndProviders();
      setTimeout(() => setStatusMessage(null), 4000);
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message || "Failed to save settings." });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B0E17] text-slate-100 flex flex-col font-sans selection:bg-indigo-500/30">
      {/* Sticky Top Header */}
      <header className="sticky top-0 z-40 bg-[#0B0E17]/90 backdrop-blur-md border-b border-slate-800/80 px-6 py-4">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="flex items-center gap-4">
            <Link
              href="/"
              className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
              title="Return to Voice Assistant"
            >
              <ArrowLeft className="w-5 h-5" />
            </Link>
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-xl font-bold text-white tracking-tight">{branding.app_title} Settings</h1>
                <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 font-semibold">
                  Unified AI v2
                </span>
                {hasUnsavedChanges && (
                  <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 font-medium animate-pulse">
                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                    {dirtyKeys.length} Unsaved
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Manage system configuration, LLM parameters, audio models, and WebRTC streaming.
              </p>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleDiscardChanges}
              disabled={!hasUnsavedChanges || isSaving}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-300 border border-slate-800 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Discard
            </button>

            <button
              type="button"
              onClick={handleSaveSettings}
              disabled={!hasUnsavedChanges || isSaving}
              className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors shadow-lg shadow-indigo-600/20 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {isSaving ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  Saving...
                </>
              ) : (
                <>
                  <Save className="w-3.5 h-3.5" />
                  Save Settings
                </>
              )}
            </button>
          </div>
        </div>

        {/* Status Toast Banner */}
        {statusMessage && (
          <div className="max-w-7xl mx-auto mt-3">
            <div
              className={`p-3 rounded-lg text-xs font-medium flex items-center justify-between border ${
                statusMessage.type === "success"
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-rose-500/10 border-rose-500/30 text-rose-300"
              }`}
            >
              <div className="flex items-center gap-2">
                {statusMessage.type === "success" ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
                )}
                <span>{statusMessage.text}</span>
              </div>
              <button
                type="button"
                onClick={() => setStatusMessage(null)}
                className="text-slate-400 hover:text-white"
              >
                ✕
              </button>
            </div>
          </div>
        )}
      </header>

      {/* Main Settings Body */}
      <div className="max-w-7xl mx-auto w-full px-6 py-6 flex-1 flex flex-col md:flex-row gap-6">
        {/* Streamlined Left Sidebar (5 Navigation Categories) */}
        <aside className="w-full md:w-64 shrink-0 space-y-1">
          <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider px-3 mb-2 block font-mono">
            Configuration Categories
          </span>
          <nav className="space-y-1">
            {CATEGORY_TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;

              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`w-full text-left px-3.5 py-3 rounded-xl flex items-center gap-3 transition-all ${
                    isActive
                      ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/20 font-medium"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-900/60"
                  }`}
                >
                  <Icon className={`w-4 h-4 ${isActive ? "text-white" : "text-slate-400"}`} />
                  <div className="overflow-hidden">
                    <span className="text-xs truncate block">{tab.label}</span>
                  </div>
                </button>
              );
            })}
          </nav>

          {/* Quick Info Box in Sidebar */}
          <div className="mt-8 p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs space-y-2">
            <span className="text-[10px] text-slate-500 font-mono block">RUNTIME SYNC</span>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Worker automatically hot-reloads adapters between utterances without interrupting active voice turns.
            </p>
          </div>
        </aside>

        {/* Content Area */}
        <main className="flex-1 min-w-0">
          {isLoading ? (
            <div className="p-12 flex flex-col items-center justify-center text-slate-500 space-y-3">
              <RefreshCw className="w-6 h-6 animate-spin text-indigo-500" />
              <p className="text-xs">Loading operational provider configuration...</p>
            </div>
          ) : (
            <>
              {activeTab === "unified_ai" && (
                <UnifiedProviderSettings />
              )}

              {activeTab === "providers_models" && (
                <ProvidersModelsTab
                  formSettings={formSettings}
                  originalSettings={originalSettings}
                  onFieldChange={handleFieldChange}
                  providers={providers}
                  activeCollectionDim={activeCollectionDim}
                />
              )}

              {activeTab === "auto_router" && (
                <AutoRouterTab
                  formSettings={formSettings}
                  originalSettings={originalSettings}
                  onFieldChange={handleFieldChange}
                />
              )}

              {activeTab === "voices" && (
                <VoicesTab
                  formSettings={formSettings}
                  originalSettings={originalSettings}
                  onFieldChange={handleFieldChange}
                />
              )}

              {activeTab === "rag" && (
                <RagTab
                  formSettings={formSettings}
                  originalSettings={originalSettings}
                  onFieldChange={handleFieldChange}
                  activeCollectionDim={activeCollectionDim}
                  onOpenMigrationModal={() => {
                    setMigrationConflict({
                      isOpen: true,
                      currentModel: formSettings["EMBEDDING_MODEL"] || "BAAI/bge-small-en-v1.5",
                      currentDim: activeCollectionDim,
                      targetModel: formSettings["EMBEDDING_MODEL"] || "text-embedding-3-small",
                      targetDim: activeCollectionDim === 384 ? 1536 : 384,
                      documentCount: 1,
                    });
                  }}
                />
              )}

              {activeTab === "diagnostics" && (
                <DiagnosticsTab
                  formSettings={formSettings}
                  originalSettings={originalSettings}
                  onFieldChange={handleFieldChange}
                />
              )}
            </>
          )}
        </main>
      </div>

      {/* Blue-Green Re-indexing / Migration Modal */}
      <MigrationModal
        conflictInfo={migrationConflict}
        onClose={() => setMigrationConflict((prev) => ({ ...prev, isOpen: false }))}
        onMigrationComplete={() => {
          setMigrationConflict((prev) => ({ ...prev, isOpen: false }));
          fetchSettingsAndProviders();
        }}
      />
    </div>
  );
}
