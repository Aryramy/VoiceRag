"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowUp,
  BookOpen,
  CheckCircle2,
  Hand,
  MessageSquareText,
  Mic,
  MicOff,
  PanelLeftClose,
  PanelLeftOpen,
  PhoneCall,
  PhoneOff,
  Search,
  VolumeX,
} from "lucide-react";
import { VoiceOrb } from "./VoiceOrb";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { useBranding } from "@/context/BrandingContext";
import type { MappedVoiceOrbState, VoiceOrbVisualState } from "@/lib/voiceOrbState";
import type { ClientQuotaStatus } from "@/lib/quotaTypes";
import type { AgentVoicePersonaInfo } from "./LiveKitVoiceBridge";
import type { TranscriptMessage } from "./TranscriptRail";

export interface StarterPromptItem {
  title: string;
  query: string;
}

interface VoiceStageProps {
  activeSessionTitle: string;
  isSidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  approvedSourcesCount: number;
  onOpenSources: () => void;
  isChatRailOpen: boolean;
  onToggleChatRail: () => void;
  unreadCount: number;
  messages: TranscriptMessage[];
  starterPrompts: StarterPromptItem[];
  onSelectStarterPrompt: (query: string) => void;
  onQuickAskSubmit: (query: string) => void;
  // Voice status & tracks
  isVoiceConnected: boolean;
  isConnectingVoice: boolean;
  isVoiceDisabled: boolean;
  isMicMuted: boolean;
  inputMode: "hands_free" | "ptt";
  isHoldingPtt: boolean;
  mappedOrb: MappedVoiceOrbState;
  voicePersona: AgentVoicePersonaInfo | null;
  liveVoiceCaption: string;
  micTrack: MediaStreamTrack | null;
  agentAudioTrack: MediaStreamTrack | null;
  sharedAudioContextRef: React.MutableRefObject<AudioContext | null>;
  // Actions
  onStartVoiceCall: () => void;
  onEndVoiceCall: () => void;
  onToggleMute: () => void;
  onInputModeChange: (mode: "hands_free" | "ptt") => void;
  onStartPtt: () => void;
  onStopPtt: () => void;
  onOrbPttHint: () => void;
  quotaStatus?: ClientQuotaStatus | null;
}

/**
 * Zone B: Dominant Primary Voice Stage containing the top workspace header,
 * centerpiece VoiceOrb, live status & caption strip, contextual starter chips,
 * floating voice control dock, and collapsed quick-ask affordance.
 */
