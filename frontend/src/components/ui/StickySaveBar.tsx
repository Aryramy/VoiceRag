"use client";

import React from "react";
import { Save, RotateCcw } from "lucide-react";

interface StickySaveBarProps {
  isVisible: boolean;
  onSave: () => void;
  onDiscard: () => void;
  isSaving?: boolean;
  message?: string;
}

export function StickySaveBar({
  isVisible,
  onSave,
  onDiscard,
  isSaving = false,
  message = "You have unsaved configuration changes.",
}: StickySaveBarProps) {
  if (!isVisible) return null;

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 w-full max-w-xl px-4 animate-in slide-in-from-bottom-5 duration-200">
      <div className="flex items-center justify-between p-3.5 bg-surface border border-border shadow-modal rounded-xl backdrop-blur-md">
        <div className="flex items-center gap-2 text-sm text-content-primary font-medium">
          <span className="w-2 h-2 rounded-full bg-warning animate-pulse" />
          <span>{message}</span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onDiscard}
            disabled={isSaving}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-content-secondary hover:text-content-primary hover:bg-surface-hover rounded-lg transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Discard</span>
          </button>

          <button
            type="button"
            onClick={onSave}
            disabled={isSaving}
            className="flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold bg-accent hover:bg-accent-hover text-white rounded-lg shadow-subtle transition-colors disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{isSaving ? "Saving..." : "Save Changes"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
