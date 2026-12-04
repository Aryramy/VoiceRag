"use client";

import React, { useState, useEffect } from "react";
import { Database, ShieldAlert, Sliders, RefreshCw, AlertTriangle, CheckCircle2 } from "lucide-react";

interface RagTabProps {
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
  activeCollectionDim?: number;
  onOpenMigrationModal: () => void;
}

export const RagTab: React.FC<RagTabProps> = ({
  formSettings,
  originalSettings,
  onFieldChange,
  activeCollectionDim = 384,
  onOpenMigrationModal,
}) => {
  const [reindexStatus, setReindexStatus] = useState<any>(null);
  const [loadingStatus, setLoadingStatus] = useState<boolean>(false);

  const fetchStatus = async () => {
    setLoadingStatus(true);
    try {
      const res = await fetch("/api/rag/reindex/status");
      if (res.ok) {
        const data = await res.json();
        setReindexStatus(data);
      }
    } catch (e) {
      console.error("Failed to fetch reindex status:", e);
    } finally {
      setLoadingStatus(false);
    }
  };

  useEffect(() => {
    fetchStatus();
  }, []);

  const threshold = parseFloat(formSettings["FALLBACK_SCORE_THRESHOLD"] || "0.30");

  return (
    <div className="space-y-6">
      {/* Tab Banner */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg">
        <div className="flex items-center gap-3 mb-2">
          <div className="p-2.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
            <Database className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-white">RAG & Embedded Qdrant Vector DB</h2>
            <p className="text-xs text-slate-400">
              Configure hybrid retrieval parameters, hallucination prevention thresholds, and vector collection migrations.
            </p>
          </div>
        </div>
      </div>

      {/* Active Collection Status Card */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-slate-800/60">
          <div>
            <h3 className="text-sm font-semibold text-white">Active Vector Index Status</h3>
            <p className="text-xs text-slate-400">Embedded Qdrant collection currently serving live voice queries.</p>
          </div>
          <button
            type="button"
            onClick={fetchStatus}
            disabled={loadingStatus}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 text-xs text-slate-300 hover:text-white border border-slate-700"
          >
            <RefreshCw className={`w-3 h-3 ${loadingStatus ? "animate-spin text-indigo-400" : ""}`} />
            Refresh
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">ACTIVE COLLECTION</span>
            <p className="text-sm font-bold text-white font-mono mt-0.5">
              {reindexStatus?.active_collection || formSettings["QDRANT_COLLECTION_NAME"] || "enterprise_kb"}
            </p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">VECTOR DIMENSION</span>
            <p className="text-sm font-bold text-indigo-400 font-mono mt-0.5">
              {activeCollectionDim} Dimensions
            </p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">INDEXED CHUNKS</span>
            <p className="text-sm font-bold text-emerald-400 font-mono mt-0.5">
              {reindexStatus?.total_chunks || 0} Chunks
            </p>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
            <span className="text-[10px] text-slate-500 font-mono">INDEX STATUS</span>
            <p className="text-sm font-bold text-emerald-400 flex items-center gap-1 mt-0.5">
              <CheckCircle2 className="w-3.5 h-3.5" /> Healthy
            </p>
          </div>
        </div>

        {/* Trigger Blue-Green Re-index Button */}
        <div className="pt-2 flex items-center justify-between">
          <p className="text-xs text-slate-400">
            Want to re-embed all documents with a new dimension model without downtime?
          </p>
          <button
            type="button"
            onClick={onOpenMigrationModal}
            className="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white transition-colors shadow-md shadow-indigo-600/20"
          >
            Trigger Blue-Green Re-index
          </button>
        </div>
      </div>

      {/* Strictness Threshold Slider */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Sliders className="w-4 h-4 text-indigo-400" /> Retrieval Strictness Score Threshold
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Queries scoring below this cutoff trigger polite abstention rather than hallucinating answers.
            </p>
          </div>
          <span className="text-sm font-mono font-bold px-2.5 py-1 rounded bg-indigo-500/15 border border-indigo-500/30 text-indigo-300">
            {threshold.toFixed(2)}
          </span>
        </div>

        <input
          type="range"
          min="0.05"
          max="0.95"
          step="0.05"
          value={threshold}
          onChange={(e) => onFieldChange("FALLBACK_SCORE_THRESHOLD", e.target.value)}
          className="w-full accent-indigo-500 bg-slate-800 h-2 rounded-lg cursor-pointer"
        />

        <div className="flex justify-between text-[11px] text-slate-500 font-mono">
          <span>0.05 (Permissive)</span>
          <span>0.30 (Default)</span>
          <span>0.95 (Ultra-Strict)</span>
        </div>

        {/* Strict Abstention Response Text */}
        <div className="pt-3 border-t border-slate-800/60">
          <label className="block text-xs font-medium text-slate-300 mb-1.5">
            Default Strict Abstention Message (FALLBACK_STRICT_RESPONSE)
          </label>
          <textarea
            rows={2}
            value={formSettings["FALLBACK_STRICT_RESPONSE"] || ""}
            onChange={(e) => onFieldChange("FALLBACK_STRICT_RESPONSE", e.target.value)}
            className="w-full bg-slate-900 border border-slate-700/80 rounded-lg p-3 text-xs text-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
          />
        </div>
      </div>

      {/* Storage Paths */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4">
        <h3 className="text-sm font-semibold text-white">Qdrant Storage Paths</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              On-Disk Storage Path (QDRANT_STORAGE_PATH)
            </label>
            <input
              type="text"
              value={formSettings["QDRANT_STORAGE_PATH"] || "./qdrant_storage"}
              onChange={(e) => onFieldChange("QDRANT_STORAGE_PATH", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-xs text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              Active Collection Name (QDRANT_COLLECTION_NAME)
            </label>
            <input
              type="text"
              value={formSettings["QDRANT_COLLECTION_NAME"] || "enterprise_kb"}
              onChange={(e) => onFieldChange("QDRANT_COLLECTION_NAME", e.target.value)}
              className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3.5 py-2 text-xs text-white font-mono focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
          </div>
        </div>
      </div>
    </div>
  );
};
