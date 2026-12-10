"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Eye, EyeOff, Lock, Mail, ShieldCheck } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useBranding } from "@/context/BrandingContext";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { sanitizeReturnUrl } from "@/lib/apiClient";

function SignInForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, isLoading: authLoading, setAuthenticatedUser, refreshAuth } = useAuth();
  const { branding } = useBranding();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const requestedReturn = searchParams.get("returnUrl");

  useEffect(() => {
    if (!authLoading && user) {
      const dest = requestedReturn
        ? sanitizeReturnUrl(requestedReturn, user.role === "admin" ? "/admin" : "/")
        : "/";
      if (user.role !== "admin" && dest.startsWith("/admin")) {
        router.replace("/");
      } else {
        router.replace(dest);
      }
    }
  }, [authLoading, user, requestedReturn, router]);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (isSubmitting) return;

    const cleanEmail = email.trim();
    if (!cleanEmail || !password) {
      setErrorMsg("Please enter both your email address and password.");
      return;
    }

    setIsSubmitting(true);
    setErrorMsg("");

    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ email: cleanEmail, password }),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Invalid email or password.");
      }

      if (data.user) {
        setAuthenticatedUser(data.user);
      } else {
        await refreshAuth();
      }

      const role = data.user?.role || "user";
      const safeTarget = requestedReturn
        ? sanitizeReturnUrl(requestedReturn, role === "admin" ? "/admin" : "/")
        : "/";
      const finalTarget = role !== "admin" && safeTarget.startsWith("/admin") ? "/" : safeTarget;
      router.replace(finalTarget);
      router.refresh();
    } catch (err: any) {
      setErrorMsg(err?.message || "Invalid email or password.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="w-full max-w-md p-6 sm:p-8 rounded-2xl bg-surface border border-border shadow-modal space-y-6">
      <div className="text-center space-y-2">
        <div className="flex items-center justify-center mx-auto">
          {branding.logo_light_url || branding.logo_dark_url || branding.logo_mark_url ? (
            <BrandLogo branding={branding} variant="auto" />
          ) : (
            <div className="w-12 h-12 rounded-xl bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
              <ShieldCheck className="w-6 h-6" />
            </div>
          )}
        </div>
        <h1 className="font-serif text-2xl font-semibold text-content-primary tracking-tight">
          Sign in to {branding.app_title}
        </h1>
        <p className="text-xs sm:text-sm text-content-muted">
          {branding.app_description ||
            "Sign in with your organization credentials to access your knowledge workspace."}
        </p>
      </div>

      {branding.login_notice && (
        <div
          data-testid="login-notice-banner"
          className="p-3 rounded-lg bg-accent-subtle border border-accent/25 text-xs text-content-primary text-center"
        >
          {branding.login_notice}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          aria-live="polite"
          className="p-3 rounded-lg bg-danger/10 border border-danger/30 text-xs text-danger-content"
        >
          {errorMsg}
        </div>
      )}

      <form method="POST" action="/api/auth/login" onSubmit={handleSubmit} className="space-y-4">
        <div className="field space-y-1.5">
          <label
            htmlFor="login-email"
            className="text-xs font-medium text-content-primary flex items-center justify-between"
          >
            <span>Email Address</span>
            <Mail className="w-3.5 h-3.5 text-content-muted" aria-hidden="true" />
          </label>
          <input
            id="login-email"
            name="email"
            type="email"
            autoComplete="username"
            spellCheck={false}
            autoCapitalize="none"
            enterKeyHint="next"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@organization.com"
            data-testid="login-email-input"
            className="w-full px-3.5 py-2.5 text-sm rounded-lg bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
            required
            autoFocus
          />
          <div className="field-error-msg">Please enter a valid email address.</div>
        </div>

        <div className="field space-y-1.5">
          <label
            htmlFor="login-password"
            className="text-xs font-medium text-content-primary flex items-center justify-between"
          >
            <span>Password</span>
            <Lock className="w-3.5 h-3.5 text-content-muted" aria-hidden="true" />
          </label>
          <div className="relative">
            <input
              id="login-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              enterKeyHint="done"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              data-testid="login-password-input"
              className="w-full px-3.5 py-2.5 pr-10 text-sm rounded-lg bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-pressed={showPassword}
              aria-label={showPassword ? "Hide password" : "Show password"}
              className="absolute inset-y-0 right-0 px-3 flex items-center text-content-muted hover:text-content-primary"
            >
              {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
          <div className="field-error-msg">Password is required.</div>
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          data-testid="login-submit-button"
          className="w-full py-2.5 px-4 rounded-lg bg-accent text-white hover:bg-accent-hover text-sm font-medium transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
        >
          <span>{isSubmitting ? "Signing In..." : "Sign In"}</span>
          <ArrowRight className="w-4 h-4" aria-hidden="true" />
        </button>
      </form>

      <div className="text-center pt-3 border-t border-border text-[11px] text-content-muted space-y-1.5">
        <div>Invitation-only access. Contact an administrator if you need an account invite.</div>
        {(branding.support_email || branding.support_url || branding.privacy_url || branding.terms_url || branding.copyright_text) && (
          <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[10px]">
            {branding.support_email && (
              <a href={`mailto:${branding.support_email}`} className="text-accent hover:underline">
                {branding.support_email}
              </a>
            )}
            {branding.support_url && (
              <a href={branding.support_url} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
                Support
              </a>
            )}
            {branding.privacy_url && (
              <a href={branding.privacy_url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                Privacy
              </a>
            )}
            {branding.terms_url && (
              <a href={branding.terms_url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                Terms
              </a>
            )}
            {branding.copyright_text && <span>{branding.copyright_text}</span>}
          </div>
        )}
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <main className="min-h-screen w-full flex items-center justify-center p-4 bg-canvas text-content-primary">
      <Suspense fallback={<div className="text-xs text-content-muted">Loading sign-in...</div>}>
        <SignInForm />
      </Suspense>
    </main>
  );
}
