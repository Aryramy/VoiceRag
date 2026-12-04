"use client";

import React from "react";

interface MetricCardProps {
  title: string;
  value: string | number;
  subtext?: string;
  icon?: React.ReactNode;
  delta?: string;
  deltaPositive?: boolean;
  className?: string;
}

export function MetricCard({
  title,
  value,
  subtext,
  icon,
  delta,
  deltaPositive,
  className = "",
}: MetricCardProps) {
  return (
    <div
      className={`bg-surface border border-border rounded-xl p-5 shadow-card transition-all hover:border-border-strong ${className}`}
    >
      <div className="flex items-center justify-between text-content-muted mb-2">
        <span className="text-xs font-semibold uppercase tracking-wider">
          {title}
        </span>
        {icon && <span className="text-content-secondary">{icon}</span>}
      </div>

      <div className="text-2xl font-bold tracking-tight text-content-primary mb-1">
        {value}
      </div>

      {(subtext || delta) && (
        <div className="flex items-center gap-2 text-xs text-content-secondary">
          {delta && (
            <span
              className={`font-semibold ${
                deltaPositive ? "text-success" : "text-danger"
              }`}
            >
              {delta}
            </span>
          )}
          {subtext && <span>{subtext}</span>}
        </div>
      )}
    </div>
  );
}
