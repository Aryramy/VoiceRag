"use client";

import React from "react";
import Link from "next/link";
import { ArrowLeft, ShieldAlert } from "lucide-react";
import { useAuth } from "@/context/AuthContext";

export function AdminGuard({ children }: { children: React.ReactNode }) {
  const { user, isLoading, isAuthenticated, isAdmin } = useAuth();

  if (isLoading || !isAuthenticated) {
    return (
      <div className="min-h-screen w-full flex items-center justify-center bg-canvas text-content-muted text-xs">
        Verifying administrator permissions...
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <main
        data-testid="admin-access-denied"
        className="min-h-screen w-full flex items-center justify-center p-6 bg-canvas text-content-primary"
      >
        <div className="w-full max-w-md p-6 sm:p-8 rounded-2xl bg-surface border border-danger/30 shadow-modal space-y-5 text-center">
          <div className="w-12 h-12 rounded-xl bg-danger/10 border border-danger/30 flex items-center justify-center mx-auto text-danger">
            <ShieldAlert className="w-6 h-6" aria-hidden="true" />
          </div>
          <div className="space-y-1.5">
            <div className="text-[11px] font-mono uppercase tracking-wider text-danger-content">
              HTTP 403 • Access Restricted
            </div>
            <h1 className="font-serif text-xl font-semibold text-content-primary">
              Administrator Access Required
            </h1>
            <p className="text-xs text-content-muted leading-relaxed">
              Signed in as <span className="font-medium text-content-primary">{user?.email}</span> ({user?.role}). This control plane is restricted to administrators.
            </p>
          </div>
          <Link
            href="/"
            className="inline-flex items-center justify-center gap-2 w-full py-2.5 px-4 rounded-lg bg-accent text-white hover:bg-accent-hover text-xs font-medium transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Return to Workspace</span>
          </Link>
        </div>
      </main>
    );
  }

  return <>{children}</>;
}
