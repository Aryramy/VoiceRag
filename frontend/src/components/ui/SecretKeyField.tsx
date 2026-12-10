"use client";

import React, { useState } from "react";
import { Eye, EyeOff, Copy, Check } from "lucide-react";

interface SecretKeyFieldProps {
  label: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  description?: string;
  isConfigured?: boolean;
  className?: string;
}

export function SecretKeyField({
  label,
  name,
  value,
  onChange,
  placeholder = "sk-...",
  description,
  isConfigured = false,
  className = "",
}: SecretKeyFieldProps) {
  const [show, setShow] = useState(false);
  const [copied, setCopied] = useState(false);

  const trimmed = (value || "").trim();
  // Matches GET /api/settings write-only masks: "********", "••••••", or "<prefix>...<last4>"
  const isMaskedPlaceholder = Boolean(
    trimmed && (/^[*•]+$/.test(trimmed) || trimmed.includes("..."))
  );
  const canReveal = Boolean(trimmed && !isMaskedPlaceholder);

  const handleCopy = () => {
    if (!canReveal) return;
    navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={`space-y-1.5 ${className}`}>
      <div className="flex items-center justify-between">
        <label htmlFor={name} className="block text-xs font-semibold uppercase tracking-wider text-content-secondary">
          {label}
        </label>
        {isConfigured && (
          <span className="text-xs text-success font-medium">Configured in Vault</span>
        )}
      </div>

      <div className="relative flex items-center">
        <input
          id={name}
          type={show && canReveal ? "text" : "password"}
          value={value}
          onChange={(e) => {
            if (isMaskedPlaceholder) setShow(false);
            onChange(e.target.value);
          }}
          placeholder={placeholder}
          autoComplete="off"
          spellCheck="false"
          className="w-full pl-3 pr-20 py-2 bg-surface border border-border rounded-lg text-sm font-mono text-content-primary placeholder:text-content-muted placeholder:font-sans focus:border-accent transition-colors"
        />

        <div className="absolute right-1.5 flex items-center gap-1 text-content-muted">
          {canReveal && (
            <button
              type="button"
              onClick={handleCopy}
              title="Copy to clipboard"
              className="p-1 hover:text-content-primary rounded transition-colors"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-success" /> : <Copy className="w-3.5 h-3.5" />}
            </button>
          )}

          <button
            type="button"
            disabled={!canReveal}
            onClick={() => {
              if (canReveal) setShow(!show);
            }}
            title={
              isMaskedPlaceholder
                ? "Write-only Vault secret cannot be revealed"
                : !trimmed
                  ? "Type a replacement key to toggle visibility"
                  : show
                    ? "Hide secret"
                    : "Reveal secret"
            }
            aria-label={show && canReveal ? "Hide secret" : "Reveal secret"}
            className="p-1 rounded transition-colors enabled:hover:text-content-primary disabled:opacity-35 disabled:cursor-not-allowed"
          >
            {show && canReveal ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {description && (
        <p className="text-xs text-content-muted leading-relaxed">
          {description}
        </p>
      )}
    </div>
  );
}
