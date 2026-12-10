"use client";

import React, { useEffect, useRef } from "react";
import { ArrowUp, BookOpen, Bot, MessageSquareText, PanelRightClose, User } from "lucide-react";
import { MarkdownRenderer } from "@/components/ui/MarkdownRenderer";
import { useBranding } from "@/context/BrandingContext";
import type { CitationItem } from "./SourcesDrawer";

export interface TranscriptMessage {
  id: string;
  sender: "user" | "agent";
  content: string;
  citations?: CitationItem[];
  timestamp?: string;
}

interface TranscriptRailProps {
  isOpen: boolean;
  onClose: () => void;
  messages: TranscriptMessage[];
  inputValue: string;
  onInputChange: (val: string) => void;
  onSendMessage: () => void;
  isGenerating: boolean;
  approvedSourcesCount: number;
  onCitationClick: (citations: CitationItem[] | undefined, index1Based: number) => void;
  onInspectCitation: (citation: CitationItem) => void;
  isQuotaBlocked?: boolean;
  quotaReason?: string | null;
}

function formatMessageTime(ts?: string): string {
  if (!ts) return "";
  try {
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

/**
 * Secondary collapsible Transcript & Text Chat rail (Zone C).
 * Stays mounted across open/close transitions so scroll positions,
 * streaming turns, and unsent input drafts are never lost.
 */
export const TranscriptRail = React.memo(function TranscriptRail({
  isOpen,
  onClose,
  messages,
  inputValue,
  onInputChange,
  onSendMessage,
  isGenerating,
  approvedSourcesCount,
  onCitationClick,
  onInspectCitation,
  isQuotaBlocked = false,
  quotaReason = null,
}: TranscriptRailProps) {
  const { branding } = useBranding();
  const asideRef = useRef<HTMLElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Apply native `inert` when collapsed so hidden elements stay out of focus order
  useEffect(() => {
    const el = asideRef.current as (HTMLElement & { inert: boolean }) | null;
    if (el) {
      el.inert = !isOpen;
    }
  }, [isOpen]);

  // Smoothly auto-scroll to newest turn while open
  useEffect(() => {
    if (isOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [isOpen, messages, isGenerating]);

  // Auto-grow textarea cleanly up to 4 lines
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 96)}px`;
  }, [inputValue]);

  // Escape key closes mobile/overlay rail
  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && window.innerWidth < 1024) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  return (
    <>
      {/* Mobile backdrop when open on <1024px viewports */}
      {isOpen && (
        <div
          onClick={onClose}
          aria-hidden="true"
          className="fixed inset-0 z-30 bg-black/40 backdrop-blur-[2px] lg:hidden transition-opacity"
        />
      )}

      <aside
        ref={asideRef}
        id="transcript-chat-rail"
        aria-label="Transcript and text chat"
        data-testid="transcript-rail"
        className={`fixed lg:relative inset-y-0 right-0 z-40 flex flex-col bg-sidebar/95 border-border transition-all duration-200 ease-out shrink-0 ${
          isOpen
            ? "w-[360px] max-w-[92vw] translate-x-0 opacity-100 border-l shadow-modal lg:shadow-none"
            : "w-[360px] max-w-[92vw] translate-x-full opacity-0 pointer-events-none lg:translate-x-0 lg:w-0 lg:border-l-0 lg:overflow-hidden"
        }`}
      >
        {/* Rail Header */}
        <div className="h-14 px-4 border-b border-border flex items-center justify-between shrink-0 bg-surface/80">
          <div className="flex items-center gap-2 min-w-0">
            <MessageSquareText className="w-4 h-4 text-accent shrink-0" />
            <span className="text-xs font-semibold uppercase tracking-wider text-content-primary truncate">
              Transcript &amp; Chat
            </span>
            <span className="px-1.5 py-0.5 rounded-full bg-surface-subtle border border-border text-[10px] font-mono font-semibold text-content-secondary">
              {messages.length}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Collapse transcript and chat rail"
            data-testid="close-transcript-rail-btn"
            className="p-2 min-h-8 min-w-8 rounded-lg text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
            title="Collapse Transcript (Shortcut: C)"
          >
            <PanelRightClose className="w-4 h-4" />
          </button>
        </div>

        {/* Unified Scrollable Feed */}
        <div
          className="flex-1 overflow-y-auto px-3.5 py-4 space-y-4"
          data-testid="transcript-messages-list"
        >
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center px-4 py-12 text-content-muted">
              <MessageSquareText className="w-7 h-7 mb-2 opacity-40" />
              <p className="text-xs font-medium text-content-secondary">No conversation turns yet</p>
              <p className="text-[11px] mt-1 leading-relaxed">
                Start a voice call with the Orb or ask a text question below. All answers are strictly grounded in approved documents.
              </p>
            </div>
          ) : (
            messages.map((msg) => {
              const timeStr = formatMessageTime(msg.timestamp);
              if (msg.sender === "user") {
                return (
                  <div key={msg.id} className="flex flex-col items-end gap-1">
                    <div className="flex items-end gap-2 justify-end max-w-[92%]">
                      <div className="px-3.5 py-2.5 rounded-2xl rounded-br-sm bg-accent text-white text-xs sm:text-[13px] leading-relaxed shadow-subtle whitespace-pre-wrap break-words">
                        {msg.content}
                      </div>
                      <div className="w-6 h-6 rounded-full bg-accent/15 border border-accent/30 flex items-center justify-center shrink-0 text-accent">
                        <User className="w-3.5 h-3.5" />
                      </div>
                    </div>
                    {timeStr && (
                      <span className="text-[10px] text-content-muted pr-8">{timeStr}</span>
                    )}
                  </div>
                );
              }

              return (
                <div key={msg.id} className="flex flex-col items-start gap-1">
                  <div className="flex items-start gap-2 max-w-[96%]">
                    <div className="w-6 h-6 rounded-full bg-surface border border-border flex items-center justify-center shrink-0 mt-0.5 text-accent">
                      <Bot className="w-3.5 h-3.5" />
                    </div>
                    <div className="min-w-0 flex-1 px-3.5 py-2.5 rounded-2xl rounded-bl-sm bg-surface border border-border text-content-primary text-xs sm:text-[13px] leading-relaxed shadow-subtle">
                      {!msg.content ? (
                        <div className="flex items-center gap-2 text-xs text-content-muted py-0.5">
                          <span className="w-2 h-2 rounded-full bg-accent animate-ping shrink-0" />
                          <span>
                            {msg.citations && msg.citations.length > 0
                              ? "Reading verified sources & formulating answer..."
                              : "Searching verified knowledge base..."}
                          </span>
                        </div>
                      ) : (
                        <MarkdownRenderer
                          content={msg.content}
                          citations={msg.citations}
                          onCitationClick={(idx) => onCitationClick(msg.citations, idx)}
                        />
                      )}

                      {msg.citations && msg.citations.length > 0 && (
                        <div
                          className={`flex items-center gap-1.5 flex-wrap ${
                            msg.content
                              ? "mt-2.5 pt-2.5 border-t border-border"
                              : "mt-2 pt-2 border-t border-border/40"
                          }`}
                        >
                          <span className="text-[10px] font-medium text-content-muted flex items-center gap-1">
                            <BookOpen className="w-3 h-3 text-accent" />
                            Sources:
                          </span>
                          {msg.citations.map((c, cIdx) => (
                            <button
                              key={`${msg.id}-cite-${cIdx}`}
                              type="button"
                              onClick={() => onInspectCitation(c)}
                              className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-canvas hover:bg-surface-hover border border-border text-content-secondary hover:text-content-primary transition-colors truncate max-w-[160px]"
                              title={`Inspect ${c.source_file} (${c.chunk_id})`}
                            >
                              [{cIdx + 1}] {c.source_file}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                  {timeStr && (
                    <span className="text-[10px] text-content-muted pl-8">
                      {branding.app_title} {timeStr ? `• ${timeStr}` : ""}
                    </span>
                  )}
                </div>
              );
            })
          )}

          {isGenerating && (!messages.length || messages[messages.length - 1].sender === "user") && (
            <div className="flex gap-2 justify-start">
              <div className="w-6 h-6 rounded-full bg-surface border border-border flex items-center justify-center shrink-0 mt-0.5 text-accent">
                <Bot className="w-3.5 h-3.5" />
              </div>
              <div className="bg-surface border border-border rounded-2xl px-3.5 py-2.5 text-xs text-content-muted flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-accent animate-ping" />
                <span>Searching verified knowledge base &amp; formulating answer...</span>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Sticky Composer */}
        <div className="p-3 border-t border-border bg-surface/90 shrink-0">
          {isQuotaBlocked && (
            <div
              data-testid="chat-quota-blocked-banner"
              className="mb-2 px-3 py-2 rounded-lg bg-danger/10 border border-danger/30 text-[11px] text-danger-content"
            >
              {quotaReason || "Usage limit reached. Contact your administrator to top up or reset your quota."}
              {branding.support_email && (
                <>
                  {" "}
                  <a href={`mailto:${branding.support_email}`} className="underline font-medium">
                    {branding.support_email}
                  </a>
                </>
              )}
              {branding.support_url && (
                <>
                  {" "}
                  <a href={branding.support_url} target="_blank" rel="noopener noreferrer" className="underline font-medium">
                    Support
                  </a>
                </>
              )}
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!isQuotaBlocked) onSendMessage();
            }}
            className={`flex items-end gap-2 rounded-xl border border-border bg-canvas focus-within:ring-1 focus-within:ring-accent focus-within:border-accent p-1.5 transition-all ${
              isQuotaBlocked ? "opacity-60" : ""
            }`}
          >
            <textarea
              ref={textareaRef}
              value={inputValue}
              disabled={isQuotaBlocked}
              onChange={(e) => onInputChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (!isQuotaBlocked) onSendMessage();
                }
              }}
              rows={1}
              data-testid="chat-composer-input"
              aria-label="Ask a follow-up question"
              placeholder={
                isQuotaBlocked
                  ? "Usage limit reached"
                  : "Ask anything about verified policies, SLAs..."
              }
              className="flex-1 bg-transparent border-0 px-2.5 py-1.5 text-xs sm:text-[13px] text-content-primary placeholder:text-content-muted focus:outline-none resize-none max-h-24"
            />
            <button
              type="submit"
              disabled={!inputValue.trim() || isGenerating || isQuotaBlocked}
              data-testid="chat-composer-submit"
              aria-label="Send query"
              className="p-2 min-h-8 min-w-8 rounded-lg bg-accent text-white hover:bg-accent-hover disabled:opacity-40 disabled:hover:bg-accent transition-colors shrink-0"
              title="Send query"
            >
              <ArrowUp className="w-4 h-4" />
            </button>
          </form>
          <div className="flex items-center justify-between mt-1.5 px-1 text-[10px] text-content-muted">
            <span>Grounded in {approvedSourcesCount} verified docs</span>
            <span>
              Toggle rail: <kbd className="font-mono px-1 rounded bg-surface-subtle border border-border">C</kbd>
            </span>
          </div>
          {branding.ai_disclaimer && (
            <p
              data-testid="chat-ai-disclaimer"
              className="mt-1 px-1 text-[10px] text-content-muted/85 leading-snug"
            >
              {branding.ai_disclaimer}
            </p>
          )}
        </div>
      </aside>
    </>
  );
});
