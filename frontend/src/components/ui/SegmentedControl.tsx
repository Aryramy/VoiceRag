"use client";

import React from "react";

interface Option {
  value: string;
  label: string;
  icon?: React.ReactNode;
}

interface SegmentedControlProps {
  options: Option[];
  value: string;
  onChange: (value: string) => void;
  size?: "sm" | "md";
  className?: string;
}

export function SegmentedControl({
  options,
  value,
  onChange,
  size = "md",
  className = "",
}: SegmentedControlProps) {
  const sizeClasses = size === "sm" ? "text-xs py-1 px-2.5" : "text-sm py-1.5 px-3";

  return (
    <div
      className={`inline-flex items-center bg-surface-subtle border border-border p-0.5 rounded-lg select-none ${className}`}
      role="radiogroup"
    >
      {options.map((option) => {
        const isSelected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={isSelected}
            onClick={() => onChange(option.value)}
            className={`flex items-center gap-1.5 rounded-md font-medium transition-all ${sizeClasses} ${
              isSelected
                ? "bg-surface text-content-primary shadow-subtle border border-border/80"
                : "text-content-muted hover:text-content-secondary hover:bg-surface-hover/50"
            }`}
          >
            {option.icon && <span className="opacity-80">{option.icon}</span>}
            <span>{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}
