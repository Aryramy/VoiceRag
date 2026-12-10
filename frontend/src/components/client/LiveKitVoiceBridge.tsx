"use client";

import { useEffect, useRef, useCallback } from "react";
import { RoomEvent, type TranscriptionSegment } from "livekit-client";
import type { ClientQuotaStatus } from "@/lib/quotaTypes";
import {
  useRoomContext,
  useVoiceAssistant,
  useConnectionState,
  useLocalParticipant,
  useRemoteParticipants,
  useParticipantAttributes,
} from "@livekit/components-react";

export interface AgentVoicePersonaInfo {
  voiceDisplay: string;
  langDisplay: string;
  providerDisplay: string;
  model: string;
  isFallback: boolean;
  tooltipText: string;
}

export interface LiveKitVoiceSnapshot {
  roomConnectionState: string;
  voiceAssistantState: string;
  agentStateAttr: string;
  isSearchingKb: boolean;
  isMicMuted: boolean;
  hasAgent: boolean;
  voicePersona: AgentVoicePersonaInfo | null;
}

export interface LiveKitTrackBundle {
  micTrack: MediaStreamTrack | null;
  agentAudioTrack: MediaStreamTrack | null;
}

export interface LiveKitControlApi {
  toggleMute: () => Promise<void>;
  setInputMode: (mode: "hands_free" | "ptt") => Promise<void>;
  startPTT: () => void;
  stopPTT: () => void;
  disconnectRoom: () => void;
}

interface LiveKitVoiceBridgeProps {
  inputMode: "hands_free" | "ptt";
  onInputModeChange: (mode: "hands_free" | "ptt") => void;
  onHoldingPttChange: (holding: boolean) => void;
  onSnapshotChange: (snap: LiveKitVoiceSnapshot) => void;
  onTracksChange: (tracks: LiveKitTrackBundle) => void;
  onCaptionChange: (caption: string) => void;
  onRegisterControls: (api: LiveKitControlApi | null) => void;
  onDisconnectCallback: () => void;
  onQuotaEvent?: (topic: "lk.quota.warning" | "lk.quota.exceeded", quota: ClientQuotaStatus | null) => void;
}

function formatProviderDisplay(prov: string): string {
  if (!prov) return "LiveKit";
  const p = prov.toLowerCase().replace(/[-_]/g, "");
  if (p === "gemini") return "Gemini";
  if (p === "geminilive") return "Gemini Live";
  if (p === "openai") return "OpenAI";
  if (p === "openairealtime") return "OpenAI Realtime";
  if (p === "openrouter") return "OpenRouter";
  if (p === "cheaperinference") return "CheaperInference";
  return prov.charAt(0).toUpperCase() + prov.slice(1);
}

/**
 * Headless LiveKit room bridge mounted inside <LiveKitRoom>.
 * Emits discrete status, track references, and deduped captions without causing
 * per-frame React re-renders in sibling layout components.
 */
