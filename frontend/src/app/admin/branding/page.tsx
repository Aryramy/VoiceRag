"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  Image as ImageIcon,
  Layers,
  MessageSquare,
  Moon,
  Palette,
  Plus,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  Upload,
} from "lucide-react";
import {
  type BrandingConfig,
  type BrandingStarterPrompt,
  DEFAULT_BRANDING,
  computeContrastRatio,
  getAccessibleForeground,
  useBranding,
} from "@/context/BrandingContext";
import { authFetch } from "@/lib/apiClient";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { Modal } from "@/components/ui/Modal";
import { Toast } from "@/components/ui/Toast";

type AssetSlot = "logo_light" | "logo_dark" | "logo_mark" | "favicon";
type PreviewTab = "login" | "client" | "admin";

const ASSET_SLOTS: {
  slot: AssetSlot;
  title: string;
  hint: string;
  accept: string;
  urlKey: keyof BrandingConfig;
}[] = [
  {
    slot: "logo_light",
    title: "Primary Logo (Light Mode)",
    hint: "PNG, WEBP, or JPEG <= 2 MB (SVG blocked)",
    accept: ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp",
    urlKey: "logo_light_url",
  },
  {
    slot: "logo_dark",
    title: "Dark Mode Logo (Optional)",
    hint: "PNG, WEBP, or JPEG <= 2 MB (SVG blocked)",
    accept: ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp",
    urlKey: "logo_dark_url",
  },
  {
    slot: "logo_mark",
    title: "Square Icon Mark",
    hint: "Square PNG, WEBP, or JPEG <= 2 MB (Sidebar / collapsed header)",
    accept: ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp",
    urlKey: "logo_mark_url",
  },
  {
    slot: "favicon",
    title: "Browser Favicon",
    hint: "PNG, ICO, or WEBP <= 512 KB",
    accept: ".png,.ico,.webp,image/png,image/x-icon,image/vnd.microsoft.icon,image/webp",
    urlKey: "favicon_url",
  },
];

function serializeEditableFields(cfg: BrandingConfig): string {
  return JSON.stringify({
    app_title: cfg.app_title,
    app_subtitle: cfg.app_subtitle,
    app_description: cfg.app_description,
    organization_name: cfg.organization_name,
    admin_portal_title: cfg.admin_portal_title,
    primary_color: cfg.primary_color,
    accent_color: cfg.accent_color,
    default_theme: cfg.default_theme,
    welcome_headline: cfg.welcome_headline,
    welcome_subtext: cfg.welcome_subtext,
    starter_prompts: cfg.starter_prompts,
    ai_disclaimer: cfg.ai_disclaimer,
    login_notice: cfg.login_notice,
    support_email: cfg.support_email,
    support_url: cfg.support_url,
    privacy_url: cfg.privacy_url,
    terms_url: cfg.terms_url,
    copyright_text: cfg.copyright_text,
  });
}

