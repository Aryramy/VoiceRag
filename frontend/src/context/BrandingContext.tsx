"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

export interface BrandingStarterPrompt {
  title: string;
  query: string;
}

export interface BrandingConfig {
  app_title: string;
  app_subtitle: string;
  app_description: string;
  organization_name: string;
  admin_portal_title: string;
  logo_light_url: string | null;
  logo_dark_url: string | null;
  logo_mark_url: string | null;
  favicon_url: string | null;
  primary_color: string;
  accent_color: string;
  default_theme: "system" | "light" | "dark";
  welcome_headline: string;
  welcome_subtext: string;
  starter_prompts: BrandingStarterPrompt[];
  ai_disclaimer: string;
  login_notice: string;
  support_email: string;
  support_url: string;
  privacy_url: string;
  terms_url: string;
  copyright_text: string;
  version: number;
  updated_at?: string;
}

export const DEFAULT_STARTER_PROMPTS: BrandingStarterPrompt[] = [
  {
    title: "Emergency Task SLA Policy",
    query: "What is the emergency task SLA policy and how should urgent requests be handled?",
  },
  {
    title: "Compressed Delivery (Section 2.3)",
    query: "Explain compressed delivery requirements under Section 2.3 of the SLA.",
  },
  {
    title: "Priority Escalation Workflow",
    query: "What is the required procedure for escalating critical priority tasks?",
  },
];

export const DEFAULT_BRANDING: BrandingConfig = {
  app_title: "VoiceRag",
  app_subtitle: "Enterprise AI Voice & Knowledge Assistant",
  app_description: "Multilingual voice and document RAG platform.",
  organization_name: "",
  admin_portal_title: "Control Plane",
  logo_light_url: null,
  logo_dark_url: null,
  logo_mark_url: null,
  favicon_url: null,
  primary_color: "#2563EB",
  accent_color: "#4F46E5",
  default_theme: "dark",
  welcome_headline: "What can I help you find?",
  welcome_subtext: "Voice-first grounded answers backed by verified internal documentation.",
  starter_prompts: DEFAULT_STARTER_PROMPTS,
  ai_disclaimer: "",
  login_notice: "",
  support_email: "",
  support_url: "",
  privacy_url: "",
  terms_url: "",
  copyright_text: "",
  version: 1,
};

function parseHexRgb(hex: string): [number, number, number] | null {
  const m = /^#([0-9a-fA-F]{6})$/.exec((hex || "").trim());
  if (!m) return null;
  const num = parseInt(m[1], 16);
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}

function toHex(r: number, g: number, b: number): string {
  const clamp = (n: number) => Math.max(0, Math.min(255, Math.round(n)));
  return (
    "#" +
    [clamp(r), clamp(g), clamp(b)]
      .map((x) => x.toString(16).padStart(2, "0"))
      .join("")
      .toUpperCase()
  );
}

function mixHex(hexA: string, hexB: string, weightB: number): string {
  const a = parseHexRgb(hexA);
  const b = parseHexRgb(hexB);
  if (!a || !b) return hexA;
  return toHex(
    a[0] * (1 - weightB) + b[0] * weightB,
    a[1] * (1 - weightB) + b[1] * weightB,
    a[2] * (1 - weightB) + b[2] * weightB
  );
}

export function getRelativeLuminance(hex: string): number {
  const rgb = parseHexRgb(hex);
  if (!rgb) return 0.5;
  const lin = rgb.map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
}

export function computeContrastRatio(hex1: string, hex2: string): number {
  const l1 = getRelativeLuminance(hex1);
  const l2 = getRelativeLuminance(hex2);
  const bright = Math.max(l1, l2);
  const dark = Math.min(l1, l2);
  return (bright + 0.05) / (dark + 0.05);
}

export function getAccessibleForeground(bgHex: string): "#FFFFFF" | "#0F172A" {
  const whiteRatio = computeContrastRatio(bgHex, "#FFFFFF");
  const darkRatio = computeContrastRatio(bgHex, "#0F172A");
  return whiteRatio >= darkRatio ? "#FFFFFF" : "#0F172A";
}

