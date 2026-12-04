"use client";

import React, { useState, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Shield, ArrowRight, ArrowLeft, Lock } from "lucide-react";

function AdminLoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const returnUrl = searchParams.get("returnUrl") || "/admin";

  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password) return;

    setIsLoading(true);
    setErrorMsg("");

    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Invalid owner credentials");
      }

      router.push(returnUrl);
      router.refresh();
    } catch (err: any) {
      setErrorMsg(err.message || "Authentication failed");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="w-full max-w-sm p-6 sm:p-8 rounded-2xl bg-surface border border-border shadow-modal space-y-6">
      {/* Header */}
      <div className="text-center space-y-2">
        <div className="w-12 h-12 rounded-xl bg-accent/10 border border-accent/20 flex items-center justify-center mx-auto text-accent">
          <Shield className="w-6 h-6" />
        </div>
        <h1 className="font-serif text-xl font-semibold text-content-primary tracking-tight">
          Admin Control Plane
        </h1>
        <p className="text-xs text-content-muted">
          Authenticate to manage models, knowledge base, retrieval gates, and credentials.
        </p>
      </div>

      {/* Error Notice */}
      {errorMsg && (
        <div className="p-3 rounded-lg bg-danger/10 border border-danger/30 text-xs text-danger-content">
          {errorMsg}
        </div>
      )}

      {/* Form */}
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="space-y-1.5">
          <label
            htmlFor="password"
            className="text-xs font-medium text-content-primary flex items-center justify-between"
          >
            <span>Admin Password</span>
            <Lock className="w-3 h-3 text-content-muted" />
          </label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Enter owner password..."
            className="w-full px-3 py-2 text-xs rounded-lg bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
            autoFocus
            required
          />
        </div>

        <button
          type="submit"
          disabled={isLoading || !password}
          className="w-full py-2.5 px-4 rounded-lg bg-accent text-white hover:bg-accent-hover text-xs font-medium transition-colors flex items-center justify-center gap-2 disabled:opacity-40"
        >
          <span>{isLoading ? "Verifying..." : "Access Control Plane"}</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </form>

      {/* Back Link */}
      <div className="text-center pt-2 border-t border-border">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs text-content-muted hover:text-content-primary transition-colors"
        >
          <ArrowLeft className="w-3 h-3" />
          <span>Return to Client Workspace</span>
        </Link>
      </div>
    </div>
  );
}

export default function AdminLoginPage() {
  return (
    <div className="min-h-screen w-full flex items-center justify-center p-4 bg-canvas text-content-primary">
      <Suspense fallback={<div className="text-xs text-content-muted">Loading login...</div>}>
        <AdminLoginForm />
      </Suspense>
    </div>
  );
}
