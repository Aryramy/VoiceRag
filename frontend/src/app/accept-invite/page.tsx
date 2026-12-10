"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, ArrowRight, CheckCircle2, Eye, EyeOff, KeyRound, ShieldCheck, UserPlus } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useBranding } from "@/context/BrandingContext";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { Badge } from "@/components/ui/Badge";

interface InviteInspectResult {
  valid: boolean;
  status: "valid" | "used" | "revoked" | "expired" | "invalid";
  email?: string | null;
  assigned_role?: "admin" | "user" | null;
  expires_at?: string | null;
}

export default function AcceptInvitePage() {
  const router = useRouter();
  const { setAuthenticatedUser, refreshAuth } = useAuth();
  const { branding } = useBranding();

  const [inviteToken, setInviteToken] = useState<string>("");
  const [inspectState, setInspectState] = useState<"checking" | "ready" | "error">("checking");
  const [inviteInfo, setInviteInfo] = useState<InviteInspectResult | null>(null);

  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    let rawToken = "";
    const hash = window.location.hash || "";
    if (hash) {
      const hashParams = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
      rawToken = hashParams.get("token") || "";
    }
    if (!rawToken && window.location.search) {
      const queryParams = new URLSearchParams(window.location.search);
      rawToken = queryParams.get("token") || "";
    }

    // Immediately scrub token from URL fragment/query before making any network calls
    if (window.location.hash || window.location.search) {
      window.history.replaceState(null, "", window.location.pathname);
    }

    if (!rawToken) {
      setInviteInfo({ valid: false, status: "invalid" });
      setInspectState("error");
      return;
    }

    setInviteToken(rawToken);
    fetch("/api/auth/invite-status", {
      method: "GET",
      headers: { "X-Invite-Token": rawToken },
      cache: "no-store",
    })
      .then(async (res) => {
        const data = (await res.json().catch(() => ({ valid: false, status: "invalid" }))) as InviteInspectResult;
        setInviteInfo(data);
        setInspectState(data.valid ? "ready" : "error");
      })
      .catch(() => {
        setInviteInfo({ valid: false, status: "invalid" });
        setInspectState("error");
      });
  }, []);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (isSubmitting || !inviteToken) return;

    setIsSubmitting(true);
    setSubmitError("");
    try {
      const res = await fetch("/api/auth/accept-invite", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          token: inviteToken,
          full_name: fullName.trim(),
          password,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Unable to complete registration.");
      }

      if (data.user) {
        setAuthenticatedUser(data.user);
      } else {
        await refreshAuth();
      }
      const role = data.user?.role || inviteInfo?.assigned_role || "user";
      router.replace(role === "admin" ? "/admin" : "/");
      router.refresh();
    } catch (err: any) {
      setSubmitError(err?.message || "Unable to activate account.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const renderStatusMessage = () => {
    switch (inviteInfo?.status) {
      case "used":
        return "This invitation link has already been redeemed and cannot be used again.";
      case "revoked":
        return "This invitation has been revoked by an administrator.";
      case "expired":
        return "This invitation link has expired. Ask an administrator to issue a new invite.";
      default:
        return "This invitation link is invalid or incomplete.";
    }
  };

  return (
    <main className="min-h-screen w-full flex items-center justify-center p-4 bg-canvas text-content-primary">
      <div className="w-full max-w-md p-6 sm:p-8 rounded-2xl bg-surface border border-border shadow-modal space-y-6">
        <div className="text-center space-y-2">
          <div className="flex items-center justify-center mx-auto">
            {branding.logo_light_url || branding.logo_dark_url || branding.logo_mark_url ? (
              <BrandLogo branding={branding} variant="auto" />
            ) : (
              <div className="w-12 h-12 rounded-xl bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
                <UserPlus className="w-6 h-6" />
              </div>
            )}
          </div>
          <h1 className="font-serif text-2xl font-semibold text-content-primary tracking-tight">
            Accept Invitation
          </h1>
          <p className="text-xs sm:text-sm text-content-muted">
            Activate your {branding.app_title} workspace account.
          </p>
        </div>

        {inspectState === "checking" && (
          <div className="py-8 text-center text-xs text-content-muted">
            Verifying invitation link...
          </div>
        )}

        {inspectState === "error" && (
          <div className="space-y-4">
            <div
              role="alert"
              className="p-4 rounded-xl bg-danger/10 border border-danger/30 text-xs text-danger-content flex items-start gap-2.5"
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="space-y-1">
                <div className="font-semibold uppercase tracking-wide text-[11px]">
                  Invitation {inviteInfo?.status || "invalid"}
                </div>
                <p>{renderStatusMessage()}</p>
              </div>
            </div>

            <Link
              href="/login"
              className="w-full py-2.5 px-4 rounded-lg border border-border bg-canvas hover:bg-surface-hover text-xs font-medium text-content-primary flex items-center justify-center gap-2 transition-colors"
            >
              <span>Return to Sign In</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </div>
        )}

        {inspectState === "ready" && inviteInfo && (
          <>
            <div className="p-3.5 rounded-xl bg-canvas border border-border flex items-center justify-between gap-2 text-xs">
              <div className="min-w-0">
                <div className="text-[11px] text-content-muted">Invited Account</div>
                <div className="font-medium text-content-primary truncate" data-testid="invite-email">
                  {inviteInfo.email}
                </div>
              </div>
              <Badge variant={inviteInfo.assigned_role === "admin" ? "info" : "neutral"}>
                {inviteInfo.assigned_role === "admin" ? "Admin Role" : "User Role"}
              </Badge>
            </div>

            {submitError && (
              <div
                role="alert"
                aria-live="polite"
                className="p-3 rounded-lg bg-danger/10 border border-danger/30 text-xs text-danger-content"
              >
                {submitError}
              </div>
            )}

            <form method="POST" action="/api/auth/accept-invite" onSubmit={handleSubmit} className="space-y-4">
              <div className="field space-y-1.5">
                <label htmlFor="invite-full-name" className="text-xs font-medium text-content-primary">
                  Full Name
                </label>
                <input
                  id="invite-full-name"
                  name="full_name"
                  type="text"
                  autoComplete="name"
                  enterKeyHint="next"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                  data-testid="invite-fullname-input"
                  className="w-full px-3.5 py-2.5 text-sm rounded-lg bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
                  required
                  autoFocus
                />
                <div className="field-error-msg">Please enter your full name.</div>
              </div>

              <div className="field space-y-1.5">
                <label
                  htmlFor="invite-new-password"
                  className="text-xs font-medium text-content-primary flex items-center justify-between"
                >
                  <span>Create Password</span>
                  <KeyRound className="w-3.5 h-3.5 text-content-muted" aria-hidden="true" />
                </label>
                <ul
                  id="invite-password-rules"
                  className="text-[11px] text-content-muted space-y-0.5 pl-4 list-disc mb-1.5"
                >
                  <li>At least 12 characters</li>
                  <li>Uppercase, lowercase, number, and special symbol</li>
                </ul>
                <div className="relative">
                  <input
                    id="invite-new-password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    enterKeyHint="done"
                    minLength={12}
                    pattern="(?=.*\d)(?=.*[a-z])(?=.*[A-Z])(?=.*[\W_]).{12,}"
                    aria-describedby="invite-password-rules"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Choose a strong password"
                    data-testid="invite-password-input"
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
                <div className="field-error-msg">
                  Password must be at least 12 characters and include uppercase, lowercase, number, and symbol.
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                data-testid="invite-submit-button"
                className="w-full py-2.5 px-4 rounded-lg bg-accent text-white hover:bg-accent-hover text-sm font-medium transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <ShieldCheck className="w-4 h-4" aria-hidden="true" />
                <span>{isSubmitting ? "Creating Account..." : "Create Account"}</span>
              </button>
            </form>

            <div className="pt-2 border-t border-border text-[11px] text-content-muted space-y-1.5">
              <div className="flex items-center justify-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-success" aria-hidden="true" />
                <span>Single-use encrypted link; verified via Argon2id on completion.</span>
              </div>
              {(branding.support_email || branding.support_url || branding.copyright_text) && (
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
                  {branding.copyright_text && <span>{branding.copyright_text}</span>}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </main>
  );
}