export function LiveKitVoiceBridge({
  inputMode,
  onInputModeChange,
  onHoldingPttChange,
  onSnapshotChange,
  onTracksChange,
  onCaptionChange,
  onRegisterControls,
  onDisconnectCallback,
  onQuotaEvent,
}: LiveKitVoiceBridgeProps) {
  const room = useRoomContext();
  const connectionState = useConnectionState(room);
  const { state: vaState, audioTrack, agentTranscriptions } = useVoiceAssistant();
  const { isMicrophoneEnabled, microphoneTrack } = useLocalParticipant();
  const remoteParticipants = useRemoteParticipants();

  const agentParticipant =
    remoteParticipants.find(
      (p) =>
        p.attributes?.tts_provider ||
        p.attributes?.tts_effective_voice ||
        p.identity?.toLowerCase().includes("agent") ||
        (p as unknown as { isAgent?: boolean }).isAgent
    ) || remoteParticipants[0];

  const attrResult = useParticipantAttributes({ participant: agentParticipant });
  const attributes = attrResult?.attributes || agentParticipant?.attributes || {};
  const agentStateAttr = attributes["agent_state"] || "";
  const isSearchingKb = attributes["searching_kb"] === "true";

  // Build persona metadata snapshot
  const voicePersona: AgentVoicePersonaInfo | null = agentParticipant
    ? (() => {
        const ttsProvider = attributes["tts_provider"] || "";
        const ttsModel = attributes["tts_model"] || "";
        const ttsLanguage = attributes["tts_language"] || "";
        const ttsRequestedVoice = attributes["tts_requested_voice"] || "";
        const ttsEffectiveVoice = attributes["tts_effective_voice"] || "";
        const ttsVoiceName = attributes["tts_voice_name"] || "";
        const isFallback = attributes["tts_fallback_applied"] === "true";
        const voiceDisplay =
          ttsVoiceName || ttsEffectiveVoice || ttsRequestedVoice || "Agent Voice";
        const langDisplay = ttsLanguage ? ttsLanguage.toUpperCase() : "EN";
        const providerDisplay = formatProviderDisplay(ttsProvider);
        const tooltipText = isFallback
          ? `Fallback voice applied${
              ttsRequestedVoice && ttsEffectiveVoice
                ? ` (${ttsRequestedVoice} -> ${ttsEffectiveVoice})`
                : ""
            }${ttsModel ? ` · ${ttsModel}` : ""}`
          : `${voiceDisplay} · ${langDisplay} · ${providerDisplay}${
              ttsModel ? ` (${ttsModel})` : ""
            }`;
        return {
          voiceDisplay,
          langDisplay,
          providerDisplay,
          model: ttsModel,
          isFallback,
          tooltipText,
        };
      })()
    : null;

  // Dedupe discrete status updates
  const lastSnapKeyRef = useRef<string>("");
  useEffect(() => {
    const isMicMuted = !isMicrophoneEnabled;
    const snap: LiveKitVoiceSnapshot = {
      roomConnectionState: String(connectionState || ""),
      voiceAssistantState: String(vaState || ""),
      agentStateAttr,
      isSearchingKb,
      isMicMuted,
      hasAgent: Boolean(agentParticipant),
      voicePersona,
    };
    const key = JSON.stringify([
      snap.roomConnectionState,
      snap.voiceAssistantState,
      snap.agentStateAttr,
      snap.isSearchingKb,
      snap.isMicMuted,
      snap.hasAgent,
      snap.voicePersona?.voiceDisplay,
      snap.voicePersona?.langDisplay,
      snap.voicePersona?.providerDisplay,
      snap.voicePersona?.isFallback,
    ]);
    if (key !== lastSnapKeyRef.current) {
      lastSnapKeyRef.current = key;
      onSnapshotChange(snap);
    }
  }, [
    connectionState,
    vaState,
    agentStateAttr,
    isSearchingKb,
    isMicrophoneEnabled,
    agentParticipant,
    voicePersona,
    onSnapshotChange,
  ]);

  // Dedupe MediaStreamTrack references by track.id
  const lastTrackIdsRef = useRef<string>("");
  const micMediaStreamTrack = microphoneTrack?.track?.mediaStreamTrack || null;
  const agentMediaStreamTrack = audioTrack?.publication?.track?.mediaStreamTrack || null;
  useEffect(() => {
    const key = `${micMediaStreamTrack?.id || ""}|${agentMediaStreamTrack?.id || ""}`;
    if (key !== lastTrackIdsRef.current) {
      lastTrackIdsRef.current = key;
      onTracksChange({
        micTrack: micMediaStreamTrack,
        agentAudioTrack: agentMediaStreamTrack,
      });
    }
  }, [micMediaStreamTrack, agentMediaStreamTrack, onTracksChange]);

  // Extract latest voice caption without high-frequency churn or TextStream disconnect rejections
  const lastCaptionRef = useRef<string>("");
  useEffect(() => {
    if (!room) return;
    const handleTranscription = (segments: TranscriptionSegment[]) => {
      try {
        if (!Array.isArray(segments) || segments.length === 0) return;
        for (let i = segments.length - 1; i >= 0; i--) {
          const txt = (segments[i]?.text || "").trim();
          if (txt && txt !== lastCaptionRef.current) {
            lastCaptionRef.current = txt;
            onCaptionChange(txt);
            break;
          }
        }
      } catch {
        // Ignore malformed transcription segments
      }
    };
    room.on(RoomEvent.TranscriptionReceived, handleTranscription);
    const handleDataReceived = (
      payload: Uint8Array,
      _participant: unknown,
      _kind: unknown,
      topic?: string
    ) => {
      if (topic !== "lk.quota.warning" && topic !== "lk.quota.exceeded") return;
      try {
        const decoded = new TextDecoder().decode(payload);
        const parsed = JSON.parse(decoded);
        onQuotaEvent?.(topic, (parsed?.quota || null) as ClientQuotaStatus | null);
      } catch {
        onQuotaEvent?.(topic, null);
      }
    };
    room.on(RoomEvent.DataReceived, handleDataReceived);
    return () => {
      room.off(RoomEvent.TranscriptionReceived, handleTranscription);
      room.off(RoomEvent.DataReceived, handleDataReceived);
    };
  }, [room, onCaptionChange, onQuotaEvent]);

  useEffect(() => {
    if (!Array.isArray(agentTranscriptions) || agentTranscriptions.length === 0) return;
    for (let i = agentTranscriptions.length - 1; i >= 0; i--) {
      const txt = (agentTranscriptions[i]?.text || "").trim();
      if (txt) {
        if (txt !== lastCaptionRef.current) {
          lastCaptionRef.current = txt;
          onCaptionChange(txt);
        }
        break;
      }
    }
  }, [agentTranscriptions, onCaptionChange]);

  // PTT timers preserving 250ms hold delay + 220ms release tail pad
  const pttStartTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pttStopTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (pttStartTimerRef.current) clearTimeout(pttStartTimerRef.current);
      if (pttStopTimerRef.current) clearTimeout(pttStopTimerRef.current);
    };
  }, []);

  const performAgentRpc = useCallback(
    async (method: string, payload: string) => {
      if (!room?.localParticipant || !agentParticipant) return;
      try {
        const lp = room.localParticipant as unknown as {
          performRpc?: (args: {
            destinationIdentity: string;
            method: string;
            payload: string;
          }) => Promise<string>;
        };
        if (typeof lp.performRpc === "function") {
          await lp.performRpc({
            destinationIdentity: agentParticipant.identity,
            method,
            payload,
          });
        }
      } catch (err) {
        console.warn(`[LiveKitVoiceBridge] RPC ${method} notice:`, err);
      }
    },
    [room, agentParticipant]
  );

  const setInputMode = useCallback(
    async (mode: "hands_free" | "ptt") => {
      onInputModeChange(mode);
      await performAgentRpc("set_input_mode", JSON.stringify({ mode }));
      try {
        await room?.localParticipant?.setMicrophoneEnabled(mode === "hands_free");
      } catch (err) {
        console.warn("[LiveKitVoiceBridge] Microphone toggle on mode switch notice:", err);
      }
    },
    [room, onInputModeChange, performAgentRpc]
  );

  const startPTT = useCallback(() => {
    if (inputMode !== "ptt") return;
    if (pttStopTimerRef.current) {
      clearTimeout(pttStopTimerRef.current);
      pttStopTimerRef.current = null;
    }
    onHoldingPttChange(true);
    pttStartTimerRef.current = setTimeout(async () => {
      try {
        await room?.localParticipant?.setMicrophoneEnabled(true);
        await performAgentRpc("start_turn", "");
      } catch (err) {
        console.warn("[LiveKitVoiceBridge] PTT start error:", err);
      }
    }, 250);
  }, [inputMode, room, onHoldingPttChange, performAgentRpc]);

  const stopPTT = useCallback(() => {
    if (inputMode !== "ptt") return;
    if (pttStartTimerRef.current) {
      clearTimeout(pttStartTimerRef.current);
      pttStartTimerRef.current = null;
    }
    onHoldingPttChange(false);
    pttStopTimerRef.current = setTimeout(async () => {
      try {
        await performAgentRpc("end_turn", "");
        await room?.localParticipant?.setMicrophoneEnabled(false);
      } catch (err) {
        console.warn("[LiveKitVoiceBridge] PTT stop error:", err);
      }
    }, 220);
  }, [inputMode, room, onHoldingPttChange, performAgentRpc]);

  const toggleMute = useCallback(async () => {
    if (!room?.localParticipant) return;
    const currentlyEnabled = room.localParticipant.isMicrophoneEnabled;
    await room.localParticipant.setMicrophoneEnabled(!currentlyEnabled);
  }, [room]);

  const disconnectRoom = useCallback(() => {
    try {
      room?.disconnect();
    } catch {
      // Ignore disconnect error
    }
    onDisconnectCallback();
  }, [room, onDisconnectCallback]);

  // Global Spacebar hotkey strictly for PTT when focus is outside interactive text inputs
  useEffect(() => {
    if (inputMode !== "ptt") return;

    const isEditable = (el: Element | null) => {
      if (!el) return false;
      const tag = el.tagName?.toLowerCase();
      return (
        tag === "input" ||
        tag === "textarea" ||
        tag === "select" ||
        (el as HTMLElement).isContentEditable
      );
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && !e.repeat && !isEditable(document.activeElement)) {
        e.preventDefault();
        startPTT();
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isEditable(document.activeElement)) {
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

  useEffect(() => {
    onRegisterControls({
      toggleMute,
      setInputMode,
      startPTT,
      stopPTT,
      disconnectRoom,
    });
    return () => onRegisterControls(null);
  }, [onRegisterControls, toggleMute, setInputMode, startPTT, stopPTT, disconnectRoom]);

  return null;
}
