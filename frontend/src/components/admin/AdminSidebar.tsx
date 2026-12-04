"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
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
  Layers,
} from "lucide-react";
import { SidebarShell } from "@/components/ui/SidebarShell";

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
    label: "Knowledge Base",
    href: "/admin/documents",
    icon: BookOpen,
    description: "Approvals & vector index",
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
    label: "Diagnostics",
    href: "/admin/diagnostics",
    icon: Activity,
    description: "Service health & heartbeat",
  },
];

export function AdminSidebar() {
  const pathname = usePathname();
  const router = useRouter();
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
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } catch (e) {
      console.error("Logout error:", e);
    } finally {
      router.push("/admin/login");
      router.refresh();
    }
  };

  return (
    <SidebarShell
      className="w-64"
      header={
        <div className="flex items-center gap-2.5 px-2">
          <div className="w-8 h-8 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
            <Shield className="w-4 h-4" />
          </div>
          <div>
            <div className="font-serif font-semibold text-sm text-content-primary">
              Control Plane
            </div>
            <div className="text-[10px] font-mono text-content-muted">
              VoiceRag Admin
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

          {/* Logout */}
          <button
            onClick={handleLogout}
            disabled={isLoggingOut}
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
