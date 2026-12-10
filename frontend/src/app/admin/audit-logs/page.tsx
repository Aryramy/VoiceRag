"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, RefreshCw, ScrollText, Search } from "lucide-react";
import { authFetch } from "@/lib/apiClient";
import { Badge } from "@/components/ui/Badge";

interface AuditLogEntry {
  id: string;
  actor_email: string;
  action: string;
  target?: string | null;
  details?: string | null;
  request_id?: string | null;
  created_at: string;
}

const ACTION_FILTERS = [
  "ALL",
  "LOGIN_SUCCESS",
  "LOGIN_FAILED",
  "LOGOUT",
  "INVITE_CREATED",
  "INVITE_ACCEPTED",
  "INVITE_REVOKED",
  "INVITE_DELETED",
  "INVITES_CLEANED",
  "ROLE_CHANGED",
  "USER_DEACTIVATED",
  "USER_REACTIVATED",
  "USER_DELETED",
  "ACCESS_DENIED_403",
  "KB_VISIBILITY_CHANGED",
  "KB_VISIBILITY_RECONCILED",
  "RAG_ABSTENTION_GATE",
  "QUOTA_UPDATED",
  "QUOTA_TOPUP",
  "QUOTA_RESET",
  "QUOTA_EXCEEDED",
  "BRANDING_UPDATED",
  "BRANDING_ASSET_UPLOADED",
  "BRANDING_ASSET_REMOVED",
  "BRANDING_RESET",
  "DOCUMENT_VERSION_UPLOADED",
  "DOCUMENT_VERSION_ROLLED_BACK",
];

const PAGE_LIMIT = 25;

export default function AdminAuditLogsPage() {
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [actionFilter, setActionFilter] = useState("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  const loadLogs = useCallback(async () => {
    setIsLoading(true);
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_LIMIT),
        offset: String(offset),
      });
      if (actionFilter && actionFilter !== "ALL") {
        params.set("action", actionFilter);
      }
      if (appliedSearch.trim()) {
        params.set("search", appliedSearch.trim());
      }
      const res = await authFetch(`/api/admin/audit-logs?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setLogs(data.items || []);
        setTotal(Number(data.total || 0));
      }
    } catch (err) {
      console.error("Failed to fetch audit logs:", err);
    } finally {
      setIsLoading(false);
    }
  }, [offset, actionFilter, appliedSearch]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const handleFilterSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setOffset(0);
    setAppliedSearch(searchTerm);
  };

  const badgeVariantForAction = (action: string): "info" | "approved" | "warning" | "danger" | "neutral" => {
    if (
      action.includes("FAILED") ||
      action.includes("DENIED") ||
      action.includes("DEACTIVATED") ||
      action.includes("REVOKED") ||
      action.includes("DELETED") ||
      action.includes("CLEANED") ||
      action.includes("EXCEEDED") ||
      action.includes("ASSET_REMOVED")
    ) {
      return "danger";
    }
    if (
      action.includes("SUCCESS") ||
      action.includes("ACCEPTED") ||
      action.includes("REACTIVATED") ||
      action.includes("TOPUP") ||
      action.includes("BRANDING_UPDATED") ||
      action.includes("ASSET_UPLOADED") ||
      action.includes("DOCUMENT_VERSION_UPLOADED")
    ) {
      return "approved";
    }
    if (
      action.includes("VISIBILITY") ||
      action.includes("ROLE") ||
      action.includes("INVITE") ||
      action.includes("QUOTA") ||
      action.includes("BRANDING_RESET") ||
      action.includes("DOCUMENT_VERSION_ROLLED_BACK")
    ) {
      return "warning";
    }
    if (action.includes("ABSTENTION")) {
      return "info";
    }
    return "neutral";
  };

  const startItem = total === 0 ? 0 : offset + 1;
  const endItem = Math.min(offset + logs.length, total);

  return (
    <div className="p-6 sm:p-8 space-y-6 max-w-6xl pb-20">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary flex items-center gap-2">
            <ScrollText className="w-5 h-5 text-accent" aria-hidden="true" />
            <span>Security Audit Logs</span>
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Append-only authentication, RBAC mutation, visibility transition, and abstention trail.
          </p>
        </div>
        <button
          type="button"
          onClick={loadLogs}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Filter Bar */}
      <search>
        <form
          onSubmit={handleFilterSubmit}
          className="p-4 rounded-xl border border-border bg-surface flex flex-col sm:flex-row gap-3 items-stretch sm:items-end"
        >
          <div className="flex-1 space-y-1">
            <label htmlFor="audit-search" className="text-[11px] font-medium text-content-secondary">
              Search Actor, Target, or Details
            </label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-content-muted absolute left-3 top-2.5" aria-hidden="true" />
              <input
                id="audit-search"
                type="search"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Filter by email, filename, action..."
                className="w-full pl-8 pr-3 py-2 text-xs rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
          </div>

          <div className="w-full sm:w-56 space-y-1">
            <label htmlFor="audit-action-filter" className="text-[11px] font-medium text-content-secondary">
              Action Filter
            </label>
            <select
              id="audit-action-filter"
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setOffset(0);
              }}
              className="w-full px-3 py-2 text-xs rounded-lg bg-canvas border border-border text-content-primary"
            >
              {ACTION_FILTERS.map((act) => (
                <option key={act} value={act}>
                  {act}
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-accent text-white hover:bg-accent-hover text-xs font-medium transition-colors"
          >
            Apply Filters
          </button>
        </form>
      </search>

      {/* Audit Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle">
        <div
          tabIndex={0}
          role="region"
          aria-label="Security Audit Log Entries"
          className="responsive-table-wrapper"
        >
          <table className="w-full text-left text-xs text-content-primary">
            <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
              <tr>
                <th className="py-3 px-4">Timestamp</th>
                <th className="py-3 px-4">Actor</th>
                <th className="py-3 px-4">Action</th>
                <th className="py-3 px-4">Target</th>
                <th className="py-3 px-4">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {logs.map((entry) => (
                <tr key={entry.id} className="hover:bg-surface-hover/50">
                  <td className="py-2.5 px-4 font-mono text-[11px] text-content-muted whitespace-nowrap">
                    {new Date(entry.created_at).toLocaleString()}
                  </td>
                  <th scope="row" className="py-2.5 px-4 font-medium text-left whitespace-nowrap">
                    {entry.actor_email}
                  </th>
                  <td className="py-2.5 px-4 whitespace-nowrap">
                    <Badge variant={badgeVariantForAction(entry.action)}>{entry.action}</Badge>
                  </td>
                  <td className="py-2.5 px-4 font-mono text-[11px] text-content-secondary">
                    {entry.target || "—"}
                  </td>
                  <td className="py-2.5 px-4 text-content-muted max-w-md break-words">
                    {entry.details || "—"}
                  </td>
                </tr>
              ))}
              {logs.length === 0 && !isLoading && (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-content-muted">
                    No matching audit events found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="px-4 py-3 border-t border-border bg-surface-subtle/50 flex items-center justify-between text-xs text-content-muted">
          <span>
            Showing {startItem}–{endItem} of {total} events
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={offset === 0 || isLoading}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_LIMIT))}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-border bg-surface hover:bg-surface-hover disabled:opacity-40"
            >
              <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Previous</span>
            </button>
            <button
              type="button"
              disabled={offset + PAGE_LIMIT >= total || isLoading}
              onClick={() => setOffset((o) => o + PAGE_LIMIT)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-border bg-surface hover:bg-surface-hover disabled:opacity-40"
            >
              <span>Next</span>
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
