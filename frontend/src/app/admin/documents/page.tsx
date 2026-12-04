"use client";

import React, { useState, useEffect, useRef } from "react";
import {
  BookOpen,
  Upload,
  Trash2,
  CheckCircle2,
  XCircle,
  RefreshCw,
  FileText,
  AlertTriangle,
  Layers,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { Toast } from "@/components/ui/Toast";

interface AdminDoc {
  id: number;
  filename: string;
  chunk_count: number;
  status: string;
  is_approved: boolean;
  uploaded_at: string;
}

export default function AdminDocumentsPage() {
  const [documents, setDocuments] = useState<AdminDoc[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [isReindexing, setIsReindexing] = useState(false);
  const [docToDelete, setDocToDelete] = useState<AdminDoc | null>(null);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" | "info" } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDocs = async () => {
    setIsLoading(true);
    try {
      const res = await fetch("/api/admin/documents");
      if (res.ok) {
        const data = await res.json();
        setDocuments(data.documents || []);
      }
    } catch (err) {
      console.error("Failed to load admin documents:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDocs();
  }, []);

  const handleToggleApproval = async (doc: AdminDoc) => {
    const nextApproved = !doc.is_approved;
    try {
      const res = await fetch(`/api/admin/documents/${doc.id}/approval`, {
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

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setIsUploading(true);
    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch("/api/upload", {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Upload and ingestion failed");
      }

      setToast({ message: `Successfully ingested and indexed ${file.name}`, type: "success" });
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
      const res = await fetch(`/api/upload?filename=${encodeURIComponent(docToDelete.filename)}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Delete failed");

      setToast({ message: `Removed ${docToDelete.filename} from vector store`, type: "success" });
      setDocToDelete(null);
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Delete failed", type: "error" });
    }
  };

  const handleReindex = async () => {
    if (!confirm("Trigger blue-green collection re-index? This creates a staged collection and swaps zero-downtime.")) {
      return;
    }
    setIsReindexing(true);
    try {
      const res = await fetch("/api/admin/rag/reindex", { method: "POST" });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Reindex initiation failed");
      }
      setToast({ message: "Blue-green re-index initiated successfully", type: "success" });
      await fetchDocs();
    } catch (err: any) {
      setToast({ message: err.message || "Re-index error", type: "error" });
    } finally {
      setIsReindexing(false);
    }
  };

  return (
    <div className="p-6 sm:p-8 space-y-6 max-w-6xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            Knowledge Base & Document Approvals
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Manage ingested documents, toggle verified grounding approval, and trigger vector re-indexing.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={handleReindex}
            disabled={isReindexing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
          >
            <Layers className={`w-3.5 h-3.5 ${isReindexing ? "animate-spin" : ""}`} />
            <span>{isReindexing ? "Re-indexing..." : "Blue-Green Re-index"}</span>
          </button>

          <label className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-accent text-white hover:bg-accent-hover cursor-pointer transition-colors shadow-sm">
            <Upload className="w-3.5 h-3.5" />
            <span>{isUploading ? "Ingesting..." : "Upload Document"}</span>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt,.docx,.md"
              onChange={handleFileUpload}
              disabled={isUploading}
              className="hidden"
            />
          </label>
        </div>
      </div>

      {/* Documents Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-3 px-4">Document</th>
                <th className="py-3 px-4">Chunks</th>
                <th className="py-3 px-4">Uploaded Date</th>
                <th className="py-3 px-4">Grounding Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {isLoading ? (
                <tr>
                  <td colSpan={5} className="py-12 text-center text-content-muted">
                    Loading knowledge base...
                  </td>
                </tr>
              ) : documents.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-12 text-center text-content-muted">
                    No documents ingested yet. Upload your first PDF or document above.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => (
                  <tr key={doc.id} className="hover:bg-surface-hover/50 transition-colors">
                    <td className="py-3 px-4 font-medium flex items-center gap-2">
                      <FileText className="w-4 h-4 text-accent shrink-0" />
                      <span className="truncate max-w-xs">{doc.filename}</span>
                    </td>
                    <td className="py-3 px-4 font-mono text-content-muted">
                      {doc.chunk_count} chunks
                    </td>
                    <td className="py-3 px-4 text-content-muted">
                      {doc.uploaded_at ? new Date(doc.uploaded_at).toLocaleDateString() : "—"}
                    </td>
                    <td className="py-3 px-4">
                      <button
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
                            <CheckCircle2 className="w-3.5 h-3.5 text-success" />
                            <span>Approved</span>
                          </>
                        ) : (
                          <>
                            <XCircle className="w-3.5 h-3.5 text-content-muted" />
                            <span>Excluded</span>
                          </>
                        )}
                      </button>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <button
                        onClick={() => setDocToDelete(doc)}
                        className="p-1.5 text-danger-content hover:bg-danger/10 rounded-md transition-colors"
                        title="Delete document and wipe vector points"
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
