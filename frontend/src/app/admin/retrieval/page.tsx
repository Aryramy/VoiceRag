"use client";

import React, { useState, useEffect } from "react";
import {
  SlidersHorizontal,
  ShieldCheck,
  RotateCcw,
  Save,
  CheckCircle2,
  AlertTriangle,
} from "lucide-react";
import { StickySaveBar } from "@/components/ui/StickySaveBar";
import { Toast } from "@/components/ui/Toast";
import { authFetch } from "@/lib/apiClient";

interface RetrievalSettings {
  RERANKER_GATE_THRESHOLD: number;
  RERANKER_CHUNK_FLOOR: number;
  FALLBACK_SCORE_THRESHOLD: number;
  TOP_K_CHUNKS: number;
  ENABLE_GATE_1: boolean;
  ENABLE_GATE_2: boolean;
  ENABLE_GATE_3: boolean;
}

const DEFAULT_SETTINGS: RetrievalSettings = {
  RERANKER_GATE_THRESHOLD: 0.28,
  RERANKER_CHUNK_FLOOR: 0.15,
  FALLBACK_SCORE_THRESHOLD: 0.30,
  TOP_K_CHUNKS: 8,
  ENABLE_GATE_1: true,
  ENABLE_GATE_2: true,
  ENABLE_GATE_3: true,
};

