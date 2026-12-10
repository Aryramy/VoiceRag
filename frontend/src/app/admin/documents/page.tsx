"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  Upload,
  Trash2,
  CheckCircle2,
  XCircle,
  RefreshCw,
  FileText,
  Layers,
  Globe,
  Lock,
  ShieldAlert,
  History,
  RotateCcw,
  FileUp,
  ShieldCheck,
  Loader2,
} from "lucide-react";
import { authFetch } from "@/lib/apiClient";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { Toast } from "@/components/ui/Toast";

const ACCEPTED_FILE_TYPES =
  ".pdf,.docx,.xlsx,.csv,.pptx,.md,.txt,.json,.yaml,.yml,.png,.jpg,.jpeg,.webp";

interface AdminDoc {
  id: number;
  filename: string;
  display_name?: string;
  doc_family_id?: string;
  doc_version?: number;
  version_status?: "indexing" | "staging" | "active" | "superseded" | "failed" | "needs_ocr";
  file_sha256?: string;
  format_type?: string;
  stored_path?: string;
  strict_local_only?: number | boolean;
  delta_reused_chunks?: number;
  delta_embedded_chunks?: number;
  delta_deleted_chunks?: number;
  effective_date?: string;
  updated_at?: string;
  error_detail?: string | null;
  version_count?: number;
  latest_version?: number;
  latest_status?: string;
  latest_version_status?: string;
  latest_error_detail?: string | null;
  chunk_count: number;
  status: string;
  is_approved: boolean | number;
  visibility: "public" | "admin_only" | "quarantined";
  visibility_sync_status?: string;
  uploaded_at: string;
}

interface MigrationReport {
  total_documents: number;
  quarantined_count: number;
  reconcile_needed_count: number;
  quarantined_documents: AdminDoc[];
  reconcile_needed_documents: AdminDoc[];
}

