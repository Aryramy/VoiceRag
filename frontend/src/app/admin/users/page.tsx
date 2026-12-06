"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  MailPlus,
  RefreshCw,
  Shield,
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

interface UserRecord {
  id: string;
  email: string;
  full_name: string;
  role: "admin" | "user";
  is_active: boolean;
  token_version: number;
  created_at: string;
  last_login_at?: string | null;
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

  const loadData = useCallback(async () => {
    setIsLoading(true);
    try {
      const [uRes, iRes] = await Promise.all([
        authFetch("/api/admin/users"),
        authFetch("/api/admin/invitations"),
      ]);
      if (uRes.ok) {
        const uData = await uRes.json();
        setUsers(Array.isArray(uData) ? uData : []);
      }
      if (iRes.ok) {
        const iData = await iRes.json();
        setInvitations(Array.isArray(iData) ? iData : []);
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
                  <th className="py-3 px-4">Session Ver.</th>
                  <th className="py-3 px-4">Last Login</th>
                  <th className="py-3 px-4 text-right">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {users.map((u) => {
                  const isSelf = currentUser?.id === u.id;
                  const busy = updatingUserId === u.id;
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
                      <td className="py-3 px-4 font-mono text-content-muted">v{u.token_version}</td>
                      <td className="py-3 px-4 text-content-muted">
                        {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="inline-flex items-center gap-2">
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

      {toast && (
        <div className="fixed bottom-6 right-6 z-50">
          <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />
        </div>
      )}
    </div>
  );
}