export default function AdminBrandingPage() {
  const { branding, refreshBranding } = useBranding();
  const [draft, setDraft] = useState<BrandingConfig>(branding);
  const [savedSnapshot, setSavedSnapshot] = useState<BrandingConfig>(branding);
  const [isSaving, setIsSaving] = useState(false);
  const [uploadingSlot, setUploadingSlot] = useState<AssetSlot | null>(null);
  const [dragOverSlot, setDragOverSlot] = useState<AssetSlot | null>(null);
  const [resetModalOpen, setResetModalOpen] = useState(false);
  const [previewTheme, setPreviewTheme] = useState<"light" | "dark">("dark");
  const [previewTab, setPreviewTab] = useState<PreviewTab>("login");
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" | "info" } | null>(null);

  useEffect(() => {
    setDraft(branding);
    setSavedSnapshot(branding);
    if (branding.default_theme === "light" || branding.default_theme === "dark") {
      setPreviewTheme(branding.default_theme);
    }
  }, [branding]);

  const isDirty = useMemo(
    () => serializeEditableFields(draft) !== serializeEditableFields(savedSnapshot),
    [draft, savedSnapshot]
  );

  const primaryContrastLight = useMemo(
    () => computeContrastRatio(draft.primary_color, getAccessibleForeground(draft.primary_color)),
    [draft.primary_color]
  );
  const accentContrast = useMemo(
    () => computeContrastRatio(draft.accent_color, getAccessibleForeground(draft.accent_color)),
    [draft.accent_color]
  );

  const handleField = <K extends keyof BrandingConfig>(key: K, value: BrandingConfig[K]) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const handlePromptChange = (idx: number, field: keyof BrandingStarterPrompt, value: string) => {
    setDraft((prev) => {
      const next = [...prev.starter_prompts];
      next[idx] = { ...next[idx], [field]: value };
      return { ...prev, starter_prompts: next };
    });
  };

  const handleAddPrompt = () => {
    setDraft((prev) => {
      if (prev.starter_prompts.length >= 4) return prev;
      return {
        ...prev,
        starter_prompts: [...prev.starter_prompts, { title: "", query: "" }],
      };
    });
  };

  const handleRemovePrompt = (idx: number) => {
    setDraft((prev) => ({
      ...prev,
      starter_prompts: prev.starter_prompts.filter((_, i) => i !== idx),
    }));
  };

  const handleSaveMetadata = async () => {
    if (isSaving) return;
    setIsSaving(true);
    try {
      const payload = {
        app_title: draft.app_title.trim(),
        app_subtitle: draft.app_subtitle.trim(),
        app_description: draft.app_description.trim(),
        organization_name: draft.organization_name.trim(),
        admin_portal_title: draft.admin_portal_title.trim(),
        primary_color: draft.primary_color.trim(),
        accent_color: draft.accent_color.trim(),
        default_theme: draft.default_theme,
        welcome_headline: draft.welcome_headline.trim(),
        welcome_subtext: draft.welcome_subtext.trim(),
        starter_prompts: draft.starter_prompts
          .map((p) => ({ title: p.title.trim(), query: p.query.trim() }))
          .filter((p) => p.title && p.query)
          .slice(0, 4),
        ai_disclaimer: draft.ai_disclaimer.trim(),
        login_notice: draft.login_notice.trim(),
        support_email: draft.support_email.trim(),
        support_url: draft.support_url.trim(),
        privacy_url: draft.privacy_url.trim(),
        terms_url: draft.terms_url.trim(),
        copyright_text: draft.copyright_text.trim(),
      };
      const res = await authFetch("/api/admin/branding", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Failed to save branding changes.");
      }
      await refreshBranding();
      setToast({ message: `Branding updated (v${data.version})`, type: "success" });
    } catch (err: any) {
      setToast({ message: err?.message || "Failed to save branding", type: "error" });
    } finally {
      setIsSaving(false);
    }
  };

  const handleUploadAsset = useCallback(
    async (slot: AssetSlot, file: File | null) => {
      if (!file) return;
      setUploadingSlot(slot);
      try {
        const fd = new FormData();
        fd.append("file", file);
        const res = await authFetch(`/api/admin/branding/assets/${slot}`, {
          method: "POST",
          body: fd,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(data.detail || data.error || "Failed to upload image.");
        }
        await refreshBranding();
        setToast({ message: `Uploaded ${slot.replace("_", " ")} image`, type: "success" });
      } catch (err: any) {
        setToast({ message: err?.message || "Upload rejected", type: "error" });
      } finally {
        setUploadingSlot(null);
      }
    },
    [refreshBranding]
  );

  const handleRemoveAsset = async (slot: AssetSlot) => {
    setUploadingSlot(slot);
    try {
      const res = await authFetch(`/api/admin/branding/assets/${slot}`, {
        method: "DELETE",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Failed to remove image.");
      }
      await refreshBranding();
      setToast({ message: `Removed ${slot.replace("_", " ")} asset`, type: "info" });
    } catch (err: any) {
      setToast({ message: err?.message || "Remove failed", type: "error" });
    } finally {
      setUploadingSlot(null);
    }
  };

  const handleResetDefaults = async () => {
    setIsSaving(true);
    try {
      const res = await authFetch("/api/admin/branding/reset", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.error || "Failed to reset branding.");
      }
      setResetModalOpen(false);
      await refreshBranding();
      setToast({ message: "Branding reset to built-in VoiceRag defaults", type: "success" });
    } catch (err: any) {
      setToast({ message: err?.message || "Reset failed", type: "error" });
    } finally {
      setIsSaving(false);
    }
  };

  const previewBtnFg = getAccessibleForeground(draft.primary_color || DEFAULT_BRANDING.primary_color);

  return (
    <div className="p-6 sm:p-8 max-w-7xl space-y-6 pb-28">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
        <div>
          <h1 className="font-serif text-2xl font-bold text-content-primary flex items-center gap-2.5">
            <Palette className="w-6 h-6 text-accent" />
            <span>Enterprise Branding &amp; White-Labeling</span>
          </h1>
          <p className="text-xs sm:text-sm text-content-muted mt-1">
            Customize logos, theme colors, workspace welcome prompts, AI disclaimers, and legal links across all portals.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="text-[11px] font-mono px-2.5 py-1 rounded-md bg-surface-subtle border border-border text-content-muted">
            v{savedSnapshot.version}
          </span>
          <button
            type="button"
            onClick={() => setResetModalOpen(true)}
            disabled={isSaving}
            data-testid="branding-reset-btn"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-danger/35 text-danger-content hover:bg-danger/10 text-xs font-medium transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset to Defaults</span>
          </button>
        </div>
      </div>

      {/* Main Split Studio Layout: Editor Left + Sticky Live Preview Right */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Structured Editor Cards */}
        <div className="lg:col-span-7 space-y-6">
          {/* Card 1: Identity & Titles */}
          <section className="rounded-xl border border-border bg-surface p-5 space-y-4 shadow-subtle">
            <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
              <Layers className="w-4 h-4 text-accent" />
              <h2>Identity &amp; Titles</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
              <div>
                <label className="block text-content-muted mb-1">App Title *</label>
                <input
                  type="text"
                  maxLength={80}
                  value={draft.app_title}
                  onChange={(e) => handleField("app_title", e.target.value)}
                  data-testid="branding-app-title"
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Admin Portal Title *</label>
                <input
                  type="text"
                  maxLength={80}
                  value={draft.admin_portal_title}
                  onChange={(e) => handleField("admin_portal_title", e.target.value)}
                  data-testid="branding-admin-title"
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Organization Name</label>
                <input
                  type="text"
                  maxLength={120}
                  placeholder="e.g. Acme Global Corp"
                  value={draft.organization_name}
                  onChange={(e) => handleField("organization_name", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">App Subtitle (Browser Tab)</label>
                <input
                  type="text"
                  maxLength={160}
                  value={draft.app_subtitle}
                  onChange={(e) => handleField("app_subtitle", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">App Description (Login &amp; Meta)</label>
                <textarea
                  rows={2}
                  maxLength={500}
                  value={draft.app_description}
                  onChange={(e) => handleField("app_description", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary resize-none"
                />
              </div>
            </div>
          </section>

          {/* Card 2: Logos & Favicon */}
          <section className="rounded-xl border border-border bg-surface p-5 space-y-4 shadow-subtle">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
                <ImageIcon className="w-4 h-4 text-accent" />
                <h2>Logos &amp; Favicon</h2>
              </div>
              <span className="text-[11px] font-mono text-content-muted">
                PNG / WEBP / JPEG / ICO (SVG blocked)
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {ASSET_SLOTS.map(({ slot, title, hint, accept, urlKey }) => {
                const assetUrl = draft[urlKey] as string | null;
                const isBusy = uploadingSlot === slot;
                const isDrag = dragOverSlot === slot;
                return (
                  <div
                    key={slot}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragOverSlot(slot);
                    }}
                    onDragLeave={() => setDragOverSlot(null)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragOverSlot(null);
                      const f = e.dataTransfer.files?.[0] || null;
                      void handleUploadAsset(slot, f);
                    }}
                    className={`p-3.5 rounded-xl border transition-colors space-y-3 ${
                      isDrag ? "border-accent bg-accent-subtle/40" : "border-border bg-canvas/50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-xs font-semibold text-content-primary">{title}</div>
                        <div className="text-[10px] text-content-muted mt-0.5">{hint}</div>
                      </div>
                      {assetUrl && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleRemoveAsset(slot)}
                          data-testid={`remove-asset-${slot}`}
                          className="p-1 rounded-md text-danger-content hover:bg-danger/10 transition-colors"
                          title="Remove asset"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>

                    <div className="h-16 rounded-lg border border-dashed border-border bg-surface flex items-center justify-center overflow-hidden p-2">
                      {assetUrl ? (
                        <img src={assetUrl} alt={title} className="max-h-12 max-w-full object-contain" />
                      ) : (
                        <span className="text-[11px] text-content-muted">Using built-in icon</span>
                      )}
                    </div>

                    <label className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-content-primary cursor-pointer transition-colors">
                      <Upload className="w-3.5 h-3.5 text-accent" />
                      <span>{isBusy ? "Uploading..." : assetUrl ? "Replace Image" : "Upload Image"}</span>
                      <input
                        type="file"
                        accept={accept}
                        disabled={isBusy}
                        data-testid={`upload-input-${slot}`}
                        className="sr-only"
                        onChange={(e) => {
                          const f = e.target.files?.[0] || null;
                          e.target.value = "";
                          void handleUploadAsset(slot, f);
                        }}
                      />
                    </label>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Card 3: Theme & Brand Colors */}
          <section className="rounded-xl border border-border bg-surface p-5 space-y-4 shadow-subtle">
            <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
              <Sparkles className="w-4 h-4 text-accent" />
              <h2>Theme &amp; Brand Colors</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              <div className="space-y-1.5">
                <label className="block text-content-muted">Primary Brand Color</label>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    value={/^#[0-9A-Fa-f]{6}$/.test(draft.primary_color) ? draft.primary_color : "#2563EB"}
                    onChange={(e) => handleField("primary_color", e.target.value.toUpperCase())}
                    className="w-9 h-9 rounded border border-border bg-transparent cursor-pointer"
                  />
                  <input
                    type="text"
                    maxLength={7}
                    value={draft.primary_color}
                    onChange={(e) => handleField("primary_color", e.target.value.toUpperCase())}
                    data-testid="branding-primary-color"
                    className="flex-1 px-2.5 py-2 font-mono rounded-lg bg-canvas border border-border text-content-primary"
                  />
                </div>
                <div
                  className={`inline-flex items-center gap-1 text-[10px] font-mono ${
                    primaryContrastLight < 4.5 ? "text-warning" : "text-success"
                  }`}
                >
                  {primaryContrastLight < 4.5 ? (
                    <AlertTriangle className="w-3 h-3" />
                  ) : (
                    <CheckCircle2 className="w-3 h-3" />
                  )}
                  <span>
                    WCAG {primaryContrastLight.toFixed(2)}:1 {primaryContrastLight < 4.5 ? "(Low button contrast)" : "(AA OK)"}
                  </span>
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-content-muted">Secondary Accent Color</label>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    value={/^#[0-9A-Fa-f]{6}$/.test(draft.accent_color) ? draft.accent_color : "#4F46E5"}
                    onChange={(e) => handleField("accent_color", e.target.value.toUpperCase())}
                    className="w-9 h-9 rounded border border-border bg-transparent cursor-pointer"
                  />
                  <input
                    type="text"
                    maxLength={7}
                    value={draft.accent_color}
                    onChange={(e) => handleField("accent_color", e.target.value.toUpperCase())}
                    data-testid="branding-accent-color"
                    className="flex-1 px-2.5 py-2 font-mono rounded-lg bg-canvas border border-border text-content-primary"
                  />
                </div>
                <div
                  className={`inline-flex items-center gap-1 text-[10px] font-mono ${
                    accentContrast < 4.5 ? "text-warning" : "text-success"
                  }`}
                >
                  {accentContrast < 4.5 ? (
                    <AlertTriangle className="w-3 h-3" />
                  ) : (
                    <CheckCircle2 className="w-3 h-3" />
                  )}
                  <span>WCAG {accentContrast.toFixed(2)}:1</span>
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-content-muted">Default Theme (New Visitors)</label>
                <select
                  value={draft.default_theme}
                  onChange={(e) => handleField("default_theme", e.target.value as "system" | "light" | "dark")}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                >
                  <option value="dark">Dark (Default)</option>
                  <option value="light">Light</option>
                  <option value="system">Match OS System</option>
                </select>
                <p className="text-[10px] text-content-muted">
                  Applied only when user has no saved theme override.
                </p>
              </div>
            </div>
          </section>

          {/* Card 4: Client Onboarding & Legal */}
          <section className="rounded-xl border border-border bg-surface p-5 space-y-4 shadow-subtle">
            <div className="flex items-center gap-2 text-sm font-semibold text-content-primary">
              <MessageSquare className="w-4 h-4 text-accent" />
              <h2>Client Onboarding, Disclaimers &amp; Legal</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">Welcome Headline</label>
                <input
                  type="text"
                  maxLength={160}
                  value={draft.welcome_headline}
                  onChange={(e) => handleField("welcome_headline", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">Welcome Subtext</label>
                <input
                  type="text"
                  maxLength={300}
                  value={draft.welcome_subtext}
                  onChange={(e) => handleField("welcome_subtext", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>

              {/* Starter Prompts (Up to 4) */}
              <div className="sm:col-span-2 space-y-2 p-3.5 rounded-xl bg-canvas/60 border border-border">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-content-primary">
                    Starter Prompts ({draft.starter_prompts.length} / 4)
                  </span>
                  <button
                    type="button"
                    disabled={draft.starter_prompts.length >= 4}
                    onClick={handleAddPrompt}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border bg-surface hover:bg-surface-hover text-[11px] disabled:opacity-40"
                  >
                    <Plus className="w-3 h-3" />
                    <span>Add Prompt</span>
                  </button>
                </div>
                {draft.starter_prompts.length === 0 ? (
                  <p className="text-[11px] text-content-muted">
                    No starter prompt chips configured (welcome screen hides chips cleanly).
                  </p>
                ) : (
                  <div className="space-y-2">
                    {draft.starter_prompts.map((p, idx) => (
                      <div key={idx} className="flex flex-col sm:flex-row gap-2 items-start sm:items-center">
                        <input
                          type="text"
                          maxLength={80}
                          placeholder="Chip Title"
                          value={p.title}
                          onChange={(e) => handlePromptChange(idx, "title", e.target.value)}
                          className="w-full sm:w-44 px-2.5 py-1.5 rounded-lg bg-surface border border-border text-content-primary"
                        />
                        <input
                          type="text"
                          maxLength={240}
                          placeholder="Full prompt query sent on click"
                          value={p.query}
                          onChange={(e) => handlePromptChange(idx, "query", e.target.value)}
                          className="flex-1 w-full px-2.5 py-1.5 rounded-lg bg-surface border border-border text-content-primary"
                        />
                        <button
                          type="button"
                          onClick={() => handleRemovePrompt(idx)}
                          className="p-1.5 rounded-md text-danger-content hover:bg-danger/10"
                          title="Remove prompt"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">AI Disclaimer (Composer Footer)</label>
                <input
                  type="text"
                  maxLength={300}
                  placeholder="e.g. AI responses are generated from internal docs — verify critical policy actions."
                  value={draft.ai_disclaimer}
                  onChange={(e) => handleField("ai_disclaimer", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>

              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">Login Page Notice Banner</label>
                <input
                  type="text"
                  maxLength={200}
                  placeholder="e.g. Authorized employees only. Access is monitored."
                  value={draft.login_notice}
                  onChange={(e) => handleField("login_notice", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>

              <div>
                <label className="block text-content-muted mb-1">Support Email</label>
                <input
                  type="email"
                  maxLength={255}
                  placeholder="support@company.com"
                  value={draft.support_email}
                  onChange={(e) => handleField("support_email", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Support URL (http/https)</label>
                <input
                  type="url"
                  maxLength={500}
                  placeholder="https://help.company.com"
                  value={draft.support_url}
                  onChange={(e) => handleField("support_url", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Privacy Policy URL</label>
                <input
                  type="url"
                  maxLength={500}
                  placeholder="https://company.com/privacy"
                  value={draft.privacy_url}
                  onChange={(e) => handleField("privacy_url", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div>
                <label className="block text-content-muted mb-1">Terms of Service URL</label>
                <input
                  type="url"
                  maxLength={500}
                  placeholder="https://company.com/terms"
                  value={draft.terms_url}
                  onChange={(e) => handleField("terms_url", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-content-muted mb-1">Copyright Footer</label>
                <input
                  type="text"
                  maxLength={160}
                  placeholder="© 2026 Acme Corp. All rights reserved."
                  value={draft.copyright_text}
                  onChange={(e) => handleField("copyright_text", e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-canvas border border-border text-content-primary"
                />
              </div>
            </div>
          </section>
        </div>

        {/* Right: Sticky Live Preview Panel */}
        <aside className="lg:col-span-5 lg:sticky lg:top-6 rounded-xl border border-border bg-surface p-5 space-y-4 shadow-subtle">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-content-muted">
              <Eye className="w-3.5 h-3.5 text-accent" />
              <span>Live Preview</span>
            </div>
            <div className="inline-flex rounded-lg border border-border p-0.5 bg-canvas text-[11px]">
              <button
                type="button"
                onClick={() => setPreviewTheme("light")}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md ${
                  previewTheme === "light" ? "bg-surface-hover text-content-primary font-medium" : "text-content-muted"
                }`}
              >
                <Sun className="w-3 h-3" />
                <span>Light</span>
              </button>
              <button
                type="button"
                onClick={() => setPreviewTheme("dark")}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md ${
                  previewTheme === "dark" ? "bg-surface-hover text-content-primary font-medium" : "text-content-muted"
                }`}
              >
                <Moon className="w-3 h-3" />
                <span>Dark</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-1 rounded-lg bg-canvas border border-border p-1 text-[11px]">
            {(
              [
                ["login", "Login Screen"],
                ["client", "Client Welcome"],
                ["admin", "Admin Header"],
              ] as [PreviewTab, string][]
            ).map(([tabId, label]) => (
              <button
                key={tabId}
                type="button"
                onClick={() => setPreviewTab(tabId)}
                className={`py-1.5 px-2 rounded-md font-medium transition-colors ${
                  previewTab === tabId ? "bg-surface text-content-primary shadow-subtle" : "text-content-muted"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Preview Canvas Box */}
          <div
            className={`rounded-xl border p-5 transition-colors min-h-[320px] flex flex-col justify-between ${
              previewTheme === "dark"
                ? "bg-[#141416] text-[#F4F4F5] border-[#27272A]"
                : "bg-[#FFFFFF] text-[#111827] border-[#E5E7EB]"
            }`}
          >
            {previewTab === "login" && (
              <div className="space-y-4 text-center my-auto">
                <div className="flex justify-center">
                  {draft.logo_light_url || draft.logo_dark_url || draft.logo_mark_url ? (
                    <BrandLogo branding={draft} variant="auto" themeMode={previewTheme} />
                  ) : (
                    <div
                      className="w-10 h-10 rounded-xl flex items-center justify-center"
                      style={{ backgroundColor: `${draft.primary_color}22`, color: draft.primary_color }}
                    >
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                  )}
                </div>
                <div>
                  <div className="font-serif text-lg font-semibold">Sign in to {draft.app_title || "VoiceRag"}</div>
                  <div className="text-[11px] opacity-70 mt-1">{draft.app_description}</div>
                </div>
                {draft.login_notice && (
                  <div
                    className="p-2 rounded-lg text-[11px] border"
                    style={{
                      borderColor: `${draft.primary_color}55`,
                      backgroundColor: `${draft.primary_color}18`,
                    }}
                  >
                    {draft.login_notice}
                  </div>
                )}
                <div
                  className="w-full py-2 rounded-lg text-xs font-medium"
                  style={{ backgroundColor: draft.primary_color, color: previewBtnFg }}
                >
                  Sign In
                </div>
                <div className="text-[10px] opacity-65 pt-2 border-t border-current/10 flex flex-wrap justify-center gap-2">
                  {draft.support_email && <span>{draft.support_email}</span>}
                  {draft.privacy_url && <span>Privacy</span>}
                  {draft.terms_url && <span>Terms</span>}
                  {draft.copyright_text && <span>{draft.copyright_text}</span>}
                </div>
              </div>
            )}

            {previewTab === "client" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between pb-3 border-b border-current/10">
                  <div className="flex items-center gap-2">
                    <BrandLogo branding={draft} variant="mark" themeMode={previewTheme} />
                    <span className="font-semibold text-xs">{draft.app_title || "VoiceRag"}</span>
                  </div>
                  <span
                    className="text-[10px] px-2 py-0.5 rounded-full font-medium"
                    style={{ backgroundColor: `${draft.accent_color}22`, color: draft.accent_color }}
                  >
                    Verified Sources
                  </span>
                </div>
                <div className="text-center space-y-2 py-4">
                  <div className="font-serif text-base font-semibold">{draft.welcome_headline}</div>
                  <div className="text-[11px] opacity-75">{draft.welcome_subtext}</div>
                  <div className="flex flex-wrap justify-center gap-1.5 pt-2">
                    {draft.starter_prompts.map((p, i) => (
                      <span
                        key={i}
                        className="px-2.5 py-1 rounded-full text-[10px] border border-current/15 opacity-90"
                      >
                        {p.title || "Prompt"}
                      </span>
                    ))}
                  </div>
                </div>
                {draft.ai_disclaimer && (
                  <div className="text-[10px] opacity-60 pt-2 border-t border-current/10">
                    {draft.ai_disclaimer}
                  </div>
                )}
              </div>
            )}

            {previewTab === "admin" && (
              <div className="space-y-4 my-auto">
                <div className="flex items-center gap-2.5 p-3 rounded-lg border border-current/15">
                  <BrandLogo branding={draft} variant="admin" themeMode={previewTheme} />
                  <div>
                    <div className="font-serif text-sm font-semibold">
                      {draft.admin_portal_title || "Control Plane"}
                    </div>
                    <div className="text-[10px] font-mono opacity-65">
                      {draft.app_title || "VoiceRag"} Admin
                    </div>
                  </div>
                </div>
                <div className="text-xs opacity-80">
                  Organization: <span className="font-medium">{draft.organization_name || "Unset"}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className="px-2.5 py-1 rounded-md text-[11px] font-medium"
                    style={{ backgroundColor: draft.primary_color, color: previewBtnFg }}
                  >
                    Primary CTA
                  </span>
                  <span
                    className="px-2.5 py-1 rounded-md text-[11px] font-medium"
                    style={{
                      backgroundColor: `${draft.accent_color}24`,
                      color: draft.accent_color,
                    }}
                  >
                    Accent Badge
                  </span>
                </div>
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Dirty-State Save Bar */}
      {isDirty && (
        <div
          data-testid="branding-dirty-bar"
          className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 w-[calc(100%-2rem)] max-w-2xl px-4 py-3 rounded-xl bg-surface border border-accent/40 shadow-modal flex items-center justify-between gap-3"
        >
          <span className="text-xs font-medium text-content-primary">
            You have unsaved branding changes.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={isSaving}
              onClick={() => setDraft(savedSnapshot)}
              className="px-3 py-1.5 rounded-lg border border-border text-xs text-content-secondary hover:bg-surface-hover"
            >
              Discard
            </button>
            <button
              type="button"
              disabled={isSaving}
              onClick={() => void handleSaveMetadata()}
              data-testid="branding-save-btn"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent text-white hover:bg-accent-hover text-xs font-medium disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{isSaving ? "Saving..." : "Save Changes"}</span>
            </button>
          </div>
        </div>
      )}

      <Modal
        isOpen={resetModalOpen}
        onClose={() => setResetModalOpen(false)}
        title="Reset Branding to VoiceRag Defaults?"
        description="This restores default VoiceRag titles, colors, starter prompts, and permanently deletes all uploaded logo and favicon assets from disk."
        confirmText="Reset to Defaults"
        confirmVariant="danger"
        isConfirming={isSaving}
        onConfirm={handleResetDefaults}
      />

      {toast && (
        <div className="fixed bottom-6 right-6 z-50">
          <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />
        </div>
      )}
    </div>
  );
}
