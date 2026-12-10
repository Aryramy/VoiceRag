export type VoiceOrbVisualState = "idle" | "listening" | "analyzing" | "speaking";

export type VoiceUiPhase =
  | "idle"
  | "connecting"
  | "listening"
  | "analyzing"
  | "speaking"
  | "error";

export interface VoiceOrbStateInput {
  isVoiceConnected: boolean;
  isConnectingVoice: boolean;
  roomConnectionState?: string;
  voiceAssistantState?: string;
  agentStateAttr?: string;
  isSearchingKb?: boolean;
  isMicMuted?: boolean;
  inputMode?: "hands_free" | "ptt";
  isHoldingPtt?: boolean;
  voiceError?: string | null;
  isTextGenerating?: boolean;
  hasStreamingToken?: boolean;
}

export interface MappedVoiceOrbState {
  orbState: VoiceOrbVisualState;
  uiPhase: VoiceUiPhase;
  statusLabel: string;
  subLabel: string;
}

/**
 * Pure single-source-of-truth state mapper converting LiveKit voice states
 * and text RAG streaming states into VoiceOrb visuals and status copy.
 */
export function mapVoiceRagOrbState(input: VoiceOrbStateInput): MappedVoiceOrbState {
  const {
    isVoiceConnected,
    isConnectingVoice,
    roomConnectionState = "",
    voiceAssistantState = "",
    agentStateAttr = "",
    isSearchingKb = false,
    isMicMuted = false,
    inputMode = "hands_free",
    isHoldingPtt = false,
    voiceError = null,
    isTextGenerating = false,
    hasStreamingToken = false,
  } = input;

  const connLower = roomConnectionState.toLowerCase();
  const vaLower = voiceAssistantState.toLowerCase();
  const attrLower = agentStateAttr.toLowerCase();

  // 1. Error fallback when disconnected and not connecting
  if (voiceError && !isVoiceConnected && !isConnectingVoice) {
    return {
      orbState: "idle",
      uiPhase: "error",
      statusLabel: "Voice Error",
      subLabel: voiceError,
    };
  }

  // 2. Connecting / reconnecting states
  if (
    isConnectingVoice ||
    (isVoiceConnected &&
      (connLower === "connecting" ||
        connLower === "reconnecting" ||
        vaLower === "connecting" ||
        vaLower === "initializing"))
  ) {
    const isReconnecting = connLower === "reconnecting";
    return {
      orbState: "idle",
      uiPhase: "connecting",
      statusLabel: isReconnecting ? "Reconnecting" : "Connecting",
      subLabel: isReconnecting
        ? "Restoring voice connection..."
        : "Connecting to grounded voice assistant...",
    };
  }

  // 3. Active voice call states
  if (isVoiceConnected) {
    const effective = attrLower || vaLower || "idle";

    if (effective === "speaking") {
      return {
        orbState: "speaking",
        uiPhase: "speaking",
        statusLabel: "Speaking",
        subLabel: "Speaking grounded response...",
      };
    }

    if (effective === "thinking") {
      return {
        orbState: "analyzing",
        uiPhase: "analyzing",
        statusLabel: isSearchingKb ? "Searching KB" : "Analyzing",
        subLabel: isSearchingKb
          ? "Searching verified knowledge base..."
          : "Verifying fail-closed grounding...",
      };
    }

    if (inputMode === "ptt") {
      if (isHoldingPtt || effective === "listening") {
        return {
          orbState: "listening",
          uiPhase: "listening",
          statusLabel: "Listening",
          subLabel: "Listening (Push-to-Talk active)...",
        };
      }
      return {
        orbState: "idle",
        uiPhase: "listening",
        statusLabel: "Push-to-Talk",
        subLabel: "Hold Spacebar or Hold to Talk button to speak",
      };
    }

    if (isMicMuted) {
      return {
        orbState: "idle",
        uiPhase: "listening",
        statusLabel: "Mic Muted",
        subLabel: "Microphone muted — tap Orb or mic to unmute",
      };
    }

    return {
      orbState: "listening",
      uiPhase: "listening",
      statusLabel: "Listening",
      subLabel: "Listening — speak your question clearly",
    };
  }

  // 4. Standby idle state (Text chat streaming does NOT animate the Voice Orb when disconnected)
  void isTextGenerating;
  void hasStreamingToken;
  return {
    orbState: "idle",
    uiPhase: "idle",
    statusLabel: "Ready",
    subLabel: "Tap the Orb or press Start Voice Call to speak",
  };
}
