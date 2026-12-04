"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  useRoomContext,
  useVoiceAssistant,
  BarVisualizer,
  useRemoteParticipants,
  useParticipantAttributes,
} from "@livekit/components-react";
import {
  Mic,
  MicOff,
  PhoneOff,
  Radio,
  Search,
  Volume2,
  Hand,
} from "lucide-react";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { AgentVoiceBadge } from "@/components/AgentVoiceBadge";

interface VoiceStageBarProps {
  onDisconnect?: () => void;
  defaultMode?: "hands_free" | "ptt";
}

export function VoiceStageBar({
  onDisconnect,
  defaultMode = "hands_free",
}: VoiceStageBarProps) {
  const room = useRoomContext();
  const { state, audioTrack } = useVoiceAssistant();
  const remoteParticipants = useRemoteParticipants();

  // Find agent participant identity for RPC
  const agentParticipant =
    remoteParticipants.find(
      (p) =>
        p.attributes?.tts_provider ||
        p.identity?.toLowerCase().includes("agent") ||
        (p as any).isAgent
    ) || remoteParticipants[0];

  const attrResult = useParticipantAttributes({ participant: agentParticipant });
  const attributes = attrResult?.attributes || agentParticipant?.attributes || {};
  const agentStateAttr = attributes["agent_state"] || state || "idle";

  const [inputMode, setInputMode] = useState<"hands_free" | "ptt">(defaultMode);
  const [isMicMuted, setIsMicMuted] = useState<boolean>(false);
  const [isHoldingPTT, setIsHoldingPTT] = useState<boolean>(false);
  const [isPTTActive, setIsPTTActive] = useState<boolean>(false);

  // Timers for PTT debouncing
  const pttStartTimerRef = useRef<NodeJS.Timeout | null>(null);
  const pttStopTimerRef = useRef<NodeJS.Timeout | null>(null);

  // Sync mic mute state from LiveKit local participant
  useEffect(() => {
    if (!room?.localParticipant) return;
    const checkMute = () => {
      setIsMicMuted(!room.localParticipant.isMicrophoneEnabled);
    };
    checkMute();
    room.localParticipant.on("trackMuted", checkMute);
    room.localParticipant.on("trackUnmuted", checkMute);
    return () => {
      room.localParticipant.off("trackMuted", checkMute);
      room.localParticipant.off("trackUnmuted", checkMute);
    };
  }, [room]);

  // Set participant input mode via RPC
  const notifyInputModeChange = useCallback(
    async (mode: "hands_free" | "ptt") => {
      if (!room?.localParticipant || !agentParticipant) return;
      try {
        if (typeof (room.localParticipant as any).performRpc === "function") {
          await (room.localParticipant as any).performRpc({
            destinationIdentity: agentParticipant.identity,
            method: "set_input_mode",
            payload: JSON.stringify({ mode }),
          });
        }
      } catch (err) {
        console.warn("Could not set agent input mode via RPC:", err);
      }
    },
    [room, agentParticipant]
  );

  const handleModeChange = useCallback(
    (newMode: string) => {
      const mode = newMode as "hands_free" | "ptt";
      setInputMode(mode);
      notifyInputModeChange(mode);

      // In PTT mode, mute microphone initially until user holds PTT
      if (mode === "ptt") {
        room?.localParticipant?.setMicrophoneEnabled(false);
      } else {
        room?.localParticipant?.setMicrophoneEnabled(true);
      }
    },
    [room, notifyInputModeChange]
  );

  // PTT Start with 250ms hold delay (prevents accidental clicks)
  const startPTT = useCallback(() => {
    if (inputMode !== "ptt") return;
    if (pttStopTimerRef.current) {
      clearTimeout(pttStopTimerRef.current);
      pttStopTimerRef.current = null;
    }
    setIsHoldingPTT(true);

    pttStartTimerRef.current = setTimeout(async () => {
      setIsPTTActive(true);
      try {
        await room?.localParticipant?.setMicrophoneEnabled(true);
        if (
          agentParticipant &&
          typeof (room?.localParticipant as any)?.performRpc === "function"
        ) {
          (room.localParticipant as any).performRpc({
            destinationIdentity: agentParticipant.identity,
            method: "start_turn",
            payload: "",
          });
        }
      } catch (e) {
        console.warn("PTT start error:", e);
      }
    }, 250);
  }, [inputMode, room, agentParticipant]);

  // PTT Stop with 220ms release tail pad (prevents cutting off final word)
  const stopPTT = useCallback(() => {
    if (inputMode !== "ptt") return;
    if (pttStartTimerRef.current) {
      clearTimeout(pttStartTimerRef.current);
      pttStartTimerRef.current = null;
    }
    setIsHoldingPTT(false);

    pttStopTimerRef.current = setTimeout(async () => {
      setIsPTTActive(false);
      try {
        if (
          agentParticipant &&
          typeof (room?.localParticipant as any)?.performRpc === "function"
        ) {
          (room.localParticipant as any).performRpc({
            destinationIdentity: agentParticipant.identity,
            method: "end_turn",
            payload: "",
          });
        }
        await room?.localParticipant?.setMicrophoneEnabled(false);
      } catch (e) {
        console.warn("PTT stop error:", e);
      }
    }, 220);
  }, [inputMode, room, agentParticipant]);

  // Global Spacebar hotkey for PTT when not focused in an input/textarea
  useEffect(() => {
    if (inputMode !== "ptt") return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && !e.repeat) {
        const activeTag = document.activeElement?.tagName?.toLowerCase();
        if (
          activeTag === "input" ||
          activeTag === "textarea" ||
          (document.activeElement as HTMLElement)?.isContentEditable
        ) {
          return;
        }
        e.preventDefault();
        startPTT();
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space") {
        const activeTag = document.activeElement?.tagName?.toLowerCase();
        if (
          activeTag === "input" ||
          activeTag === "textarea" ||
          (document.activeElement as HTMLElement)?.isContentEditable
        ) {
          return;
        }
        e.preventDefault();
        stopPTT();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("keyup", handleKeyUp);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("keyup", handleKeyUp);
    };
  }, [inputMode, startPTT, stopPTT]);

  // Toggle Mute (Hands-Free mode)
  const toggleMute = async () => {
    if (!room?.localParticipant) return;
    const currentEnabled = room.localParticipant.isMicrophoneEnabled;
    await room.localParticipant.setMicrophoneEnabled(!currentEnabled);
    setIsMicMuted(currentEnabled);
  };

  // State badge configuration
  const getStatusConfig = () => {
    const s = (agentStateAttr || "").toLowerCase();
    if (s === "listening") {
      return {
        label: "Listening...",
        color: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
        icon: Mic,
        pulse: true,
      };
    }
    if (s === "thinking") {
      const isSearchingKb = attributes["searching_kb"] === "true";
      return {
        label: isSearchingKb ? "Searching Knowledge Base..." : "Thinking...",
        color: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30",
        icon: isSearchingKb ? Search : Radio,
        pulse: true,
      };
    }
    if (s === "speaking") {
      return {
        label: "Speaking",
        color: "bg-accent/10 text-accent border-accent/30",
        icon: Volume2,
        pulse: false,
      };
    }
    return {
      label: "Ready",
      color: "bg-surface-subtle text-content-muted border-border",
      icon: Radio,
      pulse: false,
    };
  };

  const status = getStatusConfig();
  const StatusIcon = status.icon;

  return (
    <div className="w-full max-w-3xl mx-auto p-3 sm:p-4 rounded-2xl bg-surface/95 backdrop-blur-md border border-border shadow-modal transition-all">
      <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
        {/* Left: Persona badge + Status */}
        <div className="flex items-center gap-2.5 flex-wrap">
          <AgentVoiceBadge />

          <div
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${status.color} ${
              status.pulse ? "animate-pulse" : ""
            }`}
          >
            <StatusIcon className="w-3.5 h-3.5" />
            <span>{status.label}</span>
          </div>
        </div>

        {/* Center: Audio Waveform / Visualizer */}
        <div className="w-32 h-6 flex items-center justify-center">
          {audioTrack ? (
            <BarVisualizer
              state={state}
              barCount={12}
              trackRef={audioTrack}
              className="w-full h-full flex items-center justify-center gap-1"
            />
          ) : (
            <div className="flex items-center gap-1 text-[11px] text-content-muted">
              <span className="w-1.5 h-1.5 rounded-full bg-success animate-ping" />
              <span>Live Voice</span>
            </div>
          )}
        </div>

        {/* Right: Controls & Modes */}
        <div className="flex items-center gap-2">
          {/* Mode Switcher */}
          <SegmentedControl
            value={inputMode}
            onChange={handleModeChange}
            options={[
              { value: "hands_free", label: "Hands-Free" },
              { value: "ptt", label: "Push-to-Talk" },
            ]}
            size="sm"
          />

          {/* Dynamic Mic / PTT Trigger */}
          {inputMode === "ptt" ? (
            <button
              onMouseDown={startPTT}
              onMouseUp={stopPTT}
              onTouchStart={startPTT}
              onTouchEnd={stopPTT}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all flex items-center gap-1.5 select-none ${
                isPTTActive
                  ? "bg-emerald-600 text-white shadow-md ring-2 ring-emerald-400"
                  : isHoldingPTT
                  ? "bg-emerald-500/80 text-white"
                  : "bg-surface-subtle hover:bg-surface-hover text-content-primary border border-border"
              }`}
              title="Click and hold, or hold Spacebar"
            >
              <Hand className="w-3.5 h-3.5" />
              <span>{isPTTActive ? "Speaking..." : "Hold to Talk"}</span>
            </button>
          ) : (
            <button
              onClick={toggleMute}
              className={`p-2 rounded-lg text-xs font-medium border transition-colors ${
                isMicMuted
                  ? "bg-danger/10 border-danger/30 text-danger-content hover:bg-danger/20"
                  : "bg-surface-subtle border-border text-content-primary hover:bg-surface-hover"
              }`}
              title={isMicMuted ? "Unmute microphone" : "Mute microphone"}
              aria-label={isMicMuted ? "Unmute microphone" : "Mute microphone"}
            >
              {isMicMuted ? (
                <MicOff className="w-4 h-4" />
              ) : (
                <Mic className="w-4 h-4" />
              )}
            </button>
          )}

          {/* End Call Button */}
          <button
            onClick={() => {
              if (room) room.disconnect();
              if (onDisconnect) onDisconnect();
            }}
            className="p-2 rounded-lg bg-danger/10 hover:bg-danger/20 text-danger-content border border-danger/30 transition-colors"
            title="End voice conversation"
            aria-label="End call"
          >
            <PhoneOff className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
