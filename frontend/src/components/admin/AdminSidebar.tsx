"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  BookOpen,
  Cpu,
  SlidersHorizontal,
  BarChart3,
  Activity,
  ArrowLeft,
  LogOut,
  Sun,
  Moon,
  Shield,
  Users,
  ScrollText,
  Palette,
} from "lucide-react";
import { SidebarShell } from "@/components/ui/SidebarShell";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { useAuth } from "@/context/AuthContext";
import { useBranding } from "@/context/BrandingContext";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  description: string;
}

const NAV_ITEMS: NavItem[] = [
  {
    label: "Overview",
    href: "/admin",
    icon: LayoutDashboard,
    description: "System pulse & metrics",
  },
  {
    label: "Users & Invitations",
    href: "/admin/users",
    icon: Users,
    description: "Accounts, roles & invites",
  },
  {
    label: "Knowledge Base",
    href: "/admin/documents",
    icon: BookOpen,
    description: "Visibility, approvals & index",
  },
  {
    label: "Audit Logs",
    href: "/admin/audit-logs",
    icon: ScrollText,
    description: "Append-only security trail",
  },
  {
    label: "Models & Routing",
    href: "/admin/models",
    icon: Cpu,
    description: "LLM providers & cascade",
  },
  {
    label: "Retrieval & Gates",
    href: "/admin/retrieval",
    icon: SlidersHorizontal,
    description: "Thresholds & fail-closed gates",
  },
  {
    label: "Usage & Costs",
    href: "/admin/analytics",
    icon: BarChart3,
    description: "Token spend & telemetry",
  },
  {
    label: "Branding",
    href: "/admin/branding",
    icon: Palette,
    description: "Logos, theme & white-label copy",
  },
  {
    label: "Diagnostics",
    href: "/admin/diagnostics",
    icon: Activity,
    description: "Service health & heartbeat",
  },
];

export function AdminSidebar() {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const { branding } = useBranding();
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [isDark, setIsDark] = useState(true);

  const toggleTheme = () => {
    const nextDark = !isDark;
    setIsDark(nextDark);
    if (nextDark) {
      document.documentElement.classList.add("dark");
      localStorage.setItem("voicerag_theme", "dark");
    } else {
      document.documentElement.classList.remove("dark");
      localStorage.setItem("voicerag_theme", "light");
    }
  };

  const handleLogout = async () => {
    setIsLoggingOut(true);
    await logout();
  };

  return (
    <SidebarShell
      className="w-64"
      header={
        <div className="flex items-center gap-2.5 px-2 min-w-0">
          <BrandLogo branding={branding} variant="admin" />
          <div className="min-w-0">
            <div className="font-serif font-semibold text-sm text-content-primary truncate">
              {branding.admin_portal_title}
            </div>
            <div className="text-[10px] font-mono text-content-muted truncate">
              {branding.app_title} Admin
            </div>
          </div>
        </div>
      }
      footer={
        <div className="space-y-1 pt-2 border-t border-border">
          {/* Back to Client Workspace */}
          <Link
            href="/"
            className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Client Workspace</span>
          </Link>

          {/* Theme Toggle */}
          <button
            onClick={toggleTheme}
            className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
          >
            <span className="flex items-center gap-2.5">
              {isDark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
              <span>{isDark ? "Light Mode" : "Dark Mode"}</span>
            </span>
          </button>

          {/* Admin Identity */}
          {user && (
            <div className="px-3 py-1.5 mb-1 rounded-lg bg-surface-subtle/60 border border-border/60">
              <div className="text-[11px] font-medium text-content-primary truncate">
                {user.full_name || user.email}
              </div>
              <div className="text-[10px] text-content-muted truncate">{user.email}</div>
            </div>
          )}

          {/* Logout */}
          <button
            onClick={handleLogout}
            disabled={isLoggingOut}
            data-testid="admin-signout-btn"
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-danger-content hover:bg-danger/10 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>{isLoggingOut ? "Signing out..." : "Sign Out"}</span>
          </button>
        </div>
      }
    >
      <div className="space-y-1">
        <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-wider text-content-muted">
          Administration
        </div>
        {NAV_ITEMS.map((item) => {
          const isActive =
            item.href === "/admin"
              ? pathname === "/admin"
              : pathname.startsWith(item.href);
          const Icon = item.icon;

          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-start gap-2.5 px-3 py-2.5 rounded-lg text-xs transition-colors group ${
                isActive
                  ? "bg-accent/10 text-accent font-semibold border-l-2 border-accent"
                  : "text-content-muted hover:text-content-primary hover:bg-surface-hover"
              }`}
            >
              <Icon
                className={`w-4 h-4 shrink-0 mt-0.5 ${
                  isActive ? "text-accent" : "text-content-muted group-hover:text-content-primary"
                }`}
              />
              <div className="min-w-0">
                <div className="truncate">{item.label}</div>
                <div className="text-[10px] text-content-muted truncate opacity-80">
                  {item.description}
                </div>
              </div>
            </Link>
          );
        })}
      </div>
    </SidebarShell>
  );
}
