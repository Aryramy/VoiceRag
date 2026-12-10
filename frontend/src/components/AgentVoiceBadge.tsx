"use client";

import React, { useState } from "react";
import {
  useRemoteParticipants,
  useParticipantAttributes,
} from "@livekit/components-react";
import { AlertTriangle, Volume2 } from "lucide-react";

export function AgentVoiceBadge() {
  const remoteParticipants = useRemoteParticipants();

  // Find agent participant
  const agentParticipant =
    remoteParticipants.find(
      (p) =>
        p.attributes?.tts_provider ||
        p.attributes?.tts_effective_voice ||
        p.identity?.toLowerCase().includes("agent") ||
        (p as any).isAgent
    ) || remoteParticipants[0];

  const attrResult = useParticipantAttributes({ participant: agentParticipant });
  const attributes = attrResult?.attributes || agentParticipant?.attributes || {};

  const [showTooltip, setShowTooltip] = useState(false);

  if (!agentParticipant) {
    return (
      <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono bg-surface-subtle border border-border text-content-muted shadow-subtle animate-pulse">
        <span className="w-1.5 h-1.5 rounded-full bg-content-muted" />
        <span>Initializing Agent...</span>
      </div>
    );
  }

  const ttsProvider = attributes["tts_provider"] || "";
  const ttsModel = attributes["tts_model"] || "";
  const ttsLanguage = attributes["tts_language"] || "";
  const ttsRequestedVoice = attributes["tts_requested_voice"] || "";
  const ttsEffectiveVoice = attributes["tts_effective_voice"] || "";
  const ttsVoiceName = attributes["tts_voice_name"] || "";
  const isFallback = attributes["tts_fallback_applied"] === "true";

  // Persona name
  const voiceDisplay =
    ttsVoiceName ||
    ttsEffectiveVoice ||
    ttsRequestedVoice ||
    "Agent Voice";

  // Language code
  const langDisplay = ttsLanguage ? ttsLanguage.toUpperCase() : "EN";

  // Formatted provider
  const formatProvider = (prov: string): string => {
    if (!prov) return "LiveKit";
    const p = prov.toLowerCase().replace(/[-_]/g, "");
    if (p === "gemini") return "Gemini";
    if (p === "geminilive") return "Gemini Live";
    if (p === "openai") return "OpenAI";
    if (p === "openairealtime") return "OpenAI Realtime";
    if (p === "openrouter") return "OpenRouter";
    if (p === "cheaperinference") return "CheaperInference";
    return prov.charAt(0).toUpperCase() + prov.slice(1);
  };

  const providerDisplay = formatProvider(ttsProvider);

  const tooltipText = isFallback
    ? `Fallback voice applied${
        ttsRequestedVoice && ttsEffectiveVoice
          ? ` (Requested: ${ttsRequestedVoice} → Effective: ${ttsEffectiveVoice})`
          : ""
      }${ttsModel ? ` · Model: ${ttsModel}` : ""}`
    : `Persona: ${voiceDisplay} · Language: ${langDisplay} · Provider: ${providerDisplay}${
        ttsModel ? ` (${ttsModel})` : ""
      }`;

  return (
    <div
      className="relative inline-flex items-center"
      onMouseEnter={() => setShowTooltip(true)}
      onMouseLeave={() => setShowTooltip(false)}
    >
      <div
        className={`group inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium tracking-wide transition-all duration-200 shadow-subtle select-none cursor-default ${
          isFallback
            ? "bg-warning-subtle text-warning border border-warning/40 hover:bg-warning-subtle/80"
            : "bg-surface text-content-primary border border-border hover:border-border-strong"
        }`}
        role="status"
        aria-label={tooltipText}
      >
        {isFallback ? (
          <AlertTriangle className="w-3.5 h-3.5 text-warning shrink-0" />
        ) : (
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-accent" />
          </span>
        )}

        <div className="flex items-center gap-1.5 font-mono text-[11px]">
          <span className="font-semibold text-content-primary">{voiceDisplay}</span>
          <span className="text-content-muted">·</span>
          <span
            className={`font-semibold ${
              isFallback ? "text-warning" : "text-success"
            }`}
          >
            {langDisplay}
          </span>
          <span className="text-content-muted">·</span>
          <span className="text-content-secondary">{providerDisplay}</span>
        </div>

        {isFallback && (
          <span className="text-[10px] font-semibold tracking-wider uppercase px-1.5 py-0.2 rounded bg-warning-subtle text-warning border border-warning/30">
            Fallback
          </span>
        )}
      </div>

      {/* Floating Tooltip */}
      {showTooltip && (
        <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2.5 py-1.5 rounded-lg bg-surface border border-border text-[11px] text-content-primary shadow-dropdown whitespace-nowrap z-50 animate-in fade-in duration-150 pointer-events-none">
          <div className="flex items-center gap-1.5">
            {isFallback ? (
              <AlertTriangle className="w-3.5 h-3.5 text-warning shrink-0" />
            ) : (
              <Volume2 className="w-3.5 h-3.5 text-accent shrink-0" />
            )}
            <span>{tooltipText}</span>
          </div>
          <div className="absolute top-full left-1/2 -translate-x-1/2 -mt-[1px] border-4 border-transparent border-t-surface" />
        </div>
      )}
    </div>
  );
}
