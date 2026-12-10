"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  MessageSquare,
  Plus,
  Trash2,
  Edit2,
  Check,
  X,
  Sun,
  Moon,
  Shield,
  BookOpen,
  LogOut,
  User as UserIcon,
} from "lucide-react";
import { SidebarShell } from "@/components/ui/SidebarShell";
import { Modal } from "@/components/ui/Modal";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { useAuth } from "@/context/AuthContext";
import { useBranding } from "@/context/BrandingContext";
import type { ClientQuotaStatus } from "@/lib/quotaTypes";

export interface SessionItem {
  session_id: string;
  created_at: string;
  title: string;
}

interface ClientSidebarProps {
  sessions: SessionItem[];
  activeSessionId: string | null;
  onSelectSession: (sessionId: string) => void;
  onNewChat: () => void;
  onRenameSession: (sessionId: string, newTitle: string) => Promise<void>;
  onDeleteSession: (sessionId: string) => Promise<void>;
  onOpenSourcesDrawer: () => void;
  approvedSourcesCount?: number;
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
  isMobileOpen?: boolean;
  onCloseMobile?: () => void;
  quotaStatus?: ClientQuotaStatus | null;
}

export const ClientSidebar = React.memo(function ClientSidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewChat,
  onRenameSession,
  onDeleteSession,
  onOpenSourcesDrawer,
  approvedSourcesCount = 0,
  isCollapsed = false,
  onToggleCollapse,
  isMobileOpen = false,
  onCloseMobile,
  quotaStatus,
}: ClientSidebarProps) {
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [sessionToDelete, setSessionToDelete] = useState<SessionItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isDark, setIsDark] = useState(true);
  const { user, isAdmin, logout } = useAuth();
  const { branding } = useBranding();
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  useEffect(() => {
    if (typeof document !== "undefined") {
      setIsDark(document.documentElement.classList.contains("dark"));
    }
  }, []);

  const handleLogout = async () => {
    setIsLoggingOut(true);
    await logout();
  };

  // Toggle Theme
  const toggleTheme = () => {
    const nextDark = !isDark;
    setIsDark(nextDark);
    if (nextDark) {
      document.documentElement.classList.add("dark");
      document.documentElement.setAttribute("data-theme", "dark");
      localStorage.setItem("voicerag_theme", "dark");
    } else {
      document.documentElement.classList.remove("dark");
      document.documentElement.setAttribute("data-theme", "light");
      localStorage.setItem("voicerag_theme", "light");
    }
  };

  // Group sessions by date
  const now = new Date();
  const todaySessions: SessionItem[] = [];
  const yesterdaySessions: SessionItem[] = [];
  const olderSessions: SessionItem[] = [];

  sessions.forEach((s) => {
    try {
      const created = new Date(s.created_at || Date.now());
      const diffDays = Math.floor((now.getTime() - created.getTime()) / (1000 * 3600 * 24));
      if (diffDays <= 0) {
        todaySessions.push(s);
      } else if (diffDays === 1) {
        yesterdaySessions.push(s);
      } else {
        olderSessions.push(s);
      }
    } catch {
      olderSessions.push(s);
    }
  });

  const startRename = (s: SessionItem) => {
    setEditingSessionId(s.session_id);
    setEditTitle(s.title || "New Chat");
  };

  const handleSaveRename = async (sessionId: string) => {
    if (!editTitle.trim()) {
      setEditingSessionId(null);
      return;
    }
    await onRenameSession(sessionId, editTitle.trim());
    setEditingSessionId(null);
  };

  const confirmDelete = async () => {
    if (!sessionToDelete) return;
    setIsDeleting(true);
    try {
      await onDeleteSession(sessionToDelete.session_id);
      setSessionToDelete(null);
    } finally {
      setIsDeleting(false);
    }
  };

  const renderSessionGroup = (title: string, list: SessionItem[]) => {
    if (list.length === 0) return null;
    return (
      <div className="mb-4">
        {!isCollapsed && (
          <div className="px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-content-muted">
            {title}
          </div>
        )}
        <div className="space-y-0.5">
          {list.map((s) => {
            const isActive = s.session_id === activeSessionId;
            const isEditing = s.session_id === editingSessionId;

            if (isEditing) {
              return (
                <div
                  key={s.session_id}
                  className="flex items-center gap-1 px-2 py-1.5 bg-surface border border-accent rounded-lg"
                >
                  <input
                    type="text"
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSaveRename(s.session_id);
                      if (e.key === "Escape") setEditingSessionId(null);
                    }}
                    autoFocus
                    className="flex-1 bg-transparent text-xs text-content-primary focus:outline-none"
                  />
                  <button
                    onClick={() => handleSaveRename(s.session_id)}
                    className="p-1 text-success hover:bg-success-subtle rounded"
                  >
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => setEditingSessionId(null)}
                    className="p-1 text-content-muted hover:bg-surface-hover rounded"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              );
            }

            return (
              <div
                key={s.session_id}
                onClick={() => {
                  onSelectSession(s.session_id);
                  onCloseMobile?.();
                }}
                className={`group relative flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
                  isActive
                    ? "bg-surface-hover text-content-primary font-semibold shadow-subtle border border-border"
                    : "text-content-secondary hover:bg-surface-hover hover:text-content-primary"
                }`}
                title={s.title}
              >
                <div className="flex items-center gap-2 truncate flex-1 mr-1">
                  <MessageSquare className="w-3.5 h-3.5 shrink-0 text-content-muted" />
                  <span className="truncate">{s.title || "Conversation"}</span>
                </div>

                {!isCollapsed && (
                  <div className="opacity-0 group-hover:opacity-100 flex items-center gap-1 transition-opacity">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        startRename(s);
                      }}
                      title="Rename conversation"
                      className="p-1 text-content-muted hover:text-content-primary rounded hover:bg-surface transition-colors"
                    >
                      <Edit2 className="w-3 h-3" />
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setSessionToDelete(s);
                      }}
                      title="Delete conversation"
                      className="p-1 text-content-muted hover:text-danger rounded hover:bg-danger-subtle transition-colors"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <>
      {isMobileOpen && (
        <div
          onClick={onCloseMobile}
          aria-hidden="true"
          className="fixed inset-0 z-30 bg-black/40 backdrop-blur-[2px] lg:hidden transition-opacity"
        />
      )}
      <div
        className={`fixed lg:relative inset-y-0 left-0 z-40 h-full transition-transform duration-200 ease-out lg:translate-x-0 ${
          isMobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
      <SidebarShell
        isCollapsed={isCollapsed}
        onToggleCollapse={() => {
          if (typeof window !== "undefined" && window.innerWidth < 1024 && onCloseMobile) {
            onCloseMobile();
          } else {
            onToggleCollapse?.();
          }
        }}
        header={
          <div className="flex items-center gap-2 min-w-0">
            <BrandLogo branding={branding} variant="mark" />
            <div className="min-w-0 flex items-center">
              <span className="font-semibold text-sm text-content-primary tracking-tight truncate">
                {branding.app_title}
              </span>
              <span className="ml-1.5 text-[10px] uppercase font-semibold text-content-muted px-1 py-0.2 rounded bg-surface-subtle border border-border shrink-0">
                {isAdmin ? "Admin" : "Workspace"}
              </span>
            </div>
          </div>
        }
        footer={
          <div className="space-y-1">
            {/* Knowledge Base Sources Drawer Trigger */}
            <button
              onClick={onOpenSourcesDrawer}
              className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
              title="View Approved Knowledge Base Sources"
            >
              <div className="flex items-center gap-2 truncate">
                <BookOpen className="w-3.5 h-3.5 text-accent shrink-0" />
                {!isCollapsed && <span className="truncate">Knowledge Sources</span>}
              </div>
              {!isCollapsed && approvedSourcesCount > 0 && (
                <span className="text-[11px] font-mono px-1.5 py-0.2 rounded bg-accent-subtle text-accent border border-accent/20">
                  {approvedSourcesCount}
                </span>
              )}
            </button>

            {/* Theme Toggle */}
            <button
              onClick={toggleTheme}
              className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover transition-colors"
              title={isDark ? "Switch to Light Mode" : "Switch to Dark Mode"}
            >
              {isDark ? (
                <>
                  <Sun className="w-3.5 h-3.5 text-warning shrink-0" />
                  {!isCollapsed && <span>Light Mode</span>}
                </>
              ) : (
                <>
                  <Moon className="w-3.5 h-3.5 text-accent shrink-0" />
                  {!isCollapsed && <span>Dark Mode</span>}
                </>
              )}
            </button>

            {/* Admin Console Link — strictly hidden from non-admin users */}
            {isAdmin && (
              <Link
                href="/admin"
                data-testid="nav-admin-console"
                className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-medium text-content-secondary hover:text-accent hover:bg-accent-subtle transition-colors"
                title={`Admin ${branding.admin_portal_title}`}
              >
                <Shield className="w-3.5 h-3.5 shrink-0" />
                {!isCollapsed && <span>{branding.admin_portal_title}</span>}
              </Link>
            )}

            {/* Compact Usage Quota Meter */}
            {!isCollapsed && quotaStatus && quotaStatus.has_quota_row && (
              <div
                data-testid="sidebar-quota-meter"
                className="px-2.5 py-2 rounded-lg bg-surface-subtle/60 border border-border/70 space-y-1.5"
              >
                <div className="flex items-center justify-between gap-1 text-[10px]">
                  <span className="font-mono uppercase text-content-muted">
                    {quotaStatus.quota_mode === "lifetime" ? "Credits" : `${quotaStatus.quota_mode} Quota`}
                  </span>
                  <span
                    className={`font-semibold uppercase font-mono ${
                      quotaStatus.status === "blocked" || quotaStatus.status === "paused"
                        ? "text-danger-content"
                        : quotaStatus.status === "warning" || quotaStatus.status === "exceeded_soft"
                        ? "text-warning"
                        : "text-success"
                    }`}
                  >
                    {quotaStatus.status.replace("_", " ")}
                  </span>
                </div>
                {quotaStatus.effective_max_spend_usd !== null && (
                  <div className="flex items-center justify-between text-[11px] font-mono text-content-primary">
                    <span>Spend</span>
                    <span>
                      ${quotaStatus.used_spend_usd.toFixed(2)} / ${quotaStatus.effective_max_spend_usd.toFixed(2)}
                    </span>
                  </div>
                )}
                {quotaStatus.effective_max_tokens !== null && (
                  <div className="flex items-center justify-between text-[11px] font-mono text-content-secondary">
                    <span>Tokens</span>
                    <span>
                      {quotaStatus.used_tokens.toLocaleString()} / {quotaStatus.effective_max_tokens.toLocaleString()}
                    </span>
                  </div>
                )}
                {(quotaStatus.effective_max_spend_usd !== null || quotaStatus.effective_max_tokens !== null) && (
                  <div className="w-full h-1.5 rounded-full bg-surface overflow-hidden border border-border/40">
                    <div
                      className={`h-full transition-all ${
                        quotaStatus.status === "blocked" || quotaStatus.status === "paused"
                          ? "bg-danger"
                          : quotaStatus.status === "warning" || quotaStatus.status === "exceeded_soft"
                          ? "bg-warning"
                          : "bg-success"
                      }`}
                      style={{
                        width: `${Math.min(
                          100,
                          Math.max(quotaStatus.spend_pct ?? 0, quotaStatus.tokens_pct ?? 0)
                        )}%`,
                      }}
                    />
                  </div>
                )}
              </div>
            )}

            {/* Authenticated User Identity & Sign Out */}
            {user && (
              <div className="pt-2 mt-1 border-t border-border space-y-1">
                {!isCollapsed && (
                  <div className="px-2.5 py-1.5 rounded-lg bg-surface-subtle/60 border border-border/60 flex items-center justify-between gap-2">
                    <div className="min-w-0 flex items-center gap-2">
                      <UserIcon className="w-3.5 h-3.5 text-content-muted shrink-0" />
                      <div className="min-w-0">
                        <div className="text-[11px] font-medium text-content-primary truncate">
                          {user.full_name || user.email}
                        </div>
                        <div className="text-[10px] text-content-muted truncate">{user.email}</div>
                      </div>
                    </div>
                    <span
                      data-testid="sidebar-role-badge"
                      className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-surface border border-border text-content-secondary shrink-0"
                    >
                      {user.role}
                    </span>
                  </div>
                )}
                <button
                  type="button"
                  onClick={handleLogout}
                  disabled={isLoggingOut}
                  data-testid="sidebar-signout-btn"
                  className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-medium text-danger-content hover:bg-danger/10 transition-colors"
                  title="Sign Out"
                >
                  <LogOut className="w-3.5 h-3.5 shrink-0" />
                  {!isCollapsed && <span>{isLoggingOut ? "Signing out..." : "Sign Out"}</span>}
                </button>
              </div>
            )}
          </div>
        }
      >
        {/* + New Chat Button */}
        <button
          onClick={() => {
            onNewChat();
            onCloseMobile?.();
          }}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 mb-3 bg-surface hover:bg-surface-hover border border-border rounded-xl text-xs font-semibold text-content-primary shadow-subtle transition-all"
        >
          <Plus className="w-4 h-4 text-accent" />
          {!isCollapsed && <span>New Chat</span>}
        </button>

        {/* Grouped Conversations */}
        {sessions.length === 0 ? (
          <div className="text-center py-6 text-xs text-content-muted">
            {!isCollapsed && <span>No recent conversations</span>}
          </div>
        ) : (
          <>
            {renderSessionGroup("Today", todaySessions)}
            {renderSessionGroup("Yesterday", yesterdaySessions)}
            {renderSessionGroup("Previous 7 Days", olderSessions)}
          </>
        )}
      </SidebarShell>
      </div>

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(sessionToDelete)}
        onClose={() => setSessionToDelete(null)}
        title="Delete conversation?"
        description={`Are you sure you want to delete "${sessionToDelete?.title || "this conversation"}"? This action cannot be undone.`}
        confirmText="Delete"
        confirmVariant="danger"
        onConfirm={confirmDelete}
        isConfirming={isDeleting}
      />
    </>
  );
});