function applyBrandingCssVars(cfg: BrandingConfig): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const isDark = root.classList.contains("dark");
  const primary = parseHexRgb(cfg.primary_color) ? cfg.primary_color : DEFAULT_BRANDING.primary_color;
  const accent = parseHexRgb(cfg.accent_color) ? cfg.accent_color : DEFAULT_BRANDING.accent_color;
  const fg = getAccessibleForeground(primary);

  // globals.css & tailwind.config.ts consume hex strings for --accent, --accent-hover, --accent-subtle
  const isDefaultPrimary = primary.toUpperCase() === DEFAULT_BRANDING.primary_color;
  const effectiveAccent = isDefaultPrimary && isDark ? "#3B82F6" : primary;
  const hoverAccent = isDark ? mixHex(effectiveAccent, "#FFFFFF", 0.2) : mixHex(effectiveAccent, "#000000", 0.16);
  const subtleAccent = isDark ? mixHex("#141416", effectiveAccent, 0.16) : mixHex("#FFFFFF", effectiveAccent, 0.1);

  root.style.setProperty("--brand-primary", primary);
  root.style.setProperty("--brand-accent", accent);
  root.style.setProperty("--brand-primary-foreground", fg);
  root.style.setProperty("--accent", effectiveAccent);
  root.style.setProperty("--accent-hover", hoverAccent);
  root.style.setProperty("--accent-subtle", subtleAccent);
}

interface BrandingContextValue {
  branding: BrandingConfig;
  isLoaded: boolean;
  refreshBranding: () => Promise<BrandingConfig | null>;
}

const BrandingContext = createContext<BrandingContextValue>({
  branding: DEFAULT_BRANDING,
  isLoaded: false,
  refreshBranding: async () => null,
});

export function BrandingProvider({ children }: { children: React.ReactNode }) {
  const [branding, setBranding] = useState<BrandingConfig>(DEFAULT_BRANDING);
  const [isLoaded, setIsLoaded] = useState(false);

  const syncDomFromBranding = useCallback((cfg: BrandingConfig) => {
    if (typeof document === "undefined") return;

    // Only apply admin default_theme if the user has not explicitly saved a preference
    try {
      const storedTheme = localStorage.getItem("voicerag_theme");
      if (!storedTheme) {
        let shouldBeDark = true;
        if (cfg.default_theme === "light") {
          shouldBeDark = false;
        } else if (cfg.default_theme === "system") {
          shouldBeDark =
            typeof window !== "undefined" &&
            window.matchMedia?.("(prefers-color-scheme: dark)").matches;
        } else {
          shouldBeDark = true;
        }
        if (shouldBeDark) {
          document.documentElement.classList.add("dark");
          document.documentElement.setAttribute("data-theme", "dark");
        } else {
          document.documentElement.classList.remove("dark");
          document.documentElement.setAttribute("data-theme", "light");
        }
      }
    } catch {
      // Ignore storage errors cleanly
    }

    applyBrandingCssVars(cfg);

    const subtitle = (cfg.app_subtitle || "").trim();
    document.title = subtitle ? `${cfg.app_title} — ${subtitle}` : cfg.app_title;

    const metaDesc = document.querySelector('meta[name="description"]');
    if (metaDesc && cfg.app_description) {
      metaDesc.setAttribute("content", cfg.app_description);
    }

    if (cfg.favicon_url) {
      let link = document.querySelector('link[rel="icon"]') as HTMLLinkElement | null;
      if (!link) {
        link = document.createElement("link");
        link.rel = "icon";
        document.head.appendChild(link);
      }
      link.href = cfg.favicon_url;
    } else {
      const customLink = document.querySelector('link[rel="icon"][href^="/api/branding/assets/"]');
      if (customLink) {
        customLink.remove();
      }
    }
  }, []);

  const refreshBranding = useCallback(async (): Promise<BrandingConfig | null> => {
    try {
      const res = await fetch("/api/branding", { method: "GET", cache: "no-store" });
      if (!res.ok) return null;
      const data = (await res.json()) as BrandingConfig;
      setBranding(data);
      syncDomFromBranding(data);
      return data;
    } catch {
      return null;
    } finally {
      setIsLoaded(true);
    }
  }, [syncDomFromBranding]);

  useEffect(() => {
    void refreshBranding();
  }, [refreshBranding]);

  // Keep --accent / --accent-hover synced if user toggles dark/light class via sidebar
  useEffect(() => {
    if (typeof MutationObserver === "undefined") return;
    const observer = new MutationObserver(() => {
      applyBrandingCssVars(branding);
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, [branding]);

  return (
    <BrandingContext.Provider value={{ branding, isLoaded, refreshBranding }}>
      {children}
    </BrandingContext.Provider>
  );
}

export function useBranding(): BrandingContextValue {
  return useContext(BrandingContext);
}
