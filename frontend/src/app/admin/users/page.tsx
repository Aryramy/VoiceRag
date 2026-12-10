"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Coins,
  Copy,
  Gauge,
  KeyRound,
  MailPlus,
  PlusCircle,
  RefreshCw,
  RotateCcw,
  Shield,
  SlidersHorizontal,
  Trash2,
  UserCheck,
  UserMinus,
  Users,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { authFetch } from "@/lib/apiClient";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { Toast } from "@/components/ui/Toast";

type QuotaMode = "daily" | "weekly" | "monthly" | "lifetime";
type QuotaEnforcement = "hard_block" | "soft_warn";

interface UserQuotaSummary {
  user_id: string;
  has_quota_row: boolean;
  quota_mode: QuotaMode;
  period_key: string;
  max_spend_usd: number | null;
  bonus_spend_usd: number;
  effective_max_spend_usd: number | null;
  used_spend_usd: number;
  remaining_spend_usd: number | null;
  spend_pct: number | null;
  max_tokens: number | null;
  bonus_tokens: number;
  effective_max_tokens: number | null;
  used_tokens: number;
  remaining_tokens: number | null;
  tokens_pct: number | null;
  enforcement_mode: QuotaEnforcement;
  warning_threshold_pct: number;
  count_local_tokens: boolean;
  period_reset_at?: string | null;
  is_paused: boolean;
  status: "unlimited" | "ok" | "warning" | "exceeded_soft" | "blocked" | "paused";
  allowed: boolean;
  reason?: string | null;
  bonus_cleared?: boolean;
}

interface UserRecord {
  id: string;
  email: string;
  full_name: string;
  role: "admin" | "user";
  is_active: boolean;
  token_version: number;
  created_at: string;
  last_login_at?: string | null;
  quota?: UserQuotaSummary | null;
}

interface InvitationRecord {
  id: string;
  email: string;
  assigned_role: "admin" | "user";
  invited_by: string;
  expires_at: string;
  used_at?: string | null;
  revoked_at?: string | null;
  created_at: string;
  status: "pending" | "redeemed" | "used" | "revoked" | "expired";
}

