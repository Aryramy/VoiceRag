"use client";

import React from "react";

export type BadgeVariant =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "approved"
  | "pending"
  | "success"
  | "error"
  | "info"
  | "warning"
  | "danger"
  | "neutral";

interface BadgeProps {
  variant?: BadgeVariant;
  children: React.ReactNode;
  dot?: boolean;
  className?: string;
}

const variantStyles: Record<BadgeVariant, { container: string; dot: string }> = {
  idle: {
    container: "bg-surface-subtle text-content-muted border-border",
    dot: "bg-content-muted",
  },
  listening: {
    container: "bg-accent-subtle text-accent border-accent/30",
    dot: "bg-accent animate-pulse",
  },
  thinking: {
    container: "bg-warning-subtle text-warning border-warning/30",
    dot: "bg-warning animate-ping",
  },
  speaking: {
    container: "bg-success-subtle text-success border-success/30",
    dot: "bg-success animate-pulse",
  },
  approved: {
    container: "bg-success-subtle text-success border-success/30",
    dot: "bg-success",
  },
  pending: {
    container: "bg-warning-subtle text-warning border-warning/30",
    dot: "bg-warning",
  },
  success: {
    container: "bg-success-subtle text-success border-success/30",
    dot: "bg-success",
  },
  error: {
    container: "bg-danger-subtle text-danger border-danger/30",
    dot: "bg-danger",
  },
  info: {
    container: "bg-accent-subtle text-accent border-accent/30",
    dot: "bg-accent",
  },
  warning: {
    container: "bg-warning-subtle text-warning border-warning/30",
    dot: "bg-warning",
  },
  danger: {
    container: "bg-danger-subtle text-danger border-danger/30",
    dot: "bg-danger",
  },
  neutral: {
    container: "bg-surface-subtle text-content-secondary border-border",
    dot: "bg-content-secondary",
  },
};

export function Badge({
  variant = "neutral",
  children,
  dot = true,
  className = "",
}: BadgeProps) {
  const styles = variantStyles[variant] || variantStyles.neutral;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium border select-none transition-colors ${styles.container} ${className}`}
    >
      {dot && (
        <span
          className={`w-1.5 h-1.5 rounded-full shrink-0 ${styles.dot}`}
          aria-hidden="true"
        />
      )}
      <span className="truncate">{children}</span>
    </span>
  );
}