export default function AdminRetrievalPage() {
  const [initialSettings, setInitialSettings] = useState<RetrievalSettings>(DEFAULT_SETTINGS);
  const [settings, setSettings] = useState<RetrievalSettings>(DEFAULT_SETTINGS);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null);

  useEffect(() => {
    fetchSettings();
  }, []);

  const fetchSettings = async () => {
    setIsLoading(true);
    try {
      const res = await authFetch("/api/admin/settings");
      if (res.ok) {
        const data = await res.json();
        const loaded: RetrievalSettings = {
          RERANKER_GATE_THRESHOLD: parseFloat(data.RERANKER_GATE_THRESHOLD ?? "0.28"),
          RERANKER_CHUNK_FLOOR: parseFloat(data.RERANKER_CHUNK_FLOOR ?? "0.15"),
          FALLBACK_SCORE_THRESHOLD: parseFloat(data.FALLBACK_SCORE_THRESHOLD ?? "0.30"),
          TOP_K_CHUNKS: parseInt(data.TOP_K_CHUNKS ?? "8", 10),
          ENABLE_GATE_1: data.ENABLE_GATE_1 !== "false" && data.ENABLE_GATE_1 !== false,
          ENABLE_GATE_2: data.ENABLE_GATE_2 !== "false" && data.ENABLE_GATE_2 !== false,
          ENABLE_GATE_3: data.ENABLE_GATE_3 !== "false" && data.ENABLE_GATE_3 !== false,
        };
        setInitialSettings(loaded);
        setSettings(loaded);
      }
    } catch (err) {
      console.error("Failed to load settings:", err);
    } finally {
      setIsLoading(false);
    }
  };

  const isDirty = JSON.stringify(settings) !== JSON.stringify(initialSettings);

  const handleSave = async () => {
    setIsSaving(true);
    try {
      const payload: Record<string, string> = {
        RERANKER_GATE_THRESHOLD: String(settings.RERANKER_GATE_THRESHOLD),
        RERANKER_CHUNK_FLOOR: String(settings.RERANKER_CHUNK_FLOOR),
        FALLBACK_SCORE_THRESHOLD: String(settings.FALLBACK_SCORE_THRESHOLD),
        TOP_K_CHUNKS: String(settings.TOP_K_CHUNKS),
        ENABLE_GATE_1: String(settings.ENABLE_GATE_1),
        ENABLE_GATE_2: String(settings.ENABLE_GATE_2),
        ENABLE_GATE_3: String(settings.ENABLE_GATE_3),
      };

      const res = await authFetch("/api/admin/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) throw new Error("Failed to save retrieval settings");

      setInitialSettings(settings);
      setToast({ message: "Retrieval thresholds and gate configuration saved", type: "success" });
    } catch (err: any) {
      setToast({ message: err.message || "Save error", type: "error" });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDiscard = () => {
    setSettings(initialSettings);
  };

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-5xl pb-24">
      {/* Header */}
      <div className="border-b border-border pb-6">
        <h1 className="font-serif text-2xl font-bold text-content-primary">
          Retrieval Strictness & Fail-Closed Gates
        </h1>
        <p className="text-xs sm:text-sm text-content-muted mt-1">
          Decoupled reranker thresholds, chunk retention floors, and multilingual guardrail gates.
        </p>
      </div>

      {/* Reranker & Fallback Thresholds */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-6">
        <h2 className="text-sm font-semibold text-content-primary flex items-center gap-2">
          <SlidersHorizontal className="w-4 h-4 text-accent" />
          <span>BAAI/bge-reranker-base Calibration</span>
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Reranker Gate Threshold */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <label className="font-medium text-content-primary">
                Reranker Gate Threshold
              </label>
              <span className="font-mono text-accent">
                {settings.RERANKER_GATE_THRESHOLD.toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.10"
              max="0.80"
              step="0.01"
              value={settings.RERANKER_GATE_THRESHOLD}
              onChange={(e) =>
                setSettings({ ...settings, RERANKER_GATE_THRESHOLD: parseFloat(e.target.value) })
              }
              className="w-full accent-accent"
            />
            <p className="text-[11px] text-content-muted leading-relaxed">
              Minimum top score required to pass <code>is_context_relevant=True</code>. Calibrated at 0.28 to cleanly admit valid SLA queries while failing closed on out-of-scope questions.
            </p>
          </div>

          {/* Reranker Chunk Retention Floor */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <label className="font-medium text-content-primary">
                Chunk Retention Floor
              </label>
              <span className="font-mono text-accent">
                {settings.RERANKER_CHUNK_FLOOR.toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.05"
              max="0.50"
              step="0.01"
              value={settings.RERANKER_CHUNK_FLOOR}
              onChange={(e) =>
                setSettings({ ...settings, RERANKER_CHUNK_FLOOR: parseFloat(e.target.value) })
              }
              className="w-full accent-accent"
            />
            <p className="text-[11px] text-content-muted leading-relaxed">
              Once the top candidate passes the gate, any supporting chunk scoring above this floor (or 35% of max score) is preserved in context.
            </p>
          </div>

          {/* Fallback Score Threshold */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <label className="font-medium text-content-primary">
                Dense-Only Fallback Threshold
              </label>
              <span className="font-mono text-accent">
                {settings.FALLBACK_SCORE_THRESHOLD.toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.10"
              max="0.70"
              step="0.01"
              value={settings.FALLBACK_SCORE_THRESHOLD}
              onChange={(e) =>
                setSettings({ ...settings, FALLBACK_SCORE_THRESHOLD: parseFloat(e.target.value) })
              }
              className="w-full accent-accent"
            />
            <p className="text-[11px] text-content-muted leading-relaxed">
              Cosine similarity threshold used exclusively when reranker is bypassed or unavailable.
            </p>
          </div>

          {/* Top K Chunks */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <label className="font-medium text-content-primary">
                Top K Retrieval Candidates
              </label>
              <span className="font-mono text-accent">
                {settings.TOP_K_CHUNKS}
              </span>
            </div>
            <input
              type="range"
              min="3"
              max="20"
              step="1"
              value={settings.TOP_K_CHUNKS}
              onChange={(e) =>
                setSettings({ ...settings, TOP_K_CHUNKS: parseInt(e.target.value, 10) })
              }
              className="w-full accent-accent"
            />
            <p className="text-[11px] text-content-muted leading-relaxed">
              Initial candidate pool retrieved via hybrid dense+sparse vector search before reranking.
            </p>
          </div>
        </div>
      </div>

      {/* Guardrail Gates */}
      <div className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <h2 className="text-sm font-semibold text-content-primary flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-success" />
          <span>Guardrail Gate Toggles</span>
        </h2>

        <div className="space-y-3">
          <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-canvas">
            <div>
              <div className="text-xs font-medium text-content-primary">
                Gate 1 — Context Relevance & Semantic Cutoff
              </div>
              <div className="text-[11px] text-content-muted">
                Fails closed on out-of-scope queries if top reranked score does not meet threshold.
              </div>
            </div>
            <input
              type="checkbox"
              checked={settings.ENABLE_GATE_1}
              onChange={(e) => setSettings({ ...settings, ENABLE_GATE_1: e.target.checked })}
              className="w-4 h-4 accent-accent rounded cursor-pointer"
            />
          </div>

          <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-canvas">
            <div>
              <div className="text-xs font-medium text-content-primary">
                Gate 2 — Grounded Hallucination Prevention
              </div>
              <div className="text-[11px] text-content-muted">
                Validates generated responses against retrieved chunk passages; suppresses fabricated claims.
              </div>
            </div>
            <input
              type="checkbox"
              checked={settings.ENABLE_GATE_2}
              onChange={(e) => setSettings({ ...settings, ENABLE_GATE_2: e.target.checked })}
              className="w-4 h-4 accent-accent rounded cursor-pointer"
            />
          </div>

          <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-canvas">
            <div>
              <div className="text-xs font-medium text-content-primary">
                Gate 3 — Multilingual Query Rewrite & Safety
              </div>
              <div className="text-[11px] text-content-muted">
                Normalizes Hindi, Arabic, and noisy conversational speech into clean canonical search intents.
              </div>
            </div>
            <input
              type="checkbox"
              checked={settings.ENABLE_GATE_3}
              onChange={(e) => setSettings({ ...settings, ENABLE_GATE_3: e.target.checked })}
              className="w-4 h-4 accent-accent rounded cursor-pointer"
            />
          </div>
        </div>
      </div>

      {/* Sticky Save Bar */}
      <StickySaveBar
        isVisible={isDirty}
        onSave={handleSave}
        onDiscard={handleDiscard}
        isSaving={isSaving}
      />

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-6 right-6 z-50">
          <Toast
            message={toast.message}
            type={toast.type}
            onClose={() => setToast(null)}
          />
        </div>
      )}
    </div>
  );
}
