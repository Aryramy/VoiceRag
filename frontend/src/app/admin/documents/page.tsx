"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  Upload,
  Trash2,
  CheckCircle2,
  XCircle,
  RefreshCw,
  FileText,
  AlertTriangle,
  Layers,
  Globe,
  Lock,
  ShieldAlert,
} from "lucide-react";
import { authFetch } from "@/lib/apiClient";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { Toast } from "@/components/ui/Toast";

interface AdminDoc {
  id: number;
  filename: string;
  chunk_count: number;
  status: string;
  is_approved: boolean;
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
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [isReindexing, setIsReindexing] = useState(false);
  const [isReconciling, setIsReconciling] = useState(false);
  const [showReindexConfirm, setShowReindexConfirm] = useState(false);
  const [docToDelete, setDocToDelete] = useState<AdminDoc | null>(null);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" | "info" } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDocs = useCallback(async () => {
    setIsLoading(true);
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
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchDocs();
  }, [fetchDocs]);

  const handleToggleApproval = async (doc: AdminDoc) => {
    const nextApproved = !doc.is_approved;
    try {
      const res = await authFetch(`/api/admin/documents/${doc.id}/approval`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_approved: nextApproved }),
      });

      if (!res.ok) throw new Error("Approval update failed");

      setDocuments((prev) =>
        prev.map((d) => (d.id === doc.id ? { ...d, is_approved: nextApproved } : d))
      );
      setToast({
        message: `${doc.filename} is now ${nextApproved ? "Approved for Grounding" : "Unapproved (Excluded from RAG)"}`,
        type: "success",
      });
    } catch (err: any) {
      setToast({ message: err.message || "Failed to update approval", type: "error" });
    }
  };

  const handleSetVisibility = async (doc: AdminDoc, nextVis: "public" | "admin_only") => {
    try {
      const res = await authFetch(`/api/admin/kb/${doc.id}/visibility`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visibility: nextVis }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Visibility update failed");
      }
      setToast({
        message: `${doc.filename} set to ${nextVis === "public" ? "Public (All Users)" : "Admin Only"} (${data.verified_chunks ?? doc.chunk_count} chunks verified)`,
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

    try {
      const res = await authFetch("/api/admin/documents/upload", {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Upload and ingestion failed");
      }

      setToast({
        message: `Uploaded ${file.name} (${uploadVisibility === "public" ? "Public" : "Admin Only"}). Indexing started.`,
        type: "success",
      });
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Ingestion error", type: "error" });
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDelete = async () => {
    if (!docToDelete) return;
    try {
      const res = await authFetch(
        `/api/admin/documents/${encodeURIComponent(docToDelete.filename)}`,
        { method: "DELETE" }
      );
      if (!res.ok) throw new Error("Delete failed");

      setToast({ message: `Removed ${docToDelete.filename} from vector store`, type: "success" });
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
    <div className="p-6 sm:p-8 space-y-6 max-w-6xl pb-20">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            Knowledge Base, Visibility & Approvals
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Control document role visibility (Public vs. Admin Only), grounding approvals, and vector re-indexing.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2 px-2.5 py-1 rounded-lg border border-border bg-surface text-xs">
            <label htmlFor="upload-visibility-select" className="text-content-muted">
              Upload as:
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

          <button
            type="button"
            onClick={() => setShowReindexConfirm(true)}
            disabled={isReindexing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
          >
            <Layers className={`w-3.5 h-3.5 ${isReindexing ? "animate-spin" : ""}`} />
            <span>{isReindexing ? "Re-indexing..." : "Re-index KB"}</span>
          </button>

          <label className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-accent text-white hover:bg-accent-hover cursor-pointer transition-colors shadow-sm">
            <Upload className="w-3.5 h-3.5" />
            <span>{isUploading ? "Ingesting..." : "Upload Document"}</span>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt,.md"
              onChange={handleFileUpload}
              disabled={isUploading}
              data-testid="admin-doc-file-input"
              className="hidden"
            />
          </label>
        </div>
      </div>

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

      {/* Documents Table */}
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
                <th className="py-3 px-4">Document</th>
                <th className="py-3 px-4">Visibility</th>
                <th className="py-3 px-4">Chunks</th>
                <th className="py-3 px-4">Uploaded Date</th>
                <th className="py-3 px-4">Grounding Status</th>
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
                    No documents ingested yet. Upload your first PDF or document above.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => (
                  <tr key={doc.id} className="hover:bg-surface-hover/50 transition-colors">
                    <th scope="row" className="py-3 px-4 font-medium text-left">
                      <div className="flex items-center gap-2">
                        <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                        <span className="truncate max-w-xs">{doc.filename}</span>
                      </div>
                    </th>
                    <td className="py-3 px-4">{renderVisibilityCell(doc)}</td>
                    <td className="py-3 px-4 font-mono text-content-muted">
                      {doc.chunk_count} chunks
                    </td>
                    <td className="py-3 px-4 text-content-muted">
                      {doc.uploaded_at ? new Date(doc.uploaded_at).toLocaleDateString() : "—"}
                    </td>
                    <td className="py-3 px-4">
                      <button
                        type="button"
                        onClick={() => handleToggleApproval(doc)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
                          doc.is_approved
                            ? "bg-success/10 border-success/30 text-success hover:bg-success/20"
                            : "bg-surface-subtle border-border text-content-muted hover:text-content-primary"
                        }`}
                        title="Click to toggle approval in Qdrant & SQLite"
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
                    <td className="py-3 px-4 text-right">
                      <button
                        type="button"
                        onClick={() => setDocToDelete(doc)}
                        className="p-1.5 text-danger-content hover:bg-danger/10 rounded-md transition-colors"
                        title="Delete document and wipe vector points"
                        aria-label={`Delete ${doc.filename}`}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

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
            <strong>{docToDelete?.filename}</strong>?
          </p>
          <p className="text-content-muted">
            All {docToDelete?.chunk_count} vector chunks will be wiped from Qdrant and SQLite. This action cannot be undone.
          </p>
        </div>
      </Modal>

      {/* Reindex Confirmation Modal */}
      <Modal
        isOpen={showReindexConfirm}
        onClose={() => setShowReindexConfirm(false)}
        title="Re-index Knowledge Base?"
        description="Re-index all files on disk while preserving existing document visibility and approvals?"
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