export default function AdminDocumentsPage() {
  const [documents, setDocuments] = useState<AdminDoc[]>([]);
  const [report, setReport] = useState<MigrationReport | null>(null);
  const [uploadVisibility, setUploadVisibility] = useState<"admin_only" | "public">("admin_only");
  const [uploadStrictLocal, setUploadStrictLocal] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadingFamilyId, setUploadingFamilyId] = useState<string | null>(null);
  const [isReindexing, setIsReindexing] = useState(false);
  const [isReconciling, setIsReconciling] = useState(false);
  const [showReindexConfirm, setShowReindexConfirm] = useState(false);
  const [docToDelete, setDocToDelete] = useState<AdminDoc | null>(null);

  // Version History modal state
  const [historyDoc, setHistoryDoc] = useState<AdminDoc | null>(null);
  const [versionHistory, setVersionHistory] = useState<AdminDoc[]>([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [rollbackTarget, setRollbackTarget] = useState<AdminDoc | null>(null);
  const [isRollingBack, setIsRollingBack] = useState(false);

  const [toast, setToast] = useState<{ message: string; type: "success" | "error" | "info" } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const versionInputRef = useRef<HTMLInputElement>(null);
  const pendingVersionFamilyRef = useRef<AdminDoc | null>(null);

  const fetchDocs = useCallback(async (silent = false) => {
    if (!silent) setIsLoading(true);
    try {
      const [docsRes, repRes] = await Promise.all([
        authFetch("/api/admin/documents"),
        authFetch("/api/admin/kb/migration-report"),
      ]);
      if (docsRes.ok) {
        const data = await docsRes.json();
        setDocuments(data.documents || []);
      }
      if (repRes.ok) {
        const rData = await repRes.json();
        setReport(rData);
      }
    } catch (err) {
      console.error("Failed to load admin documents:", err);
    } finally {
      if (!silent) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchDocs();
  }, [fetchDocs]);

  const hasIndexingDocs = documents.some(
    (d) =>
      d.version_status === "indexing" ||
      d.latest_version_status === "indexing" ||
      d.status === "indexing"
  );

  useEffect(() => {
    if (!hasIndexingDocs) return;
    const timer = window.setInterval(() => {
      void fetchDocs(true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [hasIndexingDocs, fetchDocs]);

  const handleToggleApproval = async (doc: AdminDoc) => {
    const nextApproved = !Boolean(doc.is_approved);
    try {
      const res = await authFetch(`/api/admin/documents/${doc.doc_family_id || doc.id}/approval`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_approved: nextApproved }),
      });

      if (!res.ok) throw new Error("Approval update failed");

      setDocuments((prev) =>
        prev.map((d) => (d.id === doc.id ? { ...d, is_approved: nextApproved } : d))
      );
      setToast({
        message: `${doc.display_name || doc.filename} is now ${nextApproved ? "Approved for Grounding" : "Excluded from RAG"}`,
        type: "success",
      });
    } catch (err: any) {
      setToast({ message: err.message || "Failed to update approval", type: "error" });
    }
  };

  const handleToggleStrictLocal = async (doc: AdminDoc) => {
    const nextLocal = !Boolean(doc.strict_local_only);
    try {
      const res = await authFetch(`/api/admin/documents/${doc.doc_family_id || doc.id}/strict-local`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strict_local_only: nextLocal }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Strict local-only update failed");

      setDocuments((prev) =>
        prev.map((d) => (d.id === doc.id ? { ...d, strict_local_only: nextLocal } : d))
      );
      setToast({
        message: `${doc.display_name || doc.filename}: ${nextLocal ? "Strict Local-Only Enabled (Cloud APIs blocked)" : "Cloud & Local providers permitted"}`,
        type: "success",
      });
    } catch (err: any) {
      setToast({ message: err.message || "Failed to update Strict Local-Only setting", type: "error" });
    }
  };

  const handleSetVisibility = async (doc: AdminDoc, nextVis: "public" | "admin_only") => {
    try {
      const res = await authFetch(`/api/admin/kb/${doc.doc_family_id || doc.id}/visibility`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visibility: nextVis }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Visibility update failed");
      }
      setToast({
        message: `${doc.display_name || doc.filename} set to ${nextVis === "public" ? "Public (All Users)" : "Admin Only"} (${data.verified_chunks ?? doc.chunk_count} chunks verified)`,
        type: "success",
      });
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Failed to update visibility", type: "error" });
      await fetchDocs();
    }
  };

  const handleReconcile = async () => {
    setIsReconciling(true);
    try {
      const res = await authFetch("/api/admin/kb/reconcile", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Reconcile failed");
      setToast({
        message: `Reconciled ${(data.reconciled || []).length} documents cleanly`,
        type: "success",
      });
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Reconciliation failed", type: "error" });
    } finally {
      setIsReconciling(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setIsUploading(true);
    const formData = new FormData();
    formData.append("file", file);
    formData.append("visibility", uploadVisibility);
    formData.append("strict_local_only", uploadStrictLocal ? "true" : "false");

    try {
      const res = await authFetch("/api/admin/documents/upload", {
        method: "POST",
        body: formData,
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Upload and ingestion failed");
      }

      if (data.status === "unchanged") {
        setToast({
          message: `${file.name} is identical to active v${data.doc_version} (0 embeddings needed).`,
          type: "info",
        });
      } else {
        setToast({
          message: `Uploaded ${file.name} (${uploadVisibility === "public" ? "Public" : "Admin Only"}${uploadStrictLocal ? ", Strict Local-Only" : ""}).`,
          type: "success",
        });
      }
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Ingestion error", type: "error" });
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const triggerUploadNewVersion = (doc: AdminDoc) => {
    pendingVersionFamilyRef.current = doc;
    versionInputRef.current?.click();
  };

  const handleNewVersionFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    const targetDoc = pendingVersionFamilyRef.current;
    if (!file || !targetDoc) return;
    const famId = targetDoc.doc_family_id || String(targetDoc.id);

    setUploadingFamilyId(famId);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await authFetch(`/api/admin/documents/${encodeURIComponent(famId)}/versions`, {
        method: "POST",
        body: formData,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Version upload failed");
      }

      if (data.version_status === "needs_ocr") {
        setToast({
          message: `v${data.doc_version} needs OCR: ${data.error || "Previous version remains active."}`,
          type: "error",
        });
      } else if (data.status === "failed") {
        setToast({
          message: `v${data.doc_version} failed: ${data.error || "Previous version remains active."}`,
          type: "error",
        });
      } else if (data.status === "unchanged") {
        setToast({
          message: `No content change vs active v${data.doc_version} (0 embeddings spent).`,
          type: "info",
        });
      } else {
        setToast({
          message: `Activated v${data.doc_version} (${file.name}): ${data.embedded_chunks ?? 0} updated · ${data.reused_chunks ?? 0} reused.`,
          type: "success",
        });
      }
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "New version upload failed", type: "error" });
    } finally {
      setUploadingFamilyId(null);
      pendingVersionFamilyRef.current = null;
      if (versionInputRef.current) versionInputRef.current.value = "";
    }
  };

  const openVersionHistory = async (doc: AdminDoc) => {
    const famId = doc.doc_family_id || String(doc.id);
    setHistoryDoc(doc);
    setIsLoadingHistory(true);
    try {
      const res = await authFetch(`/api/admin/documents/${encodeURIComponent(famId)}/versions`);
      if (res.ok) {
        const data = await res.json();
        setVersionHistory(data.versions || []);
      } else {
        setVersionHistory([doc]);
      }
    } catch {
      setVersionHistory([doc]);
    } finally {
      setIsLoadingHistory(false);
    }
  };

  const handleConfirmRollback = async () => {
    if (!historyDoc || !rollbackTarget) return;
    const famId = historyDoc.doc_family_id || String(historyDoc.id);
    const ver = rollbackTarget.doc_version || 1;
    setIsRollingBack(true);
    try {
      const res = await authFetch(
        `/api/admin/documents/${encodeURIComponent(famId)}/versions/${ver}/rollback`,
        { method: "POST" }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Rollback failed");

      setToast({
        message: `Rolled back to v${ver} cleanly as new v${data.doc_version} (${data.reused_chunks ?? 0} reused · ${data.embedded_chunks ?? 0} updated).`,
        type: "success",
      });
      setRollbackTarget(null);
      setHistoryDoc(null);
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Rollback failed", type: "error" });
    } finally {
      setIsRollingBack(false);
    }
  };

  const handleDelete = async () => {
    if (!docToDelete) return;
    const target = docToDelete.doc_family_id || docToDelete.filename;
    try {
      const res = await authFetch(
        `/api/admin/documents/${encodeURIComponent(target)}`,
        { method: "DELETE" }
      );
      if (!res.ok) throw new Error("Delete failed");

      setToast({
        message: `Removed ${docToDelete.display_name || docToDelete.filename} and all version archives`,
        type: "success",
      });
      setDocToDelete(null);
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Delete failed", type: "error" });
    }
  };

  const handleReindex = async () => {
    setShowReindexConfirm(false);
    setIsReindexing(true);
    try {
      const res = await authFetch("/api/admin/rag/reindex", { method: "POST" });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Reindex initiation failed");
      }
      setToast({ message: "Knowledge base re-index queued successfully", type: "success" });
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Re-index error", type: "error" });
    } finally {
      setIsReindexing(false);
    }
  };

  const needsOcrDocs = documents.filter(
    (d) => d.version_status === "needs_ocr" || d.latest_version_status === "needs_ocr" || d.status === "needs_ocr"
  );

  const renderVisibilityCell = (doc: AdminDoc) => {
    if (doc.visibility === "quarantined") {
      return (
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="danger">Quarantined</Badge>
          <button
            type="button"
            onClick={() => handleSetVisibility(doc, "admin_only")}
            className="px-2 py-0.5 rounded border border-border bg-canvas hover:bg-surface-hover text-[11px]"
          >
            Classify Admin Only
          </button>
          <button
            type="button"
            onClick={() => handleSetVisibility(doc, "public")}
            className="px-2 py-0.5 rounded border border-accent/30 text-accent hover:bg-accent/10 text-[11px]"
          >
            Publish Public
          </button>
        </div>
      );
    }

    const nextVis = doc.visibility === "public" ? "admin_only" : "public";
    return (
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => handleSetVisibility(doc, nextVis)}
          data-testid={`toggle-visibility-${doc.filename}`}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
            doc.visibility === "public"
              ? "bg-accent/10 border-accent/30 text-accent hover:bg-accent/20"
              : "bg-warning/10 border-warning/30 text-warning hover:bg-warning/20"
          }`}
          title={`Click to switch to ${nextVis === "public" ? "Public" : "Admin Only"}`}
        >
          {doc.visibility === "public" ? (
            <>
              <Globe className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Public</span>
            </>
          ) : (
            <>
              <Lock className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Admin Only</span>
            </>
          )}
        </button>
        {doc.visibility_sync_status && doc.visibility_sync_status !== "synced" && (
          <Badge variant="warning">{doc.visibility_sync_status}</Badge>
        )}
      </div>
    );
  };

  return (
    <div className="p-6 sm:p-8 space-y-6 max-w-7xl pb-20">
      {/* Header & Multi-Format Upload Bar */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            Knowledge Base, Versions & Privacy
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Ingest PDF, Word, Excel, CSV, PowerPoint, Markdown, JSON/YAML, and Images with zero-downtime delta sync.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs">
            <label htmlFor="upload-visibility-select" className="text-content-muted">
              Visibility:
            </label>
            <select
              id="upload-visibility-select"
              value={uploadVisibility}
              onChange={(e) => setUploadVisibility(e.target.value as "admin_only" | "public")}
              data-testid="upload-visibility-select"
              className="bg-transparent text-content-primary font-medium focus:outline-none"
            >
              <option value="admin_only">Admin Only</option>
              <option value="public">Public (All Users)</option>
            </select>
          </div>

          <label
            className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs cursor-pointer select-none"
            title="Blocks cloud OCR and cloud LLM retrieval (Gemini, OpenAI, OpenRouter, CheaperInference) for sensitive clinic/legal files."
          >
            <input
              type="checkbox"
              checked={uploadStrictLocal}
              onChange={(e) => setUploadStrictLocal(e.target.checked)}
              data-testid="upload-strict-local-toggle"
              className="rounded border-border accent-accent"
            />
            <ShieldCheck className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
            <span className="text-content-primary font-medium">Strict Local-Only</span>
          </label>

          <button
            type="button"
            onClick={() => setShowReindexConfirm(true)}
            disabled={isReindexing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
          >
            <Layers className={`w-3.5 h-3.5 ${isReindexing ? "animate-spin" : ""}`} />
            <span>{isReindexing ? "Re-indexing..." : "Re-index KB"}</span>
          </button>

          <label className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium rounded-lg bg-accent text-white hover:bg-accent-hover cursor-pointer transition-colors shadow-sm">
            <Upload className="w-3.5 h-3.5" />
            <span>{isUploading ? "Ingesting..." : "Upload Document"}</span>
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPTED_FILE_TYPES}
              onChange={handleFileUpload}
              disabled={isUploading}
              data-testid="admin-doc-file-input"
              className="hidden"
            />
          </label>
        </div>
      </div>

      {/* Hidden file input for per-row "Upload New Version" */}
      <input
        ref={versionInputRef}
        type="file"
        accept={ACCEPTED_FILE_TYPES}
        onChange={handleNewVersionFileSelected}
        data-testid="admin-version-file-input"
        className="hidden"
      />

      {/* Fail-Closed Quarantine & Sync Alert Banner */}
      {report && (report.quarantined_count > 0 || report.reconcile_needed_count > 0) && (
        <div
          data-testid="kb-quarantine-banner"
          className="p-4 rounded-xl bg-warning/10 border border-warning/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
        >
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-0.5">
              <div className="font-semibold text-content-primary">
                {report.quarantined_count} Quarantined • {report.reconcile_needed_count} Pending Qdrant Sync
              </div>
              <p className="text-content-muted">
                Quarantined documents fail closed (excluded from RAG for all roles) until classified as Public or Admin Only.
              </p>
            </div>
          </div>
          {report.reconcile_needed_count > 0 && (
            <button
              type="button"
              onClick={handleReconcile}
              disabled={isReconciling}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover font-medium shrink-0"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isReconciling ? "animate-spin" : ""}`} />
              <span>{isReconciling ? "Reconciling..." : "Reconcile Qdrant Payloads"}</span>
            </button>
          )}
        </div>
      )}

      {/* OCR Attention Banner */}
      {needsOcrDocs.length > 0 && (
        <div
          data-testid="kb-needs-ocr-banner"
          className="p-4 rounded-xl bg-warning/10 border border-warning/30 flex items-start gap-2.5 text-xs"
        >
          <ShieldAlert className="w-4 h-4 text-warning shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1">
            <div className="font-semibold text-content-primary">
              {needsOcrDocs.length} Document(s) Need OCR or Text-Searchable Upload
            </div>
            <p className="text-content-muted">
              {needsOcrDocs[0]?.latest_error_detail ||
                needsOcrDocs[0]?.error_detail ||
                "Scanned PDF/image yielded 0 usable chunks. Enable Vision OCR (with Strict Local-Only off) or upload a searchable PDF."}
            </p>
          </div>
        </div>
      )}

      {/* Versioned Documents Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle">
        <div
          tabIndex={0}
          role="region"
          aria-label="Knowledge Base Documents"
          className="responsive-table-wrapper"
        >
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-3 px-4">Document & Format</th>
                <th className="py-3 px-4">Version & Delta</th>
                <th className="py-3 px-4">Visibility & Privacy</th>
                <th className="py-3 px-4">Chunks</th>
                <th className="py-3 px-4">Grounding</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-content-muted">
                    Loading knowledge base...
                  </td>
                </tr>
              ) : documents.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-content-muted">
                    No documents ingested yet. Upload PDF, Word, Excel, PowerPoint, Markdown, or structured files above.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => {
                  const famId = doc.doc_family_id || String(doc.id);
                  const fmtLabel = (doc.format_type || "txt").toUpperCase();
                  const isLocalOnly = Boolean(doc.strict_local_only);
                  const isBusy = uploadingFamilyId === famId;
                  const reused = Number(doc.delta_reused_chunks || 0);
                  const embedded = Number(doc.delta_embedded_chunks || 0);
                  const isIndexing =
                    doc.version_status === "indexing" ||
                    doc.latest_version_status === "indexing" ||
                    doc.status === "indexing";
                  const hasNeedsOcr = doc.version_status === "needs_ocr" || doc.status === "needs_ocr";
                  const hasFailedAttempt =
                    doc.latest_version_status === "needs_ocr" || doc.latest_version_status === "failed";
                  const approveDisabled =
                    hasNeedsOcr || isIndexing || (!doc.is_approved && Number(doc.chunk_count || 0) <= 0);

                  return (
                    <tr key={doc.id} className="hover:bg-surface-hover/50 transition-colors">
                      <th scope="row" className="py-3 px-4 font-medium text-left">
                        <div className="flex items-start gap-2.5">
                          <FileText className="w-4 h-4 text-accent shrink-0 mt-0.5" aria-hidden="true" />
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="truncate max-w-xs font-semibold text-content-primary">
                                {doc.display_name || doc.filename}
                              </span>
                              <span className="px-1.5 py-0.5 rounded bg-surface-subtle border border-border font-mono text-[10px] text-content-muted">
                                {fmtLabel === "IMAGE" ? "IMG" : fmtLabel}
                              </span>
                              {isIndexing && (
                                <Badge variant="thinking" dot={false}>
                                  <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />
                                  <span>Indexing...</span>
                                </Badge>
                              )}
                              {hasNeedsOcr && !isIndexing && (
                                <Badge variant="warning" dot={false}>
                                  Needs OCR
                                </Badge>
                              )}
                            </div>
                            {doc.display_name && doc.display_name !== doc.filename && (
                              <div className="text-[11px] text-content-muted truncate max-w-xs">
                                File: {doc.filename}
                              </div>
                            )}
                            {hasFailedAttempt && doc.latest_version !== doc.doc_version && (
                              <div className="text-[11px] text-warning mt-0.5">
                                Attempt v{doc.latest_version} {doc.latest_version_status}; active v{doc.doc_version} preserved.
                              </div>
                            )}
                          </div>
                        </div>
                      </th>

                      <td className="py-3 px-4">
                        <div className="flex flex-col gap-1">
                          <div className="flex items-center gap-1.5">
                            <Badge variant={isIndexing ? "thinking" : hasNeedsOcr ? "warning" : "info"} dot={false}>
                              v{doc.doc_version || 1}
                            </Badge>
                            {doc.effective_date && (
                              <span className="text-[11px] text-content-muted font-mono">
                                {doc.effective_date}
                              </span>
                            )}
                          </div>
                          {(reused > 0 || embedded > 0) && (
                            <span className="text-[11px] text-content-muted">
                              {embedded} updated · {reused} reused
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="py-3 px-4">
                        <div className="flex flex-col gap-1.5 items-start">
                          {renderVisibilityCell(doc)}
                          <button
                            type="button"
                            onClick={() => handleToggleStrictLocal(doc)}
                            data-testid={`toggle-strict-local-${doc.filename}`}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] border transition-colors ${
                              isLocalOnly
                                ? "bg-accent/10 border-accent/40 text-accent font-medium"
                                : "bg-surface-subtle border-border text-content-muted hover:text-content-primary"
                            }`}
                            title="Toggle Strict Local-Only enforcement (blocks cloud APIs)"
                          >
                            <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                            <span>{isLocalOnly ? "Local-Only Locked" : "Cloud Permitted"}</span>
                          </button>
                        </div>
                      </td>

                      <td className="py-3 px-4 font-mono text-content-muted whitespace-nowrap">
                        {doc.chunk_count} chunks
                      </td>

                      <td className="py-3 px-4">
                        <button
                          type="button"
                          onClick={() => handleToggleApproval(doc)}
                          disabled={approveDisabled}
                          data-testid={`toggle-approval-${doc.filename}`}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
                            approveDisabled
                              ? "bg-surface-subtle border-border text-content-muted opacity-60 cursor-not-allowed"
                              : doc.is_approved
                              ? "bg-success/10 border-success/30 text-success hover:bg-success/20"
                              : "bg-surface-subtle border-border text-content-muted hover:text-content-primary"
                          }`}
                          title={
                            isIndexing
                              ? "Approval locked until background indexing completes"
                              : hasNeedsOcr || (!doc.is_approved && Number(doc.chunk_count || 0) <= 0)
                              ? "Cannot approve a 0-chunk or Needs OCR document"
                              : "Click to toggle approval in Qdrant & SQLite"
                          }
                        >
                          {doc.is_approved ? (
                            <>
                              <CheckCircle2 className="w-3.5 h-3.5 text-success" aria-hidden="true" />
                              <span>Approved</span>
                            </>
                          ) : (
                            <>
                              <XCircle className="w-3.5 h-3.5 text-content-muted" aria-hidden="true" />
                              <span>Excluded</span>
                            </>
                          )}
                        </button>
                      </td>

                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => triggerUploadNewVersion(doc)}
                            disabled={isBusy}
                            data-testid={`upload-new-version-${doc.filename}`}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border bg-surface hover:bg-surface-hover text-[11px] font-medium transition-colors"
                            title="Upload a replacement version via zero-downtime delta sync"
                          >
                            <FileUp className={`w-3.5 h-3.5 ${isBusy ? "animate-pulse" : ""}`} />
                            <span>{isBusy ? "Syncing..." : "New Version"}</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => void openVersionHistory(doc)}
                            data-testid={`history-${doc.filename}`}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border bg-surface hover:bg-surface-hover text-[11px] font-medium transition-colors"
                            title="View version history & rollback"
                          >
                            <History className="w-3.5 h-3.5" />
                            <span>History{doc.version_count && doc.version_count > 1 ? ` (${doc.version_count})` : ""}</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => setDocToDelete(doc)}
                            className="p-1.5 text-danger-content hover:bg-danger/10 rounded-md transition-colors"
                            title="Delete document family and wipe all versions"
                            aria-label={`Delete ${doc.display_name || doc.filename}`}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Version History Modal */}
      <Modal
        isOpen={Boolean(historyDoc)}
        onClose={() => {
          setHistoryDoc(null);
          setRollbackTarget(null);
        }}
        title={`Version History — ${historyDoc?.display_name || historyDoc?.filename || ""}`}
      >
        <div className="space-y-3 text-xs">
          {isLoadingHistory ? (
            <p className="py-4 text-center text-content-muted">Loading version history...</p>
          ) : versionHistory.length === 0 ? (
            <p className="py-4 text-center text-content-muted">No version history available.</p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {versionHistory.map((v) => {
                const isActive = v.version_status === "active";
                const canRollback =
                  !isActive && v.version_status === "superseded" && Boolean(v.stored_path || v.filename);
                return (
                  <div
                    key={v.id}
                    className="p-3 rounded-lg border border-border bg-canvas flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono font-semibold text-content-primary">
                          v{v.doc_version || 1}
                        </span>
                        <Badge
                          variant={
                            isActive
                              ? "approved"
                              : v.version_status === "superseded"
                                ? "neutral"
                                : "danger"
                          }
                        >
                          {v.version_status || v.status}
                        </Badge>
                        <span className="text-content-secondary truncate max-w-[200px]">
                          {v.filename}
                        </span>
                      </div>
                      <div className="text-[11px] text-content-muted font-mono flex flex-wrap gap-x-3 gap-y-0.5">
                        <span>{v.chunk_count} chunks</span>
                        <span>
                          +{v.delta_embedded_chunks || 0} / ={v.delta_reused_chunks || 0} / -
                          {v.delta_deleted_chunks || 0}
                        </span>
                        {v.file_sha256 && <span>sha256:{v.file_sha256.slice(0, 10)}</span>}
                        <span>{v.updated_at || v.uploaded_at}</span>
                      </div>
                      {v.error_detail && (
                        <div className="text-[11px] text-danger">{v.error_detail}</div>
                      )}
                    </div>

                    {canRollback && (
                      <button
                        type="button"
                        onClick={() => setRollbackTarget(v)}
                        data-testid={`rollback-v${v.doc_version}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-border bg-surface hover:bg-surface-hover text-xs font-medium shrink-0"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        <span>Rollback</span>
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </Modal>

      {/* Rollback Confirmation Modal */}
      <Modal
        isOpen={Boolean(rollbackTarget)}
        onClose={() => setRollbackTarget(null)}
        title={`Roll back to v${rollbackTarget?.doc_version}?`}
        description={`Re-activate archived '${rollbackTarget?.filename}' (v${rollbackTarget?.doc_version}) as a new active head version via zero-downtime delta sync.`}
        confirmText={isRollingBack ? "Rolling Back..." : "Confirm Rollback"}
        onConfirm={handleConfirmRollback}
      />

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(docToDelete)}
        onClose={() => setDocToDelete(null)}
        title="Confirm Document Deletion"
        confirmText="Delete Document"
        confirmVariant="danger"
        onConfirm={handleDelete}
      >
        <div className="space-y-3 text-xs text-content-primary">
          <p>
            Are you sure you want to permanently delete{" "}
            <strong>{docToDelete?.display_name || docToDelete?.filename}</strong>?
          </p>
          <p className="text-content-muted">
            All {docToDelete?.version_count || 1} version archive(s) and {docToDelete?.chunk_count} active vector chunks will be wiped from Qdrant and SQLite. This action cannot be undone.
          </p>
        </div>
      </Modal>

      {/* Reindex Confirmation Modal */}
      <Modal
        isOpen={showReindexConfirm}
        onClose={() => setShowReindexConfirm(false)}
        title="Re-index Knowledge Base?"
        description="Re-index all active files while preserving existing document visibility, privacy locks, and approvals?"
        confirmText="Start Re-index"
        onConfirm={handleReindex}
      />

      {toast && (
        <div className="fixed bottom-6 right-6 z-50">
          <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />
        </div>
      )}
    </div>
  );
}
