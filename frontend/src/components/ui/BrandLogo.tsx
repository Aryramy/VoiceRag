"use client";

import React from "react";
import { Shield } from "lucide-react";
import type { BrandingConfig } from "@/context/BrandingContext";

interface BrandLogoProps {
  branding: BrandingConfig;
  variant?: "auto" | "mark" | "admin";
  themeMode?: "light" | "dark";
  className?: string;
}

/**
 * Renders theme-aware custom brand image (logo_dark / logo_light / logo_mark)
 * or falls back cleanly to a contrasting monogram / admin shield mark.
 */
export function BrandLogo({
  branding,
  variant = "auto",
  themeMode,
  className = "",
}: BrandLogoProps) {
  const isDark =
    themeMode === "dark"
      ? true
      : themeMode === "light"
      ? false
      : typeof document !== "undefined"
      ? document.documentElement.classList.contains("dark")
      : true;

  let src: string | null = null;
  if (variant === "mark") {
    src = branding.logo_mark_url || (isDark ? branding.logo_dark_url : branding.logo_light_url) || branding.logo_light_url;
  } else if (variant === "admin") {
    src = branding.logo_mark_url || (isDark ? branding.logo_dark_url : branding.logo_light_url) || branding.logo_light_url;
  } else {
    src = isDark
      ? branding.logo_dark_url || branding.logo_light_url || branding.logo_mark_url
      : branding.logo_light_url || branding.logo_dark_url || branding.logo_mark_url;
  }

  if (src) {
    return (
      <img
        src={src}
        alt={branding.app_title || "Brand logo"}
        className={
          variant === "mark" || variant === "admin"
            ? `w-7 h-7 object-contain rounded-md shrink-0 ${className}`
            : `max-h-9 max-w-[160px] object-contain shrink-0 ${className}`
        }
      />
    );
  }

  if (variant === "admin") {
    return (
      <div
        className={`w-8 h-8 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent shrink-0 ${className}`}
      >
        <Shield className="w-4 h-4" />
      </div>
    );
  }

  const initial = (branding.app_title || "V").trim().charAt(0).toUpperCase() || "V";
  return (
    <div
      className={`w-7 h-7 rounded-md bg-accent flex items-center justify-center font-bold text-xs select-none shrink-0 ${className}`}
      style={{ color: "var(--brand-primary-foreground, #FFFFFF)" }}
    >
      {initial}
    </div>
  );
}