export function VoiceStage({
  activeSessionTitle,
  isSidebarCollapsed,
  onToggleSidebar,
  approvedSourcesCount,
  onOpenSources,
  isChatRailOpen,
  onToggleChatRail,
  unreadCount,
  messages,
  starterPrompts,
  onSelectStarterPrompt,
  onQuickAskSubmit,
  isVoiceConnected,
  isConnectingVoice,
  isVoiceDisabled,
  isMicMuted,
  inputMode,
  isHoldingPtt,
  mappedOrb,
  voicePersona,
  liveVoiceCaption,
  micTrack,
  agentAudioTrack,
  sharedAudioContextRef,
  onStartVoiceCall,
  onEndVoiceCall,
  onToggleMute,
  onInputModeChange,
  onStartPtt,
  onStopPtt,
  onOrbPttHint,
  quotaStatus,
}: VoiceStageProps) {
  const { branding } = useBranding();
  const isQuotaBlocked = Boolean(
    quotaStatus && (quotaStatus.status === "blocked" || quotaStatus.status === "paused")
  );
  const showQuotaBanner = Boolean(
    quotaStatus &&
      quotaStatus.has_quota_row &&
      ["warning", "exceeded_soft", "blocked", "paused"].includes(quotaStatus.status)
  );
  const [quickAskValue, setQuickAskValue] = useState<string>("");
  const [debugOrbOverride, setDebugOrbOverride] = useState<VoiceOrbVisualState | null>(null);
  const [isDebugMode, setIsDebugMode] = useState<boolean>(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    setIsDebugMode(params.get("debugOrb") === "1");
  }, []);

  const effectiveOrbState = debugOrbOverride ?? mappedOrb.orbState;
  const effectivePhase = debugOrbOverride ?? mappedOrb.uiPhase;

  const lastMessageSnippet = (() => {
    if (!isVoiceConnected) {
      return "";
    }
    if (liveVoiceCaption.trim()) {
      return liveVoiceCaption.trim();
    }
    return "";
  })();

  const showStarterPrompts = messages.length === 0 && effectivePhase === "idle" && !isVoiceConnected;

  const handleOrbClick = () => {
    if (isConnectingVoice) return;
    if (!isVoiceConnected) {
      onStartVoiceCall();
      return;
    }
    if (inputMode === "ptt") {
      onOrbPttHint();
      return;
    }
    onToggleMute();
  };

  const orbAriaLabel = !isVoiceConnected
    ? isVoiceDisabled
      ? "Voice calls are disabled in settings"
      : isConnectingVoice
      ? "Connecting voice session"
      : "Start voice call"
    : inputMode === "ptt"
    ? "Push-to-Talk active. Hold Spacebar or use Hold to Talk button to speak"
    : isMicMuted
    ? "Unmute microphone"
    : "Mute microphone";

  const orbHoverHint = !isVoiceConnected
    ? isVoiceDisabled
      ? "Voice Disabled"
      : isConnectingVoice
      ? "Connecting..."
      : "Tap to Start Voice Call"
    : inputMode === "ptt"
    ? "Hold Spacebar to Talk"
    : isMicMuted
    ? "Tap to Unmute Mic"
    : "Tap to Mute Mic";

  const connectionPillConfig = (() => {
    if (isVoiceDisabled) {
      return {
        label: "Voice Disabled",
        classes: "bg-surface-subtle border-border text-content-muted",
        dot: "bg-content-muted",
      };
    }
    if (effectivePhase === "error") {
      return {
        label: "Error",
        classes: "bg-danger-subtle border-danger/30 text-danger",
        dot: "bg-danger",
      };
    }
    if (effectivePhase === "connecting") {
      return {
        label: mappedOrb.statusLabel,
        classes: "bg-warning-subtle border-warning/30 text-warning",
        dot: "bg-warning animate-pulse",
      };
    }
    if (isVoiceConnected) {
      return {
        label: "Connected",
        classes: "bg-success-subtle border-success/30 text-success",
        dot: "bg-success animate-pulse",
      };
    }
    return {
      label: "Ready",
      classes: "bg-surface-subtle border-border text-content-secondary",
      dot: "bg-accent",
    };
  })();

  const phasePillClasses = (() => {
    switch (effectivePhase) {
      case "listening":
        return "bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border-cyan-500/30";
      case "analyzing":
        return "bg-violet-500/10 text-violet-700 dark:text-violet-300 border-violet-500/30";
      case "speaking":
        return "bg-accent-subtle text-accent border-accent/30";
      case "connecting":
        return "bg-warning-subtle text-warning border-warning/30";
      case "error":
        return "bg-danger-subtle text-danger border-danger/30";
      default:
        return "bg-surface-subtle text-content-secondary border-border";
    }
  })();

  const handleQuickAskFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = quickAskValue.trim();
    if (!trimmed) return;
    setQuickAskValue("");
    onQuickAskSubmit(trimmed);
  };

  return (
    <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden relative bg-canvas">
      {/* Minimal Top Workspace Header */}
      <header className="h-14 px-4 sm:px-6 border-b border-border bg-surface/85 backdrop-blur-sm flex items-center justify-between gap-3 shrink-0 z-10">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={onToggleSidebar}
            className="p-2 min-h-8 min-w-8 rounded-lg text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
            title={isSidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={isSidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            data-testid="toggle-sidebar-btn"
          >
            {isSidebarCollapsed ? (
              <PanelLeftOpen className="w-4 h-4" />
            ) : (
              <PanelLeftClose className="w-4 h-4" />
            )}
          </button>
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-serif text-sm font-medium text-content-primary truncate">
              {branding.app_title}
            </span>
            <span className="text-content-muted text-xs hidden sm:inline">•</span>
            <span className="text-xs text-content-muted truncate max-w-[160px] sm:max-w-xs hidden sm:inline">
              {activeSessionTitle}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {/* Compact Connection Status Pill */}
          <div
            className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${connectionPillConfig.classes}`}
            data-testid="voice-connection-badge"
          >
            <span className={`w-1.5 h-1.5 rounded-full ${connectionPillConfig.dot}`} />
            <span>{connectionPillConfig.label}</span>
          </div>

          {/* Verified Sources Trigger */}
          <button
            type="button"
            onClick={onOpenSources}
            data-testid="verified-sources-btn"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 min-h-8 text-xs font-medium rounded-full bg-surface-subtle hover:bg-surface-hover border border-border text-content-primary transition-colors"
            title="Inspect verified knowledge base"
          >
            <BookOpen className="w-3.5 h-3.5 text-accent shrink-0" />
            <span className="hidden sm:inline">{approvedSourcesCount} Verified Sources</span>
            <span className="sm:hidden">{approvedSourcesCount}</span>
          </button>

          {/* Transcript / Chat Rail Toggle */}
          <button
            type="button"
            onClick={onToggleChatRail}
            aria-expanded={isChatRailOpen}
            aria-controls="transcript-chat-rail"
            data-testid="header-transcript-toggle-btn"
            className={`relative inline-flex items-center gap-1.5 px-3 py-1.5 min-h-8 rounded-full text-xs font-medium border transition-colors ${
              isChatRailOpen
                ? "bg-accent-subtle border-accent/30 text-accent"
                : "bg-surface hover:bg-surface-hover border-border text-content-primary"
            }`}
            title="Toggle Transcript & Chat (Shortcut: C)"
          >
            <MessageSquareText className="w-3.5 h-3.5 text-accent shrink-0" />
            <span className="hidden sm:inline">Transcript</span>
            {messages.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-surface-subtle border border-border text-[10px] font-mono font-semibold text-content-secondary">
                {messages.length}
              </span>
            )}
            {unreadCount > 0 && !isChatRailOpen && (
              <span
                aria-label={`${unreadCount} unread messages`}
                className="w-2 h-2 rounded-full bg-accent animate-pulse"
              />
            )}
          </button>
        </div>
      </header>

      {/* Primary Voice Stage Body */}
      <main className="flex-1 flex flex-col items-center justify-between overflow-y-auto px-4 sm:px-8 py-5 relative">
        {/* Optional Debug-only Orb Preview Strip (strictly gated behind ?debugOrb=1) */}
        {isDebugMode && (
          <div className="w-full max-w-2xl flex items-center justify-center mb-2 z-10">
            <SegmentedControl
              size="sm"
              value={debugOrbOverride ?? "live"}
              onChange={(val) =>
                setDebugOrbOverride(val === "live" ? null : (val as VoiceOrbVisualState))
              }
              options={[
                { value: "live", label: "Live State" },
                { value: "idle", label: "Idle" },
                { value: "listening", label: "Listening" },
                { value: "analyzing", label: "Analyzing" },
                { value: "speaking", label: "Speaking" },
              ]}
            />
          </div>
        )}

        {/* Centerpiece Composition */}
        <div className="flex-1 flex flex-col items-center justify-center w-full max-w-2xl my-auto py-2">
          {showQuotaBanner && quotaStatus && (
            <div
              data-testid="voice-stage-quota-banner"
              className={`mb-4 w-full max-w-lg px-3.5 py-2.5 rounded-xl border text-xs flex items-center gap-2.5 ${
                isQuotaBlocked
                  ? "bg-danger/10 border-danger/35 text-danger-content"
                  : "bg-warning/10 border-warning/35 text-warning"
              }`}
            >
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>
                {quotaStatus.reason ||
                  (isQuotaBlocked
                    ? "Usage limit reached for this billing period."
                    : "Approaching your usage quota limit.")}
                {(branding.support_email || branding.support_url) && (
                  <>
                    {" "}
                    {branding.support_email && (
                      <a href={`mailto:${branding.support_email}`} className="underline font-medium">
                        Contact Support
                      </a>
                    )}
                    {branding.support_url && (
                      <a
                        href={branding.support_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline font-medium ml-2"
                      >
                        Help Portal
                      </a>
                    )}
                  </>
                )}
              </span>
            </div>
          )}

          {/* Editorial Prompt Heading */}
          <div
            className={`text-center mb-2 transition-all duration-300 ${
              isVoiceConnected ? "opacity-55 scale-[0.97]" : "opacity-100"
            }`}
          >
            <h1 className="font-serif text-2xl sm:text-4xl text-content-primary tracking-tight leading-tight">
              {branding.welcome_headline || "What can I help you find?"}
            </h1>
            <p className="text-xs sm:text-sm text-content-muted mt-1">
              {branding.welcome_subtext ||
                "Voice-first grounded answers backed by verified internal documentation."}
            </p>
          </div>

          {/* Interactive Voice Orb */}
          <VoiceOrb
            orbState={effectiveOrbState}
            uiPhase={effectivePhase}
            micTrack={micTrack}
            agentAudioTrack={agentAudioTrack}
            sharedAudioContextRef={sharedAudioContextRef}
            ariaLabel={orbAriaLabel}
            hoverHint={orbHoverHint}
            disabled={isConnectingVoice}
            onClick={handleOrbClick}
          />

          {/* Live Status & Grounding Strip */}
          <div className="w-full max-w-xl flex flex-col items-center text-center gap-2.5 mt-1 px-2">
            {/* Centralized Polite Screen-Reader Live Status Region */}
            <div
              aria-live="polite"
              aria-atomic="true"
              className="flex flex-wrap items-center justify-center gap-2"
            >
              <span
                data-testid="voice-phase-pill"
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${phasePillClasses}`}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-current opacity-80" />
                <span>{mappedOrb.statusLabel}</span>
              </span>

              {isVoiceConnected && voicePersona && (
                <span
                  title={voicePersona.tooltipText}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono border ${
                    voicePersona.isFallback
                      ? "bg-warning-subtle text-warning border-warning/30"
                      : "bg-surface text-content-secondary border-border"
                  }`}
                >
                  <span className="font-semibold text-content-primary">
                    {voicePersona.voiceDisplay}
                  </span>
                  <span>·</span>
                  <span>{voicePersona.langDisplay}</span>
                  <span>·</span>
                  <span>{voicePersona.providerDisplay}</span>
                </span>
              )}

              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-success-subtle text-success border border-success/25">
                <CheckCircle2 className="w-3 h-3 shrink-0" />
                <span>Fail-Closed Grounding Active</span>
              </span>
            </div>

            {/* Compact Live Caption / Latest Turn Snippet */}
            <p
              data-testid="voice-live-caption"
              className="text-xs sm:text-sm text-content-secondary max-w-lg line-clamp-2 min-h-[2.25rem] flex items-center justify-center"
            >
              {lastMessageSnippet || mappedOrb.subLabel}
            </p>

            {/* Contextual Starter Prompts (Idle & Empty Session Only) */}
            {showStarterPrompts && (
              <div
                data-testid="starter-prompts-row"
                className="flex flex-wrap items-center justify-center gap-2 pt-1 max-w-xl"
              >
                {starterPrompts.map((p, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => onSelectStarterPrompt(p.query)}
                    data-testid={`starter-prompt-${idx}`}
                    className="px-3 py-2 rounded-full bg-surface hover:bg-surface-hover border border-border hover:border-accent/40 text-xs font-medium text-content-primary hover:text-accent shadow-subtle transition-all flex items-center gap-1.5"
                  >
                    <Mic className="w-3 h-3 text-accent shrink-0" />
                    <span>{p.title}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Floating Bottom Voice Control Dock */}
          <div
            data-testid="voice-control-dock"
            className="mt-5 flex flex-wrap items-center justify-center gap-2 px-3 py-2 rounded-full bg-surface/95 border border-border shadow-card backdrop-blur-md"
          >
            {/* Primary Call CTA */}
            {!isVoiceConnected ? (
              <button
                type="button"
                onClick={onStartVoiceCall}
                disabled={isConnectingVoice || isQuotaBlocked}
                data-testid="start-voice-call-btn"
                className={`inline-flex items-center gap-2 px-4 py-2 min-h-9 rounded-full text-xs sm:text-sm font-medium transition-all ${
                  isVoiceDisabled || isQuotaBlocked
                    ? "bg-surface-subtle text-content-muted border border-border hover:bg-surface-hover disabled:opacity-60"
                    : "bg-accent hover:bg-accent-hover text-white shadow-sm disabled:opacity-60"
                }`}
              >
                {isVoiceDisabled ? (
                  <>
                    <VolumeX className="w-4 h-4 shrink-0" />
                    <span>Voice Disabled</span>
                  </>
                ) : isQuotaBlocked ? (
                  <>
                    <AlertTriangle className="w-4 h-4 shrink-0 text-danger-content" />
                    <span>Quota Limit Reached</span>
                  </>
                ) : (
                  <>
                    <PhoneCall className="w-4 h-4 shrink-0" />
                    <span>{isConnectingVoice ? "Connecting..." : "Start Voice Call"}</span>
                  </>
                )}
              </button>
            ) : (
              <>
                <SegmentedControl
                  size="sm"
                  value={inputMode}
                  onChange={(val) => onInputModeChange(val as "hands_free" | "ptt")}
                  options={[
                    { value: "hands_free", label: "Hands-Free" },
                    { value: "ptt", label: "Push-to-Talk" },
                  ]}
                />

                {inputMode === "ptt" ? (
                  <button
                    type="button"
                    onMouseDown={onStartPtt}
                    onMouseUp={onStopPtt}
                    onMouseLeave={onStopPtt}
                    onTouchStart={onStartPtt}
                    onTouchEnd={onStopPtt}
                    data-testid="ptt-hold-btn"
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 min-h-9 rounded-full text-xs font-medium transition-all select-none ${
                      isHoldingPtt
                        ? "bg-success text-white ring-2 ring-success/40"
                        : "bg-surface-subtle hover:bg-surface-hover text-content-primary border border-border"
                    }`}
                    title="Hold button or hold Spacebar to speak"
                  >
                    <Hand className="w-3.5 h-3.5 shrink-0" />
                    <span>{isHoldingPtt ? "Speaking..." : "Hold to Talk"}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={onToggleMute}
                    aria-label={isMicMuted ? "Unmute microphone" : "Mute microphone"}
                    data-testid="mute-mic-btn"
                    className={`inline-flex items-center gap-1.5 px-3 py-2 min-h-9 rounded-full text-xs font-medium border transition-colors ${
                      isMicMuted
                        ? "bg-danger-subtle border-danger/30 text-danger hover:bg-danger/15"
                        : "bg-surface-subtle border-border text-content-primary hover:bg-surface-hover"
                    }`}
                    title={isMicMuted ? "Unmute microphone" : "Mute microphone"}
                  >
                    {isMicMuted ? (
                      <>
                        <MicOff className="w-3.5 h-3.5 shrink-0" />
                        <span>Unmute</span>
                      </>
                    ) : (
                      <>
                        <Mic className="w-3.5 h-3.5 shrink-0" />
                        <span>Mute</span>
                      </>
                    )}
                  </button>
                )}

                <button
                  type="button"
                  onClick={onEndVoiceCall}
                  data-testid="end-voice-call-btn"
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 min-h-9 rounded-full bg-danger-subtle hover:bg-danger/20 text-danger border border-danger/30 text-xs font-medium transition-colors"
                  title="End voice call"
                >
                  <PhoneOff className="w-3.5 h-3.5 shrink-0" />
                  <span>End Call</span>
                </button>
              </>
            )}

            <div className="w-px h-5 bg-border mx-0.5" aria-hidden="true" />

            {/* Transcript Rail Toggle inside Dock */}
            <button
              type="button"
              onClick={onToggleChatRail}
              aria-expanded={isChatRailOpen}
              aria-controls="transcript-chat-rail"
              data-testid="dock-transcript-toggle-btn"
              className={`inline-flex items-center gap-1.5 px-3 py-2 min-h-9 rounded-full text-xs font-medium transition-colors ${
                isChatRailOpen
                  ? "bg-accent-subtle text-accent"
                  : "bg-surface-subtle hover:bg-surface-hover text-content-secondary hover:text-content-primary"
              }`}
              title="Toggle Chat & Transcript Rail (Shortcut: C)"
            >
              <MessageSquareText className="w-3.5 h-3.5 shrink-0" />
              <span>{isChatRailOpen ? "Hide Chat" : "Type / Chat"}</span>
            </button>
          </div>
        </div>

        {/* Collapsed Quick-Ask Bar & Disclaimer Footer */}
        <div className="w-full max-w-xl mt-2 shrink-0 flex flex-col items-center gap-1.5">
          {!isChatRailOpen && (
            <form
              onSubmit={handleQuickAskFormSubmit}
              className="w-full flex items-center gap-2 p-1.5 pl-3.5 rounded-2xl bg-surface border border-border shadow-card focus-within:border-accent focus-within:ring-1 focus-within:ring-accent transition-all"
            >
              <Search className="w-4 h-4 text-content-muted shrink-0" />
              <input
                type="text"
                value={quickAskValue}
                onChange={(e) => setQuickAskValue(e.target.value)}
                data-testid="quick-ask-input"
                aria-label="Ask a question in text chat"
                placeholder="Type a question to open transcript, or press C..."
                className="flex-1 bg-transparent text-xs sm:text-sm text-content-primary placeholder:text-content-muted focus:outline-none py-1"
              />
              <button
                type="submit"
                disabled={!quickAskValue.trim()}
                data-testid="quick-ask-submit"
                aria-label="Send quick question"
                className="p-2 min-h-8 min-w-8 rounded-xl bg-accent hover:bg-accent-hover text-white disabled:opacity-40 transition-colors shrink-0"
              >
                <ArrowUp className="w-4 h-4" />
              </button>
            </form>
          )}
          <p className="text-[11px] text-center text-content-muted">
            Answers are strictly grounded in verified knowledge base documents.
          </p>
        </div>
      </main>
    </div>
  );
}
