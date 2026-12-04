"use client";

import React from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";

interface SidebarShellProps {
  children: React.ReactNode;
  header?: React.ReactNode;
  footer?: React.ReactNode;
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
  className?: string;
}

export function SidebarShell({
  children,
  header,
  footer,
  isCollapsed = false,
  onToggleCollapse,
  className = "",
}: SidebarShellProps) {
  return (
    <aside
      className={`relative flex flex-col h-full bg-sidebar border-r border-border transition-all duration-200 select-none ${
        isCollapsed ? "w-16" : "w-64"
      } ${className}`}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-3.5 py-3 border-b border-border/60">
        {!isCollapsed && <div className="truncate flex-1">{header}</div>}
        {onToggleCollapse && (
          <button
            onClick={onToggleCollapse}
            aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="p-1.5 rounded-md text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
          >
            {isCollapsed ? (
              <PanelLeftOpen className="w-4 h-4" />
            ) : (
              <PanelLeftClose className="w-4 h-4" />
            )}
          </button>
        )}
      </div>

      {/* Main Content / Nav Items */}
      <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
        {children}
      </div>

      {/* Footer */}
      {footer && (
        <div className="px-3 py-2.5 border-t border-border/60">
          {footer}
        </div>
      )}
    </aside>
  );
}