export default function AdminUsersPage() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [invitations, setInvitations] = useState<InvitationRecord[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Invite form state
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"user" | "admin">("user");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isSendingInvite, setIsSendingInvite] = useState(false);
  const [createdInviteUrl, setCreatedInviteUrl] = useState<string | null>(null);
  const [copiedInvite, setCopiedInvite] = useState(false);

  // Revoke / action confirmation state
  const [inviteToRevoke, setInviteToRevoke] = useState<InvitationRecord | null>(null);
  const [inviteToDelete, setInviteToDelete] = useState<InvitationRecord | null>(null);
  const [confirmCleanupInvites, setConfirmCleanupInvites] = useState(false);
  const [userToDelete, setUserToDelete] = useState<UserRecord | null>(null);
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false);
  const [updatingUserId, setUpdatingUserId] = useState<string | null>(null);
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" | "info" } | null>(null);

  // Invite initial quota & global defaults state
  const [showInviteQuota, setShowInviteQuota] = useState(false);
  const [invQuotaMode, setInvQuotaMode] = useState<QuotaMode>("monthly");
  const [invMaxSpendUsd, setInvMaxSpendUsd] = useState("");
  const [invMaxTokens, setInvMaxTokens] = useState("");
  const [invEnforcement, setInvEnforcement] = useState<QuotaEnforcement>("hard_block");
  const [invWarnPct, setInvWarnPct] = useState("80");
  const [invCountLocal, setInvCountLocal] = useState(false);

  // Global defaults modal
  const [defaultsModalOpen, setDefaultsModalOpen] = useState(false);
  const [defMode, setDefMode] = useState<QuotaMode>("monthly");
  const [defUsd, setDefUsd] = useState("");
  const [defTokens, setDefTokens] = useState("");
  const [defEnforcement, setDefEnforcement] = useState<QuotaEnforcement>("hard_block");
  const [defWarnPct, setDefWarnPct] = useState("80");
  const [defCountLocal, setDefCountLocal] = useState(false);
  const [defSaving, setDefSaving] = useState(false);

  // Edit user quota modal
  const [quotaEditUser, setQuotaEditUser] = useState<UserRecord | null>(null);
  const [qMode, setQMode] = useState<QuotaMode>("monthly");
  const [qUsd, setQUsd] = useState("");
  const [qTokens, setQTokens] = useState("");
  const [qEnforcement, setQEnforcement] = useState<QuotaEnforcement>("hard_block");
  const [qWarnPct, setQWarnPct] = useState("80");
  const [qCountLocal, setQCountLocal] = useState(false);
  const [qPaused, setQPaused] = useState(false);
  const [qSaving, setQSaving] = useState(false);

  // Top-up & Reset modals
  const [topupUser, setTopupUser] = useState<UserRecord | null>(null);
  const [topupUsd, setTopupUsd] = useState("5.00");
  const [topupTokens, setTopupTokens] = useState("0");
  const [resetUserTarget, setResetUserTarget] = useState<UserRecord | null>(null);
  const [resetClearBonus, setResetClearBonus] = useState(false);

  const loadData = useCallback(async () => {
    setIsLoading(true);
    try {
      const [uRes, iRes, sRes] = await Promise.all([
        authFetch("/api/admin/users"),
        authFetch("/api/admin/invitations"),
        authFetch("/api/settings"),
      ]);
      if (uRes.ok) {
        const uData = await uRes.json();
        setUsers(Array.isArray(uData) ? uData : []);
      }
      if (iRes.ok) {
        const iData = await iRes.json();
        setInvitations(Array.isArray(iData) ? iData : []);
      }
      if (sRes.ok) {
        const sData = await sRes.json();
        const eff = sData?.effective || {};
        const modeVal = (eff.default_quota_mode || "monthly") as QuotaMode;
        const usdVal = String(eff.default_quota_max_spend_usd ?? "");
        const tokVal = String(eff.default_quota_max_tokens ?? "");
        const enfVal = (eff.default_quota_enforcement || "hard_block") as QuotaEnforcement;
        const warnVal = String(eff.default_quota_warning_pct ?? 80);
        const locVal = Boolean(eff.default_quota_count_local_tokens);
        setDefMode(modeVal);
        setDefUsd(usdVal);
        setDefTokens(tokVal);
        setDefEnforcement(enfVal);
        setDefWarnPct(warnVal);
        setDefCountLocal(locVal);
        setInvQuotaMode(modeVal);
        setInvMaxSpendUsd(usdVal);
        setInvMaxTokens(tokVal);
        setInvEnforcement(enfVal);
        setInvWarnPct(warnVal);
        setInvCountLocal(locVal);
      }
    } catch (err: any) {
      setToast({ message: err?.message || "Failed to load users", type: "error" });
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateInvite = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const cleanEmail = inviteEmail.trim();
    if (!cleanEmail || isSendingInvite) return;

    setIsSendingInvite(true);
    setCreatedInviteUrl(null);
    try {
      const payload: Record<string, unknown> = {
        email: cleanEmail,
        assigned_role: inviteRole,
      };
      if (inviteRole === "admin" && confirmPassword) {
        payload.confirm_password = confirmPassword;
      }
      if (showInviteQuota) {
        const parsedUsd = invMaxSpendUsd.trim() !== "" ? Number(invMaxSpendUsd) : null;
        const parsedTok = invMaxTokens.trim() !== "" ? parseInt(invMaxTokens, 10) : null;
        if ((parsedUsd !== null && Number.isNaN(parsedUsd)) || (parsedTok !== null && Number.isNaN(parsedTok))) {
          throw new Error("Invalid initial quota spend or token number.");
        }
        payload.initial_quota = {
          quota_mode: invQuotaMode,
          max_spend_usd: parsedUsd,
          max_tokens: parsedTok,
          enforcement_mode: invEnforcement,
          warning_threshold_pct: Math.max(1, Math.min(99, parseInt(invWarnPct || "80", 10) || 80)),
          count_local_tokens: invCountLocal,
          is_paused: false,
        };
      }
      const res = await authFetch("/api/admin/invitations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Failed to create invitation.");
      }

      setCreatedInviteUrl(data.invite_url || null);
      setInviteEmail("");
      setConfirmPassword("");
      setToast({ message: `Invitation issued for ${data.email}`, type: "success" });
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Failed to issue invitation", type: "error" });
    } finally {
      setIsSendingInvite(false);
    }
  };

  const openEditQuota = (u: UserRecord) => {
    const q = u.quota;
    setQuotaEditUser(u);
    setQMode((q?.quota_mode || "monthly") as QuotaMode);
    setQUsd(q?.max_spend_usd !== null && q?.max_spend_usd !== undefined ? String(q.max_spend_usd) : "");
    setQTokens(q?.max_tokens !== null && q?.max_tokens !== undefined ? String(q.max_tokens) : "");
    setQEnforcement((q?.enforcement_mode || "hard_block") as QuotaEnforcement);
    setQWarnPct(String(q?.warning_threshold_pct ?? 80));
    setQCountLocal(Boolean(q?.count_local_tokens));
    setQPaused(Boolean(q?.is_paused));
  };

  const handleSaveUserQuota = async () => {
    if (!quotaEditUser) return;
    setQSaving(true);
    try {
      const parsedUsd = qUsd.trim() !== "" ? Number(qUsd) : null;
      const parsedTok = qTokens.trim() !== "" ? parseInt(qTokens, 10) : null;
      const res = await authFetch(`/api/admin/users/${encodeURIComponent(quotaEditUser.id)}/quota`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          quota_mode: qMode,
          max_spend_usd: parsedUsd !== null && !Number.isNaN(parsedUsd) ? parsedUsd : null,
          max_tokens: parsedTok !== null && !Number.isNaN(parsedTok) ? parsedTok : null,
          enforcement_mode: qEnforcement,
          warning_threshold_pct: Math.max(1, Math.min(99, parseInt(qWarnPct || "80", 10) || 80)),
          count_local_tokens: qCountLocal,
          is_paused: qPaused,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Failed to save quota.");
      setToast({
        message: data.bonus_cleared
          ? `Quota saved for ${quotaEditUser.email} (stale bonus credits cleared on mode change)`
          : `Quota saved for ${quotaEditUser.email}`,
        type: "success",
      });
      setQuotaEditUser(null);
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Failed to save quota", type: "error" });
    } finally {
      setQSaving(false);
    }
  };

  const handleApplyTopup = async () => {
    if (!topupUser) return;
    setQSaving(true);
    try {
      const addUsd = Math.max(0, Number(topupUsd || 0) || 0);
      const addTok = Math.max(0, parseInt(topupTokens || "0", 10) || 0);
      const res = await authFetch(`/api/admin/users/${encodeURIComponent(topupUser.id)}/quota/topup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ add_spend_usd: addUsd, add_tokens: addTok }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Failed to apply top-up.");
      setToast({ message: `Top-up applied to ${topupUser.email}`, type: "success" });
      setTopupUser(null);
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Top-up failed", type: "error" });
    } finally {
      setQSaving(false);
    }
  };

  const handleConfirmResetWindow = async () => {
    if (!resetUserTarget) return;
    setQSaving(true);
    try {
      const res = await authFetch(`/api/admin/users/${encodeURIComponent(resetUserTarget.id)}/quota/reset`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clear_bonus: resetClearBonus }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Failed to reset usage window.");
      setToast({ message: `Usage window reset for ${resetUserTarget.email}`, type: "success" });
      setResetUserTarget(null);
      setResetClearBonus(false);
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Reset failed", type: "error" });
    } finally {
      setQSaving(false);
    }
  };

  const handleSaveGlobalDefaults = async () => {
    setDefSaving(true);
    try {
      const res = await authFetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          settings: {
            DEFAULT_QUOTA_MODE: defMode,
            DEFAULT_QUOTA_MAX_SPEND_USD: defUsd.trim(),
            DEFAULT_QUOTA_MAX_TOKENS: defTokens.trim(),
            DEFAULT_QUOTA_ENFORCEMENT: defEnforcement,
            DEFAULT_QUOTA_WARNING_PCT: String(Math.max(1, Math.min(99, parseInt(defWarnPct || "80", 10) || 80))),
            DEFAULT_QUOTA_COUNT_LOCAL_TOKENS: defCountLocal ? "true" : "false",
          },
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Failed to update default quota settings.");
      setToast({ message: "Global invite quota defaults updated", type: "success" });
      setDefaultsModalOpen(false);
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Failed to save defaults", type: "error" });
    } finally {
      setDefSaving(false);
    }
  };

  const handleCopyInviteUrl = async () => {
    if (!createdInviteUrl) return;
    await navigator.clipboard.writeText(createdInviteUrl);
    setCopiedInvite(true);
    setTimeout(() => setCopiedInvite(false), 2000);
  };

  const handleRevokeInvite = async () => {
    if (!inviteToRevoke) return;
    try {
      const res = await authFetch(`/api/admin/invitations/${encodeURIComponent(inviteToRevoke.id)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Failed to revoke invitation.");
      }
      setToast({ message: `Revoked invitation for ${inviteToRevoke.email}`, type: "success" });
      setInviteToRevoke(null);
      await loadData();
    } catch (err: any) {
      setToast({ message: err?.message || "Revoke failed", type: "error" });
    }
  };

  const handleUpdateUser = async (target: UserRecord, patch: { role?: "admin" | "user"; is_active?: boolean }) => {
    setUpdatingUserId(target.id);
    try {
      const res = await authFetch(`/api/admin/users/${encodeURIComponent(target.id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Failed to update user.");
      }
      setUsers((prev) => prev.map((u) => (u.id === target.id ? data : u)));
      setToast({ message: `Updated ${target.email}`, type: "success" });
    } catch (err: any) {
      setToast({ message: err?.message || "User update failed", type: "error" });
    } finally {
      setUpdatingUserId(null);
    }
  };

  const handleDeleteUser = async () => {
    if (!userToDelete) return;
    setIsConfirmingDelete(true);
    try {
      const res = await authFetch(`/api/admin/users/${encodeURIComponent(userToDelete.id)}`, {
        method: "DELETE",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Failed to delete user.");
      }
      const deletedEmail = userToDelete.email;
      setUsers((prev) => prev.filter((u) => u.id !== userToDelete.id));
      setUserToDelete(null);
      setToast({ message: `Deleted user ${deletedEmail}`, type: "success" });
    } catch (err: any) {
      setToast({ message: err?.message || "Delete user failed", type: "error" });
    } finally {
      setIsConfirmingDelete(false);
    }
  };

  const handleDeleteInvitation = async () => {
    if (!inviteToDelete) return;
    setIsConfirmingDelete(true);
    try {
      const res = await authFetch(
        `/api/admin/invitations/${encodeURIComponent(inviteToDelete.id)}?purge=true`,
        { method: "DELETE" }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Failed to delete invitation.");
      }
      const deletedEmail = inviteToDelete.email;
      setInvitations((prev) => prev.filter((i) => i.id !== inviteToDelete.id));
      setInviteToDelete(null);
      setToast({ message: `Removed invitation for ${deletedEmail}`, type: "success" });
    } catch (err: any) {
      setToast({ message: err?.message || "Delete invitation failed", type: "error" });
    } finally {
      setIsConfirmingDelete(false);
    }
  };

  const handleCleanupInvitations = async () => {
    setIsConfirmingDelete(true);
    try {
      const res = await authFetch("/api/admin/invitations/cleanup", { method: "DELETE" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Failed to clear invitations.");
      }
      setInvitations((prev) => prev.filter((i) => i.status === "pending"));
      setConfirmCleanupInvites(false);
      setToast({
        message: `Cleared ${Number(data.deleted_count || 0)} non-pending invitation(s)`,
        type: "success",
      });
    } catch (err: any) {
      setToast({ message: err?.message || "Cleanup failed", type: "error" });
    } finally {
      setIsConfirmingDelete(false);
    }
  };

  const nonPendingInvitesCount = invitations.filter((i) => i.status !== "pending").length;

  return (
    <div className="p-6 sm:p-8 space-y-8 max-w-6xl pb-20">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary">
            Users & Invitations
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Issue single-use registration invitations, manage roles, and revoke active sessions cleanly.
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Create Invitation Form */}
      <section className="p-6 rounded-2xl bg-surface border border-border shadow-subtle space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
          <MailPlus className="w-4 h-4 text-accent" aria-hidden="true" />
          <h2>Invite User</h2>
        </div>

        <form method="POST" onSubmit={handleCreateInvite} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
            <div className="field space-y-1.5">
              <label htmlFor="invite-email-input" className="text-xs font-medium text-content-primary">
                Recipient Email
              </label>
              <input
                id="invite-email-input"
                name="email"
                type="email"
                autoComplete="email"
                spellCheck={false}
                autoCapitalize="none"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="colleague@organization.com"
                data-testid="admin-invite-email"
                className="w-full px-3 py-2 text-xs rounded-lg bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
                required
              />
            </div>

            <fieldset className="space-y-1.5">
              <legend className="text-xs font-medium text-content-primary">Assigned Role</legend>
              <div className="flex items-center gap-4 h-9">
                <label className="inline-flex items-center gap-1.5 text-xs text-content-primary cursor-pointer">
                  <input
                    type="radio"
                    name="assigned_role"
                    value="user"
                    checked={inviteRole === "user"}
                    onChange={() => setInviteRole("user")}
                    className="accent-accent"
                  />
                  <span>Normal User (48h)</span>
                </label>
                <label className="inline-flex items-center gap-1.5 text-xs text-content-primary cursor-pointer">
                  <input
                    type="radio"
                    name="assigned_role"
                    value="admin"
                    checked={inviteRole === "admin"}
                    onChange={() => setInviteRole("admin")}
                    className="accent-accent"
                  />
                  <span>Admin (8h)</span>
                </label>
              </div>
            </fieldset>

            <div>
              <button
                type="submit"
                disabled={isSendingInvite}
                data-testid="admin-invite-submit"
                className="w-full py-2 px-4 rounded-lg bg-accent text-white hover:bg-accent-hover text-xs font-medium transition-colors disabled:opacity-50"
              >
                {isSendingInvite ? "Issuing Invitation..." : "Issue Invitation Link"}
              </button>
            </div>
          </div>

          {inviteRole === "admin" && (
            <div className="p-3.5 rounded-xl bg-warning/10 border border-warning/30 space-y-2">
              <label
                htmlFor="invite-confirm-password"
                className="text-xs font-medium text-content-primary flex items-center gap-1.5"
              >
                <KeyRound className="w-3.5 h-3.5 text-warning" aria-hidden="true" />
                <span>Admin Password Confirmation (required if login older than 10 min)</span>
              </label>
              <input
                id="invite-confirm-password"
                name="confirm_password"
                type="password"
                autoComplete="current-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Optional within 10 minutes of sign-in"
                className="w-full max-w-sm px-3 py-2 text-xs rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
          )}

          {/* Optional Initial Quota & Global Defaults */}
          <div className="pt-2 border-t border-border/60 flex flex-wrap items-center justify-between gap-2 text-xs">
            <button
              type="button"
              onClick={() => setShowInviteQuota((v) => !v)}
              className="inline-flex items-center gap-1.5 text-accent hover:underline font-medium"
            >
              <Gauge className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{showInviteQuota ? "Hide Initial Quota Override" : "Customize Initial Usage Quota"}</span>
            </button>
            <button
              type="button"
              onClick={() => setDefaultsModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-border bg-canvas hover:bg-surface-hover text-content-secondary"
            >
              <SlidersHorizontal className="w-3 h-3" aria-hidden="true" />
              <span>Global Invite Defaults</span>
            </button>
          </div>

          {!showInviteQuota && (
            <p className="text-[11px] text-content-muted">
              {inviteRole === "admin"
                ? "Admin invites default to Unlimited unless you set an explicit override above."
                : defUsd || defTokens
                ? `Standard user invites inherit global defaults (${defMode}, ${defUsd ? `$${defUsd}` : "no USD cap"}, ${defTokens ? `${defTokens} tok` : "no token cap"}).`
                : "Standard user invites currently default to Unlimited (configure Global Invite Defaults to auto-cap new users)."}
            </p>
          )}

          {showInviteQuota && (
            <div className="p-3.5 rounded-xl bg-surface-subtle/60 border border-border grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div>
                <label className="block text-content-muted mb-1">Mode</label>
                <select
                  value={invQuotaMode}
                  onChange={(e) => setInvQuotaMode(e.target.value as QuotaMode)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
                >
                  <option value="monthly">Monthly Budget</option>
                  <option value="weekly">Weekly Budget</option>
                  <option value="daily">Daily Budget</option>
                  <option value="lifetime">One-Time Lifetime Credits</option>
                </select>
              </div>
              <div>
                <label className="block text-content-muted mb-1">Max Spend USD (blank = unlimited)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="e.g. 5.00"
                  value={invMaxSpendUsd}
                  onChange={(e) => setInvMaxSpendUsd(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Max Tokens (blank = unlimited)</label>
                <input
                  type="number"
                  step="1000"
                  min="0"
                  placeholder="e.g. 250000"
                  value={invMaxTokens}
                  onChange={(e) => setInvMaxTokens(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Enforcement</label>
                <select
                  value={invEnforcement}
                  onChange={(e) => setInvEnforcement(e.target.value as QuotaEnforcement)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
                >
                  <option value="hard_block">Hard Block</option>
                  <option value="soft_warn">Soft Warn Only</option>
                </select>
              </div>
              <div>
                <label className="block text-content-muted mb-1">Warning Threshold (%)</label>
                <input
                  type="number"
                  min="1"
                  max="99"
                  value={invWarnPct}
                  onChange={(e) => setInvWarnPct(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <label className="flex items-center gap-2 pt-5 cursor-pointer text-content-secondary">
                <input
                  type="checkbox"
                  checked={invCountLocal}
                  onChange={(e) => setInvCountLocal(e.target.checked)}
                />
                <span>Count local free tokens</span>
              </label>
            </div>
          )}
        </form>

        {createdInviteUrl && (
          <div
            data-testid="invite-url-banner"
            className="p-4 rounded-xl bg-success/10 border border-success/30 space-y-2 text-xs"
          >
            <div className="font-semibold text-success">
              One-Time Invitation Link Created (shown once — copy now)
            </div>
            <div className="flex flex-col sm:flex-row sm:items-center gap-2">
              <code
                data-testid="invite-url-value"
                className="flex-1 p-2 rounded bg-canvas border border-border text-[11px] font-mono break-all text-content-primary"
              >
                {createdInviteUrl}
              </code>
              <button
                type="button"
                onClick={handleCopyInviteUrl}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium shrink-0"
              >
                {copiedInvite ? <Check className="w-3.5 h-3.5 text-success" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedInvite ? "Copied" : "Copy Link"}</span>
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Registered Users Table */}
      <section className="space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
          <Users className="w-4 h-4 text-accent" aria-hidden="true" />
          <h2>Registered Accounts ({users.length})</h2>
        </div>

        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle">
          <div
            tabIndex={0}
            role="region"
            aria-label="Registered Accounts"
            className="responsive-table-wrapper"
          >
            <table className="w-full text-left text-xs text-content-primary">
              <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
                <tr>
                  <th className="py-3 px-4">User</th>
                  <th className="py-3 px-4">Role</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Quota &amp; Usage</th>
                  <th className="py-3 px-4">Last Login</th>
                  <th className="py-3 px-4 text-right">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {users.map((u) => {
                  const isSelf = currentUser?.id === u.id;
                  const busy = updatingUserId === u.id;
                  const q = u.quota;
                  const maxPct = Math.min(100, Math.max(q?.spend_pct ?? 0, q?.tokens_pct ?? 0));
                  const barColor =
                    q?.status === "blocked" || q?.status === "paused"
                      ? "bg-danger"
                      : q?.status === "warning" || q?.status === "exceeded_soft"
                      ? "bg-warning"
                      : "bg-success";
                  const qBadgeVariant: "info" | "approved" | "warning" | "danger" | "neutral" =
                    !q || q.status === "unlimited"
                      ? "neutral"
                      : q.status === "blocked" || q.status === "paused"
                      ? "danger"
                      : q.status === "warning" || q.status === "exceeded_soft"
                      ? "warning"
                      : "approved";
                  return (
                    <tr key={u.id} data-testid={`user-row-${u.email}`} className="hover:bg-surface-hover/50">
                      <th scope="row" className="py-3 px-4 font-normal text-left">
                        <div className="font-medium text-content-primary">
                          {u.full_name} {isSelf && <span className="text-[10px] text-accent">(You)</span>}
                        </div>
                        <div className="text-[11px] text-content-muted">{u.email}</div>
                      </th>
                      <td className="py-3 px-4">
                        <Badge variant={u.role === "admin" ? "info" : "neutral"}>
                          {u.role}
                        </Badge>
                      </td>
                      <td className="py-3 px-4">
                        <Badge variant={u.is_active ? "approved" : "danger"}>
                          {u.is_active ? "Active" : "Deactivated"}
                        </Badge>
                      </td>
                      <td className="py-3 px-4 min-w-[200px]">
                        {q && q.has_quota_row ? (
                          <div className="space-y-1">
                            <div className="flex items-center justify-between gap-2 text-[11px]">
                              <span className="font-mono uppercase text-[10px] text-content-muted">
                                {q.quota_mode === "lifetime" ? "Credits" : q.quota_mode}
                              </span>
                              <Badge variant={qBadgeVariant}>{q.status.replace("_", " ")}</Badge>
                            </div>
                            <div className="text-[11px] font-mono text-content-secondary">
                              {q.effective_max_spend_usd !== null
                                ? `$${q.used_spend_usd.toFixed(2)} / $${q.effective_max_spend_usd.toFixed(2)}`
                                : q.effective_max_tokens !== null
                                ? `${q.used_tokens.toLocaleString()} / ${q.effective_max_tokens.toLocaleString()} tok`
                                : `$${q.used_spend_usd.toFixed(2)} (No limit)`}
                            </div>
                            {(q.effective_max_spend_usd !== null || q.effective_max_tokens !== null) && (
                              <div className="w-full h-1.5 rounded-full bg-surface-subtle overflow-hidden">
                                <div className={`h-full ${barColor}`} style={{ width: `${maxPct}%` }} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <span className="text-[11px] text-content-muted font-mono">Unlimited</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-content-muted">
                        {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => openEditQuota(u)}
                            data-testid={`edit-quota-${u.email}`}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border bg-canvas hover:bg-surface-hover text-[11px]"
                            title="Configure spend & token quota"
                          >
                            <Gauge className="w-3 h-3 text-accent" aria-hidden="true" />
                            <span>Quota</span>
                          </button>
                          {q?.has_quota_row && (
                            <>
                              <button
                                type="button"
                                onClick={() => {
                                  setTopupUser(u);
                                  setTopupUsd("5.00");
                                  setTopupTokens("0");
                                }}
                                data-testid={`topup-quota-${u.email}`}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-success/40 text-success hover:bg-success/10 text-[11px]"
                                title="Grant one-off Spend USD or Token top-up"
                              >
                                <PlusCircle className="w-3 h-3" aria-hidden="true" />
                                <span>Top-Up</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setResetUserTarget(u);
                                  setResetClearBonus(false);
                                }}
                                data-testid={`reset-quota-${u.email}`}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border text-content-secondary hover:bg-surface-hover text-[11px]"
                                title="Non-destructive window reset"
                              >
                                <RotateCcw className="w-3 h-3" aria-hidden="true" />
                                <span>Reset</span>
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            disabled={busy || isSelf}
                            onClick={() =>
                              handleUpdateUser(u, { role: u.role === "admin" ? "user" : "admin" })
                            }
                            title={
                              isSelf
                                ? "Cannot demote your own account"
                                : `Switch role to ${u.role === "admin" ? "user" : "admin"}`
                            }
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-border bg-canvas hover:bg-surface-hover text-[11px] disabled:opacity-40"
                          >
                            <Shield className="w-3 h-3" aria-hidden="true" />
                            <span>{u.role === "admin" ? "Make User" : "Make Admin"}</span>
                          </button>
                          <button
                            type="button"
                            disabled={busy || isSelf}
                            onClick={() => handleUpdateUser(u, { is_active: !u.is_active })}
                            title={
                              isSelf
                                ? "Cannot deactivate your own account"
                                : u.is_active
                                ? "Deactivate & revoke sessions"
                                : "Reactivate user"
                            }
                            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] disabled:opacity-40 ${
                              u.is_active
                                ? "border-danger/30 text-danger-content hover:bg-danger/10"
                                : "border-success/30 text-success hover:bg-success/10"
                            }`}
                          >
                            {u.is_active ? (
                              <>
                                <UserMinus className="w-3 h-3" aria-hidden="true" />
                                <span>Deactivate</span>
                              </>
                            ) : (
                              <>
                                <UserCheck className="w-3 h-3" aria-hidden="true" />
                                <span>Reactivate</span>
                              </>
                            )}
                          </button>
                          {u.role !== "admin" && (
                            <button
                              type="button"
                              disabled={busy || u.is_active}
                              onClick={() => setUserToDelete(u)}
                              data-testid={`delete-user-${u.email}`}
                              title={
                                u.is_active
                                  ? "Deactivate user before deleting"
                                  : `Permanently delete ${u.email}`
                              }
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-danger/40 text-danger-content hover:bg-danger/15 text-[11px] disabled:opacity-40"
                            >
                              <Trash2 className="w-3 h-3" aria-hidden="true" />
                              <span>Delete</span>
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {users.length === 0 && !isLoading && (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-content-muted">
                      No users found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Invitations History Table */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-content-primary">
            Invitations ({invitations.length})
          </h2>
          {nonPendingInvitesCount > 0 && (
            <button
              type="button"
              onClick={() => setConfirmCleanupInvites(true)}
              data-testid="cleanup-invitations-btn"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-danger/30 text-danger-content hover:bg-danger/10 text-xs font-medium transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Clear Redeemed/Revoked ({nonPendingInvitesCount})</span>
            </button>
          )}
        </div>
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-subtle">
          <div
            tabIndex={0}
            role="region"
            aria-label="User Invitations"
            className="responsive-table-wrapper"
          >
            <table className="w-full text-left text-xs text-content-primary">
              <thead className="bg-surface-subtle text-content-muted font-mono uppercase text-[10px] tracking-wider border-b border-border">
                <tr>
                  <th className="py-3 px-4">Invited Email</th>
                  <th className="py-3 px-4">Assigned Role</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Invited By</th>
                  <th className="py-3 px-4">Expires</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {invitations.map((inv) => (
                  <tr key={inv.id} className="hover:bg-surface-hover/50">
                    <th scope="row" className="py-3 px-4 font-medium text-left">
                      {inv.email}
                    </th>
                    <td className="py-3 px-4">
                      <Badge variant={inv.assigned_role === "admin" ? "info" : "neutral"}>
                        {inv.assigned_role}
                      </Badge>
                    </td>
                    <td className="py-3 px-4">
                      <Badge
                        variant={
                          inv.status === "pending"
                            ? "warning"
                            : inv.status === "redeemed" || inv.status === "used"
                            ? "approved"
                            : "danger"
                        }
                      >
                        {inv.status}
                      </Badge>
                    </td>
                    <td className="py-3 px-4 text-content-muted">{inv.invited_by}</td>
                    <td className="py-3 px-4 text-content-muted">
                      {new Date(inv.expires_at).toLocaleString()}
                    </td>
                    <td className="py-3 px-4 text-right">
                      {inv.status === "pending" ? (
                        <button
                          type="button"
                          onClick={() => setInviteToRevoke(inv)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-danger/30 text-danger-content hover:bg-danger/10 text-[11px]"
                        >
                          <Trash2 className="w-3 h-3" aria-hidden="true" />
                          <span>Revoke</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setInviteToDelete(inv)}
                          data-testid={`delete-invite-${inv.email}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-danger/30 text-danger-content hover:bg-danger/10 text-[11px]"
                        >
                          <Trash2 className="w-3 h-3" aria-hidden="true" />
                          <span>Delete</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {invitations.length === 0 && !isLoading && (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-content-muted">
                      No invitations created yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <Modal
        isOpen={Boolean(inviteToRevoke)}
        onClose={() => setInviteToRevoke(null)}
        title="Revoke Invitation?"
        description={`Revoke pending invitation for ${inviteToRevoke?.email}? The link will immediately stop working.`}
        confirmText="Revoke Invitation"
        confirmVariant="danger"
        onConfirm={handleRevokeInvite}
      />

      <Modal
        isOpen={Boolean(userToDelete)}
        onClose={() => setUserToDelete(null)}
        title="Permanently Delete User?"
        description={`Delete ${userToDelete?.full_name} (${userToDelete?.email})? Active sessions and user-owned chat history will be removed immediately while audit logs and historical usage metrics remain intact. This cannot be undone.`}
        confirmText="Delete User"
        confirmVariant="danger"
        isConfirming={isConfirmingDelete}
        onConfirm={handleDeleteUser}
      />

      <Modal
        isOpen={Boolean(inviteToDelete)}
        onClose={() => setInviteToDelete(null)}
        title="Remove Invitation Record?"
        description={`Delete the ${inviteToDelete?.status} invitation record for ${inviteToDelete?.email}?`}
        confirmText="Delete Invitation"
        confirmVariant="danger"
        isConfirming={isConfirmingDelete}
        onConfirm={handleDeleteInvitation}
      />

      <Modal
        isOpen={confirmCleanupInvites}
        onClose={() => setConfirmCleanupInvites(false)}
        title="Clear Redeemed & Revoked Invitations?"
        description={`Permanently remove ${nonPendingInvitesCount} non-pending (redeemed, revoked, or expired) invitation record(s)? Pending invitations will not be affected.`}
        confirmText="Clear Non-Pending"
        confirmVariant="danger"
        isConfirming={isConfirmingDelete}
        onConfirm={handleCleanupInvitations}
      />

      <Modal
        isOpen={Boolean(quotaEditUser)}
        onClose={() => setQuotaEditUser(null)}
        title={`Edit Quota — ${quotaEditUser?.full_name || ""}`}
        description={`Configure Spend (USD) & Token quota for ${quotaEditUser?.email}.`}
        confirmText="Save Quota"
        confirmVariant="primary"
        isConfirming={qSaving}
        onConfirm={handleSaveUserQuota}
      >
        <div className="space-y-3 text-xs">
          {quotaEditUser?.quota?.has_quota_row &&
            quotaEditUser.quota.quota_mode !== qMode &&
            ((quotaEditUser.quota.bonus_spend_usd || 0) > 0 || (quotaEditUser.quota.bonus_tokens || 0) > 0) && (
              <div className="p-2.5 rounded-lg bg-warning/15 border border-warning/40 text-warning flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  Changing quota mode from <strong>{quotaEditUser.quota.quota_mode}</strong> to{" "}
                  <strong>{qMode}</strong> will clear existing bonus credits ($
                  {quotaEditUser.quota.bonus_spend_usd.toFixed(2)} /{" "}
                  {quotaEditUser.quota.bonus_tokens.toLocaleString()} tok).
                </span>
              </div>
            )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-content-muted mb-1">Quota Mode</label>
              <select
                value={qMode}
                onChange={(e) => setQMode(e.target.value as QuotaMode)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              >
                <option value="monthly">Monthly Budget</option>
                <option value="weekly">Weekly Budget</option>
                <option value="daily">Daily Budget</option>
                <option value="lifetime">Lifetime Credits</option>
              </select>
            </div>
            <div>
              <label className="block text-content-muted mb-1">Enforcement Mode</label>
              <select
                value={qEnforcement}
                onChange={(e) => setQEnforcement(e.target.value as QuotaEnforcement)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              >
                <option value="hard_block">Hard Block</option>
                <option value="soft_warn">Soft Warn Only</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-content-muted mb-1">Max Spend USD (blank = unlimited)</label>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="Unlimited"
                value={qUsd}
                onChange={(e) => setQUsd(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
            <div>
              <label className="block text-content-muted mb-1">Max Tokens (blank = unlimited)</label>
              <input
                type="number"
                step="1000"
                min="0"
                placeholder="Unlimited"
                value={qTokens}
                onChange={(e) => setQTokens(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 items-center">
            <div>
              <label className="block text-content-muted mb-1">Warning Threshold (%)</label>
              <input
                type="number"
                min="1"
                max="99"
                value={qWarnPct}
                onChange={(e) => setQWarnPct(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
            <label className="flex items-center gap-2 pt-4 cursor-pointer">
              <input type="checkbox" checked={qCountLocal} onChange={(e) => setQCountLocal(e.target.checked)} />
              <span>Count local free tokens</span>
            </label>
          </div>
          <label className="flex items-center gap-2 p-2.5 rounded-lg border border-danger/30 bg-danger/5 text-danger-content cursor-pointer">
            <input type="checkbox" checked={qPaused} onChange={(e) => setQPaused(e.target.checked)} />
            <span>Pause account usage immediately (blocks all chat &amp; voice)</span>
          </label>
        </div>
      </Modal>

      <Modal
        isOpen={Boolean(topupUser)}
        onClose={() => setTopupUser(null)}
        title={`Top-Up Credits — ${topupUser?.full_name || ""}`}
        description={
          topupUser?.quota?.quota_mode === "lifetime"
            ? "Adds permanent Spend USD or Token credits to this user's lifetime balance."
            : `Adds one-off Spend USD or Token bonus scoped strictly to period ${topupUser?.quota?.period_key || ""}.`
        }
        confirmText="Apply Top-Up"
        confirmVariant="primary"
        isConfirming={qSaving}
        onConfirm={handleApplyTopup}
      >
        <div className="grid grid-cols-2 gap-3 text-xs">
          <div>
            <label className="block text-content-muted mb-1">Add Spend USD ($)</label>
            <input
              type="number"
              step="0.50"
              min="0"
              value={topupUsd}
              onChange={(e) => setTopupUsd(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
            />
          </div>
          <div>
            <label className="block text-content-muted mb-1">Add Tokens</label>
            <input
              type="number"
              step="10000"
              min="0"
              value={topupTokens}
              onChange={(e) => setTopupTokens(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
            />
          </div>
        </div>
      </Modal>

      <Modal
        isOpen={Boolean(resetUserTarget)}
        onClose={() => setResetUserTarget(null)}
        title="Reset Usage Window?"
        description={`Reset current quota usage counter for ${resetUserTarget?.email} to $0.00 / 0 tokens? Historical telemetry in Analytics stays intact.`}
        confirmText="Reset Window"
        confirmVariant="danger"
        isConfirming={qSaving}
        onConfirm={handleConfirmResetWindow}
      >
        <label className="flex items-center gap-2 text-xs text-content-secondary cursor-pointer">
          <input
            type="checkbox"
            checked={resetClearBonus}
            onChange={(e) => setResetClearBonus(e.target.checked)}
          />
          <span>Also clear active top-up bonus credits</span>
        </label>
      </Modal>

      <Modal
        isOpen={defaultsModalOpen}
        onClose={() => setDefaultsModalOpen(false)}
        title="Global Invite Quota Defaults"
        description="Applied automatically to newly invited non-admin users when no per-invite override is supplied. Admin invites remain Unlimited by default."
        confirmText="Save Defaults"
        confirmVariant="primary"
        isConfirming={defSaving}
        onConfirm={handleSaveGlobalDefaults}
      >
        <div className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-content-muted mb-1">Default Mode</label>
              <select
                value={defMode}
                onChange={(e) => setDefMode(e.target.value as QuotaMode)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              >
                <option value="monthly">Monthly Budget</option>
                <option value="weekly">Weekly Budget</option>
                <option value="daily">Daily Budget</option>
                <option value="lifetime">Lifetime Credits</option>
              </select>
            </div>
            <div>
              <label className="block text-content-muted mb-1">Default Enforcement</label>
              <select
                value={defEnforcement}
                onChange={(e) => setDefEnforcement(e.target.value as QuotaEnforcement)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              >
                <option value="hard_block">Hard Block</option>
                <option value="soft_warn">Soft Warn Only</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-content-muted mb-1">Default Max Spend USD</label>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="Blank = Unlimited"
                value={defUsd}
                onChange={(e) => setDefUsd(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
            <div>
              <label className="block text-content-muted mb-1">Default Max Tokens</label>
              <input
                type="number"
                step="1000"
                min="0"
                placeholder="Blank = Unlimited"
                value={defTokens}
                onChange={(e) => setDefTokens(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 items-center">
            <div>
              <label className="block text-content-muted mb-1">Default Warning (%)</label>
              <input
                type="number"
                min="1"
                max="99"
                value={defWarnPct}
                onChange={(e) => setDefWarnPct(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-canvas border border-border text-content-primary"
              />
            </div>
            <label className="flex items-center gap-2 pt-4 cursor-pointer">
              <input type="checkbox" checked={defCountLocal} onChange={(e) => setDefCountLocal(e.target.checked)} />
              <span>Count local free tokens</span>
            </label>
          </div>
        </div>
      </Modal>

      {toast && (
        <div className="fixed bottom-6 right-6 z-50">
          <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />
        </div>
      )}
    </div>
  );
}
