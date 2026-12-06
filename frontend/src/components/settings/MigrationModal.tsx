"use client";

import React, { useState, useEffect } from "react";
import { AlertTriangle, RefreshCw, CheckCircle2, X, ArrowRight, ShieldCheck } from "lucide-react";
import { MigrationConflictInfo } from "./types";
import { authFetch } from "@/lib/apiClient";

interface MigrationModalProps {
  conflictInfo: MigrationConflictInfo;
  onClose: () => void;
  onMigrationComplete: () => void;
}

export const MigrationModal: React.FC<MigrationModalProps> = ({
  conflictInfo,
  onClose,
  onMigrationComplete,
}) => {
  const [isMigrating, setIsMigrating] = useState<boolean>(false);
  const [progress, setProgress] = useState<number>(0);
  const [statusMessage, setStatusMessage] = useState<string>("");
  const [migrationDone, setMigrationDone] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string>("");

  const handleStartReindex = async () => {
    setIsMigrating(true);
    setErrorMsg("");
    setStatusMessage("Initializing blue-green reindex collection...");

    try {
      const res = await authFetch("/api/rag/reindex", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_model: conflictInfo.targetModel,
        }),
      });

      if (!res.ok) {
        throw new Error("Failed to queue blue-green re-indexing.");
      }

      // Poll status every 1.5 seconds
      const interval = setInterval(async () => {
        try {
          const pollRes = await fetch("/api/rag/reindex/status");
          if (pollRes.ok) {
            const data = await pollRes.json();
            setProgress(Math.round((data.progress || 0) * 100));
            setStatusMessage(
              `Re-indexing: ${data.processed_files} / ${data.total_files} files (${data.total_chunks} chunks)`
            );

            if (data.status === "completed") {
              clearInterval(interval);
              setIsMigrating(false);
              setMigrationDone(true);
              setStatusMessage("Collection successfully swapped into production!");
            } else if (data.status === "failed") {
              clearInterval(interval);
              setIsMigrating(false);
              setErrorMsg(data.error_message || "Re-indexing encountered an error.");
            }
          }
        } catch (pollErr) {
          console.error("Polling error:", pollErr);
        }
      }, 1500);
    } catch (e: any) {
      setIsMigrating(false);
      setErrorMsg(e.message || "Failed to start re-indexing.");
    }
  };

  if (!conflictInfo.isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-[#111625] border border-slate-700/80 rounded-2xl max-w-lg w-full p-6 shadow-2xl space-y-5 animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-start justify-between pb-3 border-b border-slate-800">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-400">
              <AlertTriangle className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-white">Embedding Dimension Migration Required</h3>
              <p className="text-xs text-slate-400">Vector dimension change detected (HTTP 409 Guard)</p>
            </div>
          </div>
          {!isMigrating && (
            <button
              type="button"
              onClick={onClose}
              className="text-slate-400 hover:text-white transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Dimension Transition Pill */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 flex items-center justify-between">
          <div className="text-center">
            <span className="text-[10px] text-slate-500 font-mono block">CURRENT INDEX</span>
            <span className="text-sm font-bold text-slate-300 font-mono">{conflictInfo.currentDim}d</span>
            <p className="text-[11px] text-slate-400 truncate max-w-[140px]">{conflictInfo.currentModel}</p>
          </div>

          <div className="p-2 rounded-full bg-indigo-500/10 text-indigo-400">
            <ArrowRight className="w-4 h-4" />
          </div>

          <div className="text-center">
            <span className="text-[10px] text-indigo-400 font-mono block">TARGET MODEL</span>
            <span className="text-sm font-bold text-indigo-400 font-mono">{conflictInfo.targetDim}d</span>
            <p className="text-[11px] text-indigo-300 truncate max-w-[140px]">{conflictInfo.targetModel}</p>
          </div>
        </div>

        {/* Explanatory Text */}
        <div className="space-y-2 text-xs text-slate-300 leading-relaxed">
          <p>
            Your active Qdrant knowledge base currently holds vectors in{" "}
            <span className="font-semibold text-white">{conflictInfo.currentDim} dimensions</span>.
            Switching models requires re-embedding all{" "}
            <span className="font-semibold text-white">{conflictInfo.documentCount} document(s)</span>.
          </p>
          <div className="p-3 rounded-lg bg-indigo-950/40 border border-indigo-500/20 flex items-start gap-2.5">
            <ShieldCheck className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5" />
            <p className="text-[11px] text-indigo-200">
              <strong className="text-white">Zero-Downtime Guarantee:</strong> Documents will be re-embedded
              into a secondary versioned collection in the background. Active voice queries continue uninterrupted
              until the atomic swap finishes.
            </p>
          </div>
        </div>

        {/* Progress Display */}
        {isMigrating && (
          <div className="space-y-2 pt-2">
            <div className="flex items-center justify-between text-xs">
              <span className="text-indigo-400 font-medium flex items-center gap-1.5">
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                {statusMessage}
              </span>
              <span className="font-mono text-slate-400">{progress}%</span>
            </div>
            <div className="w-full bg-slate-800 h-2 rounded-full overflow-hidden">
              <div
                className="bg-indigo-500 h-full transition-all duration-300 rounded-full"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>
        )}

        {/* Success Confirmation */}
        {migrationDone && (
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex items-center gap-2 text-xs text-emerald-300 font-medium">
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            {statusMessage}
          </div>
        )}

        {/* Error Feedback */}
        {errorMsg && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {errorMsg}
          </div>
        )}

        {/* Modal Actions */}
        <div className="pt-2 flex items-center justify-end gap-3 border-t border-slate-800">
          {!migrationDone ? (
            <>
              <button
                type="button"
                onClick={onClose}
                disabled={isMigrating}
                className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-300 transition-colors disabled:opacity-50"
              >
                Cancel & Keep Current Embeddings
              </button>
              <button
                type="button"
                onClick={handleStartReindex}
                disabled={isMigrating}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors shadow-lg shadow-indigo-600/20 disabled:opacity-50 flex items-center gap-1.5"
              >
                {isMigrating && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
                Confirm & Run Blue-Green Re-index
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => {
                onClose();
                onMigrationComplete();
              }}
              className="px-5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white transition-colors shadow-lg shadow-emerald-600/20"
            >
              Done & Reload Settings
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
