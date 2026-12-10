"use client";

import React, { useState, useEffect, useRef, useCallback, useMemo } from "react";
import { LiveKitRoom, RoomAudioRenderer } from "@livekit/components-react";
import {
  DisconnectReason,
  MediaDeviceFailure,
  type AudioCaptureOptions,
  type RoomOptions,
} from "livekit-client";
import { AudioDeviceResilience } from "@/components/AudioDeviceResilience";
import { useLiveKitSession } from "@/hooks/useLiveKitSession";
import { useAuth } from "@/context/AuthContext";
import { useBranding } from "@/context/BrandingContext";
import { authFetch } from "@/lib/apiClient";
import { mapVoiceRagOrbState } from "@/lib/voiceOrbState";
import {
  ClientSidebar,
  SourcesDrawer,
  VoiceStage,
  TranscriptRail,
  LiveKitVoiceBridge,
  type SessionItem,
  type CitationItem,
  type TranscriptMessage,
  type LiveKitVoiceSnapshot,
  type LiveKitTrackBundle,
  type LiveKitControlApi,
} from "@/components/client";
import { Toast } from "@/components/ui/Toast";
import type { ClientQuotaStatus } from "@/lib/quotaTypes";

// Single constant controlling initial Transcript & Chat rail state
const DEFAULT_CHAT_RAIL_OPEN = false;

// Stabilized frozen LiveKit media and room configurations
const LIVEKIT_AUDIO_CONFIG: AudioCaptureOptions = Object.freeze({
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: false,
});

const LIVEKIT_ROOM_OPTIONS: RoomOptions = Object.freeze({
  adaptiveStream: true,
  dynacast: true,
  publishDefaults: {
    dtx: true,
  },
});

const STARTER_PROMPTS = [
  {
    title: "Emergency Task SLA Policy",
    query: "What is the emergency task SLA policy and how should urgent requests be handled?",
  },
  {
    title: "Compressed Delivery (Section 2.3)",
    query: "Explain compressed delivery requirements under Section 2.3 of the SLA.",
  },
  {
    title: "Priority Escalation Workflow",
    query: "What is the required procedure for escalating critical priority tasks?",
  },
];

const INITIAL_VOICE_SNAPSHOT: LiveKitVoiceSnapshot = {
  roomConnectionState: "",
  voiceAssistantState: "",
  agentStateAttr: "",
  isSearchingKb: false,
  isMicMuted: false,
  hasAgent: false,
  voicePersona: null,
};

export default function ClientWorkspacePage() {
  const { user, isLoading: authLoading, isAuthenticated, isAdmin } = useAuth();
  const { branding } = useBranding();
  const [quotaStatus, setQuotaStatus] = useState<ClientQuotaStatus | null>(null);
  const {
    token,
    url,
    isLoading: isConnectingVoice,
    error: voiceError,
    connect,
    disconnect,
    setError,
  } = useLiveKitSession(setQuotaStatus);

  // Chat & Session states
  const [sessionId, setSessionId] = useState<string>("");
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [messages, setMessages] = useState<TranscriptMessage[]>([]);
  const [inputValue, setInputValue] = useState<string>("");
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [approvedSourcesCount, setApprovedSourcesCount] = useState<number>(0);

  // Layout & Drawer UI states
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState<boolean>(false);
  const [isChatRailOpen, setIsChatRailOpen] = useState<boolean>(DEFAULT_CHAT_RAIL_OPEN);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [isSourcesOpen, setIsSourcesOpen] = useState<boolean>(false);
  const [activeCitation, setActiveCitation] = useState<CitationItem | null>(null);
  const [deviceNotice, setDeviceNotice] = useState<string | null>(null);
  const [isVoiceDisabled, setIsVoiceDisabled] = useState<boolean>(false);

  // Voice runtime bridge state (discrete transitions & track references only)
  const [voiceSnapshot, setVoiceSnapshot] = useState<LiveKitVoiceSnapshot>(INITIAL_VOICE_SNAPSHOT);
  const [voiceTracks, setVoiceTracks] = useState<LiveKitTrackBundle>({
    micTrack: null,
    agentAudioTrack: null,
  });
  const [liveVoiceCaption, setLiveVoiceCaption] = useState<string>("");
  const [inputMode, setInputMode] = useState<"hands_free" | "ptt">("hands_free");
  const [isHoldingPtt, setIsHoldingPtt] = useState<boolean>(false);

  const liveKitControlsRef = useRef<LiveKitControlApi | null>(null);
  const sharedAudioContextRef = useRef<AudioContext | null>(null);
  const isUserDisconnectingRef = useRef<boolean>(false);
  const noticeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const localUnsavedSessionRef = useRef<string | null>(null);
  const prevMessagesLenRef = useRef<number>(0);

  const sessionStorageKey = user?.id
    ? `voicerag_active_session_id_${user.id}`
    : "voicerag_active_session_id";

  // Cleanup shared AudioContext on route unmount (e.g. navigating to Admin Console)
  useEffect(() => {
    return () => {
      if (sharedAudioContextRef.current && sharedAudioContextRef.current.state !== "closed") {
        sharedAudioContextRef.current.close().catch(() => {});
        sharedAudioContextRef.current = null;
      }
      if (noticeTimerRef.current) {
        clearTimeout(noticeTimerRef.current);
      }
    };
  }, []);

  // Initialize or restore active session scoped to the authenticated user
  useEffect(() => {
    if (authLoading || !isAuthenticated || !user?.id) {
      setSessionId("");
      setMessages([]);
      setSessions([]);
      return;
    }
    const saved = localStorage.getItem(sessionStorageKey);
    if (saved) {
      setSessionId(saved);
    } else {
      const newId = `session-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
      localUnsavedSessionRef.current = newId;
      setSessionId(newId);
      localStorage.setItem(sessionStorageKey, newId);
    }
  }, [authLoading, isAuthenticated, user?.id, sessionStorageKey]);

  // Fetch approved sources count (all roles) and effective voice status (admin-only settings endpoint)
  useEffect(() => {
    if (authLoading || !isAuthenticated) return;

    authFetch("/api/sources")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && Array.isArray(data.sources)) {
          setApprovedSourcesCount(data.sources.length);
        }
      })
      .catch((err) => console.error("Failed to load sources count:", err));

    if (isAdmin) {
      authFetch("/api/settings")
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (data?.effective?.effective_voice_provider === "disabled") {
            setIsVoiceDisabled(true);
          } else {
            setIsVoiceDisabled(false);
          }
        })
        .catch(() => {});
    }
  }, [authLoading, isAuthenticated, isAdmin]);

  // Fetch sessions list
  const refreshQuota = useCallback(async () => {
    if (authLoading || !isAuthenticated) return;
    try {
      const res = await authFetch("/api/quota/me");
      if (res.ok) {
        const data = await res.json();
        setQuotaStatus(data as ClientQuotaStatus);
      }
    } catch {
      // Passive quota meter failures should never interrupt workspace
    }
  }, [authLoading, isAuthenticated]);

  const refreshSessions = useCallback(async () => {
    if (authLoading || !isAuthenticated) return;
    try {
      const res = await authFetch("/api/chat");
      if (res.ok) {
        const data = await res.json();
        setSessions(data.sessions || []);
      }
    } catch (err) {
      console.error("Failed to load sessions:", err);
    }
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    refreshSessions();
    refreshQuota();
  }, [refreshSessions, refreshQuota]);

  // Load chat history whenever sessionId changes
  const loadChatHistory = useCallback(
    async (sid: string) => {
      if (!sid || authLoading || !isAuthenticated) return;
      if (localUnsavedSessionRef.current === sid) {
        prevMessagesLenRef.current = 0;
        setMessages([]);
        return;
      }
      try {
        const res = await authFetch(`/api/chat?session_id=${encodeURIComponent(sid)}`);
        if (res.status === 403 || res.status === 404) {
          const freshId = `session-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
          localUnsavedSessionRef.current = freshId;
          localStorage.setItem(sessionStorageKey, freshId);
          setSessionId(freshId);
          prevMessagesLenRef.current = 0;
          setMessages([]);
          return;
        }
        if (res.ok) {
          const data = await res.json();
          if (data && Array.isArray(data.history)) {
            const loaded: TranscriptMessage[] = data.history.map((item: any, idx: number) => {
              let citations: CitationItem[] = [];
              if (item.citations_json) {
                try {
                  citations = JSON.parse(item.citations_json);
                } catch {
                  citations = [];
                }
              }
              return {
                id: `${sid}-${idx}`,
                sender: item.sender === "user" ? "user" : "agent",
                content: item.content,
                citations,
                timestamp: item.timestamp,
              };
            });
            prevMessagesLenRef.current = loaded.length;
            setMessages(loaded);
          }
        }
      } catch (err) {
        console.error("Failed to load chat history:", err);
      }
    },
    [authLoading, isAuthenticated, sessionStorageKey]
  );

  useEffect(() => {
    if (sessionId) {
      loadChatHistory(sessionId);
    }
  }, [sessionId, loadChatHistory]);

  // Track unread badge when messages arrive while TranscriptRail is collapsed
  useEffect(() => {
    if (isChatRailOpen) {
      setUnreadCount(0);
      prevMessagesLenRef.current = messages.length;
      return;
    }
    if (messages.length > prevMessagesLenRef.current) {
      const added = messages.length - prevMessagesLenRef.current;
      setUnreadCount((prev) => prev + added);
    }
    prevMessagesLenRef.current = messages.length;
  }, [messages.length, isChatRailOpen]);

  // Reset transient voice states cleanly whenever room session ends
  useEffect(() => {
    if (!token || !url) {
      setVoiceSnapshot(INITIAL_VOICE_SNAPSHOT);
      setVoiceTracks({ micTrack: null, agentAudioTrack: null });
      setLiveVoiceCaption("");
      setIsHoldingPtt(false);
    }
  }, [token, url]);

  // Global keyboard shortcut: 'C' toggles TranscriptRail (ignored inside interactive inputs)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const active = document.activeElement;
      const tag = active?.tagName?.toLowerCase();
      if (
        tag === "input" ||
        tag === "textarea" ||
        tag === "select" ||
        (active as HTMLElement | null)?.isContentEditable
      ) {
        return;
      }
      if (e.key.toLowerCase() === "c") {
        setIsChatRailOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  // Non-fatal audio device notices
  const showDeviceNotice = useCallback((msg: string) => {
    setDeviceNotice(msg);
    if (noticeTimerRef.current) clearTimeout(noticeTimerRef.current);
    noticeTimerRef.current = setTimeout(() => {
      setDeviceNotice(null);
    }, 4000);
  }, []);

  const handleMediaDeviceFailure = useCallback(
    (failure?: MediaDeviceFailure, kind?: MediaDeviceKind) => {
      console.warn("LiveKit Media Device Failure:", { failure, kind });
      let label = "Audio device";
      if (kind === "audioinput") label = "Microphone";
      else if (kind === "audiooutput") label = "Speaker";

      if (failure === MediaDeviceFailure.PermissionDenied) {
        showDeviceNotice(`${label} access denied. Please verify browser permissions.`);
      } else if (failure === MediaDeviceFailure.NotFound) {
        showDeviceNotice(`${label} not found — please connect an audio device.`);
      } else if (failure === MediaDeviceFailure.DeviceInUse) {
        showDeviceNotice(`${label} is in use by another application.`);
      } else {
        setError(
          `${label} could not be initialized. Please check your microphone/speaker settings.`
        );
      }
    },
    [showDeviceNotice, setError]
  );

  const handleRoomError = useCallback(
    (err: Error) => {
      console.error("LiveKit Room Error:", err);
      const msg = err?.message || "";
      const lowerMsg = msg.toLowerCase();
      const errName = err?.name || "";

      if (
        msg.includes("Failed due to shutdown") ||
        lowerMsg.includes("shutdown") ||
        isUserDisconnectingRef.current
      ) {
        return;
      }

      const isConnectionError =
        errName === "ConnectionError" ||
        lowerMsg.includes("signal connection") ||
        lowerMsg.includes("failed to fetch") ||
        lowerMsg.includes("connection refused") ||
        lowerMsg.includes("serverunreachable");

      if (!isConnectionError) {
        const mediaFailure = MediaDeviceFailure.getFailure(err);
        if (
          mediaFailure === MediaDeviceFailure.PermissionDenied ||
          mediaFailure === MediaDeviceFailure.NotFound ||
          mediaFailure === MediaDeviceFailure.DeviceInUse
        ) {
          handleMediaDeviceFailure(mediaFailure);
          return;
        }

        if (
          errName === "OverconstrainedError" ||
          errName === "AbortError" ||
          lowerMsg.includes("device not found") ||
          lowerMsg.includes("could not start audio source") ||
          lowerMsg.includes("device in use")
        ) {
          if (lowerMsg.includes("device not found")) {
            handleMediaDeviceFailure(MediaDeviceFailure.NotFound);
          } else if (
            lowerMsg.includes("device in use") ||
            lowerMsg.includes("could not start audio source")
          ) {
            handleMediaDeviceFailure(MediaDeviceFailure.DeviceInUse);
          } else {
            handleMediaDeviceFailure(undefined);
          }
          return;
        }
      }

      setError(
        `WebRTC Connection Error (${url}): ${msg || "Failed to connect to LiveKit voice service."}`
      );
    },
    [url, setError, handleMediaDeviceFailure]
  );

  const handleRoomDisconnected = useCallback(
    (reason?: DisconnectReason) => {
      console.info("LiveKit Room Disconnected. Reason:", reason);
      disconnect();
    },
    [disconnect]
  );

  // Resume/create AudioContext inside Start Voice Call user gesture so autoplay never silences AnalyserNode
  const ensureAudioContextResumed = useCallback(() => {
    if (typeof window === "undefined") return;
    const Ctor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return;
    try {
      if (!sharedAudioContextRef.current || sharedAudioContextRef.current.state === "closed") {
        sharedAudioContextRef.current = new Ctor();
      }
      if (sharedAudioContextRef.current.state === "suspended") {
        sharedAudioContextRef.current.resume().catch(() => {});
      }
    } catch {
      // Ignore AudioContext gesture resume failures
    }
  }, []);

  // Session CRUD handlers
  const handleNewChat = useCallback(() => {
    const newId = `session-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
    localUnsavedSessionRef.current = newId;
    prevMessagesLenRef.current = 0;
    setSessionId(newId);
    localStorage.setItem(sessionStorageKey, newId);
    setMessages([]);
    setInputValue("");
    setUnreadCount(0);
    refreshSessions();
  }, [refreshSessions, sessionStorageKey]);

  const handleSelectSession = useCallback(
    (id: string) => {
      localUnsavedSessionRef.current = null;
      setSessionId(id);
      localStorage.setItem(sessionStorageKey, id);
      setUnreadCount(0);
    },
    [sessionStorageKey]
  );

  const handleRenameSession = useCallback(
    async (id: string, newTitle: string) => {
      try {
        const res = await authFetch(`/api/sessions/${encodeURIComponent(id)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: newTitle }),
        });
        if (res.ok) {
          await refreshSessions();
        }
      } catch (err) {
        console.error("Failed to rename session:", err);
      }
    },
    [refreshSessions]
  );

  const handleDeleteSession = useCallback(
    async (id: string) => {
      try {
        const res = await authFetch(`/api/sessions/${encodeURIComponent(id)}`, {
          method: "DELETE",
        });
        if (res.ok) {
          if (id === sessionId) {
            handleNewChat();
          } else {
            await refreshSessions();
          }
        }
      } catch (err) {
        console.error("Failed to delete session:", err);
      }
    },
    [sessionId, handleNewChat, refreshSessions]
  );

  // Send message (preserved SSE streaming & JSON fallback)
  const handleSendMessage = useCallback(
    async (textToSend?: string) => {
      const text = (textToSend ?? inputValue).trim();
      if (!text || isGenerating) return;

      const currentSid = sessionId || `session-${Date.now()}`;
      localUnsavedSessionRef.current = null;
      if (!sessionId) {
        setSessionId(currentSid);
        localStorage.setItem(sessionStorageKey, currentSid);
      }

      const userMsg: TranscriptMessage = {
        id: `msg-${Date.now()}`,
        sender: "user",
        content: text,
        timestamp: new Date().toISOString(),
      };

      setMessages((prev) => [...prev, userMsg]);
      if (textToSend === undefined) {
        setInputValue("");
      }
      setIsGenerating(true);

      try {
        const res = await authFetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            session_id: currentSid,
            message: text,
            stream: true,
          }),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const detail = errData?.detail;
          if (detail && typeof detail === "object") {
            if (detail.quota) {
              setQuotaStatus(detail.quota as ClientQuotaStatus);
            }
            throw new Error(detail.message || `Request failed with status ${res.status}`);
          }
          throw new Error(detail || errData?.error || `Request failed with status ${res.status}`);
        }

        const contentType = res.headers.get("content-type") || "";
        if (contentType.includes("text/event-stream") && res.body) {
          const assistantId = `msg-${Date.now()}-agent`;
          let streamedContent = "";
          let streamedCitations: CitationItem[] = [];

          setMessages((prev) => [
            ...prev,
            {
              id: assistantId,
              sender: "agent",
              content: "",
              citations: [],
              timestamp: new Date().toISOString(),
            },
          ]);

          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split("\n\n");
            buffer = lines.pop() || "";

            for (const line of lines) {
              const trimmed = line.trim();
              if (!trimmed.startsWith("data: ")) continue;
              try {
                const data = JSON.parse(trimmed.slice(6));
                if (data.type === "citations") {
                  streamedCitations = data.citations || [];
                  setMessages((prev) =>
                    prev.map((m) =>
                      m.id === assistantId ? { ...m, citations: streamedCitations } : m
                    )
                  );
                } else if (data.type === "token") {
                  streamedContent += data.text || "";
                  setMessages((prev) =>
                    prev.map((m) =>
                      m.id === assistantId ? { ...m, content: streamedContent } : m
                    )
                  );
                } else if (data.type === "done") {
                  if (data.answer) streamedContent = data.answer;
                  if (data.citations) streamedCitations = data.citations;
                  setMessages((prev) =>
                    prev.map((m) =>
                      m.id === assistantId
                        ? { ...m, content: streamedContent, citations: streamedCitations }
                        : m
                    )
                  );
                } else if (data.type === "quota_status" && data.quota) {
                  setQuotaStatus(data.quota as ClientQuotaStatus);
                  if (data.quota.status === "warning" || data.quota.status === "exceeded_soft") {
                    showDeviceNotice(data.quota.reason || "Approaching your usage quota limit.");
                  }
                } else if (data.type === "error") {
                  const errText =
                    data.error || "An error occurred while formulating the answer.";
                  streamedContent = `⚠️ ${errText}`;
                  setMessages((prev) =>
                    prev.map((m) =>
                      m.id === assistantId
                        ? { ...m, content: streamedContent, citations: streamedCitations }
                        : m
                    )
                  );
                }
              } catch (pErr) {
                console.warn("Failed to parse SSE line:", line, pErr);
              }
            }
          }
          refreshSessions();
          refreshQuota();
        } else {
          const data = await res.json();
          const assistantMsg: TranscriptMessage = {
            id: `msg-${Date.now()}-agent`,
            sender: "agent",
            content: data.answer || "No response received.",
            citations: data.citations || [],
            timestamp: new Date().toISOString(),
          };
          setMessages((prev) => [...prev, assistantMsg]);
          refreshSessions();
          refreshQuota();
        }
      } catch (err: any) {
        const errorMsg: TranscriptMessage = {
          id: `msg-${Date.now()}-err`,
          sender: "agent",
          content: `Error: Unable to process request. Please ensure the backend is available. (${
            err?.message || "Unknown error"
          })`,
          timestamp: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, errorMsg]);
      } finally {
        setIsGenerating(false);
      }
    },
    [inputValue, isGenerating, sessionId, sessionStorageKey, refreshSessions]
  );

  // Auto-open TranscriptRail when user clicks starter prompt or submits quick-ask
  const handleSelectStarterPrompt = useCallback(
    (query: string) => {
      setIsChatRailOpen(true);
      handleSendMessage(query);
    },
    [handleSendMessage]
  );

  const handleQuickAskSubmit = useCallback(
    (query: string) => {
      setIsChatRailOpen(true);
      handleSendMessage(query);
    },
    [handleSendMessage]
  );

  // Voice Call start / disconnect lifecycle
  const handleStartVoiceCall = useCallback(() => {
    if (token || isConnectingVoice) return;
    if (isVoiceDisabled) {
      setError(
        "Voice calls are currently disabled in Settings (100% Offline Text Mode). You can enable a voice provider in AI Provider & Voice Control Center."
      );
      return;
    }
    ensureAudioContextResumed();
    isUserDisconnectingRef.current = false;
    const roomSlug =
      (sessionId || "default").replace(/[^a-zA-Z0-9_-]/g, "").slice(-16) || "default";
    const uniqueRoomName = `voice-room-${roomSlug}-${Date.now()}`;
    connect(uniqueRoomName, undefined, sessionId);
  }, [token, isConnectingVoice, isVoiceDisabled, ensureAudioContextResumed, sessionId, connect, setError]);

  const handleEndVoiceCall = useCallback(() => {
    isUserDisconnectingRef.current = true;
    if (liveKitControlsRef.current) {
      liveKitControlsRef.current.disconnectRoom();
    } else {
      disconnect();
    }
    setTimeout(() => {
      isUserDisconnectingRef.current = false;
    }, 500);
  }, [disconnect]);

  const handleCitationClick = useCallback(
    (messageCitations: CitationItem[] | undefined, index1Based: number) => {
      if (!messageCitations || messageCitations.length === 0) return;
      const citation = messageCitations[index1Based - 1];
      if (citation) {
        setActiveCitation(citation);
        setIsSourcesOpen(true);
      }
    },
    []
  );

  const handleInspectCitation = useCallback((citation: CitationItem) => {
    setActiveCitation(citation);
    setIsSourcesOpen(true);
  }, []);

  const handleOpenSources = useCallback(() => {
    setActiveCitation(null);
    setIsSourcesOpen(true);
  }, []);

  const handleToggleSidebar = useCallback(() => {
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setIsMobileSidebarOpen((prev) => !prev);
    } else {
      setIsSidebarCollapsed((prev) => !prev);
    }
  }, []);

  const handleToggleChatRail = useCallback(() => {
    setIsChatRailOpen((prev) => !prev);
  }, []);

  const handleRegisterControls = useCallback((api: LiveKitControlApi | null) => {
    liveKitControlsRef.current = api;
  }, []);

  // Determine whether streaming agent bubble has emitted its first token yet
  const lastMsg = messages[messages.length - 1];
  const hasStreamingToken = Boolean(
    lastMsg && lastMsg.sender === "agent" && lastMsg.content && lastMsg.content.length > 0
  );

  const isQuotaBlocked = Boolean(
    quotaStatus && (quotaStatus.status === "blocked" || quotaStatus.status === "paused")
  );

  const isVoiceConnected = Boolean(token && url);

  useEffect(() => {
    if (!isVoiceConnected) {
      refreshQuota();
    }
  }, [isVoiceConnected, refreshQuota]);

  // Abort stuck "Connecting" calls if LiveKit fails to connect or no agent joins/initializes within 20s
  useEffect(() => {
    if (!isVoiceConnected) return;
    const connLower = (voiceSnapshot.roomConnectionState || "").toLowerCase();
    const vaLower = (voiceSnapshot.voiceAssistantState || "").toLowerCase();
    const isAgentReady =
      connLower === "connected" &&
      voiceSnapshot.hasAgent &&
      vaLower !== "" &&
      vaLower !== "connecting" &&
      vaLower !== "initializing" &&
      vaLower !== "pre-connect-buffering" &&
      vaLower !== "disconnected";
    if (isAgentReady) return;

    let resetFlagTimer: ReturnType<typeof setTimeout> | null = null;
    const timer = setTimeout(() => {
      const reason =
        connLower !== "connected"
          ? "Timed out connecting to the LiveKit voice server. Please check your connection and try again."
          : "Voice assistant did not become ready within 20 seconds. Please verify the voice worker service and try again.";
      isUserDisconnectingRef.current = true;
      if (liveKitControlsRef.current) {
        liveKitControlsRef.current.disconnectRoom();
      }
      setError(reason);
      resetFlagTimer = setTimeout(() => {
        isUserDisconnectingRef.current = false;
      }, 500);
    }, 20000);

    return () => {
      clearTimeout(timer);
      if (resetFlagTimer) clearTimeout(resetFlagTimer);
    };
  }, [
    isVoiceConnected,
    voiceSnapshot.roomConnectionState,
    voiceSnapshot.voiceAssistantState,
    voiceSnapshot.hasAgent,
    setError,
  ]);

  const mappedOrb = useMemo(
    () =>
      mapVoiceRagOrbState({
        isVoiceConnected,
        isConnectingVoice,
        roomConnectionState: voiceSnapshot.roomConnectionState,
        voiceAssistantState: voiceSnapshot.voiceAssistantState,
        agentStateAttr: voiceSnapshot.agentStateAttr,
        isSearchingKb: voiceSnapshot.isSearchingKb,
        isMicMuted: voiceSnapshot.isMicMuted,
        inputMode,
        isHoldingPtt,
        voiceError,
        isTextGenerating: false,
        hasStreamingToken: false,
      }),
    [
      isVoiceConnected,
      isConnectingVoice,
      voiceSnapshot,
      inputMode,
      isHoldingPtt,
      voiceError,
    ]
  );

  const activeSessionTitle =
    sessions.find((s) => s.session_id === sessionId)?.title || "Current Conversation";

  if (authLoading || !isAuthenticated) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-canvas text-content-muted text-xs">
        Verifying workspace session...
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-canvas text-content-primary">
      {/* Zone A: Collapsible Left Navigation Sidebar */}
      <ClientSidebar
        sessions={sessions}
        activeSessionId={sessionId}
        onSelectSession={handleSelectSession}
        onNewChat={handleNewChat}
        onRenameSession={handleRenameSession}
        onDeleteSession={handleDeleteSession}
        onOpenSourcesDrawer={handleOpenSources}
        approvedSourcesCount={approvedSourcesCount}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed((prev) => !prev)}
        isMobileOpen={isMobileSidebarOpen}
        onCloseMobile={() => setIsMobileSidebarOpen(false)}
        quotaStatus={quotaStatus}
      />

      {/* Zone B: Dominant Primary Voice Stage */}
      <VoiceStage
        activeSessionTitle={activeSessionTitle}
        isSidebarCollapsed={isSidebarCollapsed}
        onToggleSidebar={handleToggleSidebar}
        approvedSourcesCount={approvedSourcesCount}
        onOpenSources={handleOpenSources}
        isChatRailOpen={isChatRailOpen}
        onToggleChatRail={handleToggleChatRail}
        unreadCount={unreadCount}
        messages={messages}
        starterPrompts={branding.starter_prompts || []}
        onSelectStarterPrompt={handleSelectStarterPrompt}
        onQuickAskSubmit={handleQuickAskSubmit}
        isVoiceConnected={isVoiceConnected}
        isConnectingVoice={isConnectingVoice}
        isVoiceDisabled={isVoiceDisabled}
        isMicMuted={voiceSnapshot.isMicMuted}
        inputMode={inputMode}
        isHoldingPtt={isHoldingPtt}
        mappedOrb={mappedOrb}
        voicePersona={voiceSnapshot.voicePersona}
        liveVoiceCaption={liveVoiceCaption}
        micTrack={voiceTracks.micTrack}
        agentAudioTrack={voiceTracks.agentAudioTrack}
        sharedAudioContextRef={sharedAudioContextRef}
        onStartVoiceCall={handleStartVoiceCall}
        onEndVoiceCall={handleEndVoiceCall}
        onToggleMute={() => liveKitControlsRef.current?.toggleMute()}
        onInputModeChange={(mode) => {
          if (liveKitControlsRef.current) {
            liveKitControlsRef.current.setInputMode(mode);
          } else {
            setInputMode(mode);
          }
        }}
        onStartPtt={() => liveKitControlsRef.current?.startPTT()}
        onStopPtt={() => liveKitControlsRef.current?.stopPTT()}
        onOrbPttHint={() =>
          showDeviceNotice("Push-to-Talk active — hold Spacebar or Hold to Talk button.")
        }
        quotaStatus={quotaStatus}
      />

      {/* Zone C: Secondary Collapsible Transcript & Text Chat Rail */}
      <TranscriptRail
        isOpen={isChatRailOpen}
        onClose={() => setIsChatRailOpen(false)}
        messages={messages}
        inputValue={inputValue}
        onInputChange={setInputValue}
        onSendMessage={() => handleSendMessage()}
        isGenerating={isGenerating}
        approvedSourcesCount={approvedSourcesCount}
        onCitationClick={handleCitationClick}
        onInspectCitation={handleInspectCitation}
        isQuotaBlocked={isQuotaBlocked}
        quotaReason={quotaStatus?.reason}
      />

      {/* Headless LiveKit WebRTC Room & Bridge (stays mounted independent of drawers) */}
      {token && url && (
        <div className="sr-only" aria-hidden="true">
          <LiveKitRoom
            token={token}
            serverUrl={url}
            audio={LIVEKIT_AUDIO_CONFIG}
            options={LIVEKIT_ROOM_OPTIONS}
            connect={true}
            onError={handleRoomError}
            onDisconnected={handleRoomDisconnected}
            onMediaDeviceFailure={handleMediaDeviceFailure}
          >
            <RoomAudioRenderer />
            <AudioDeviceResilience onNotice={showDeviceNotice} />
            <LiveKitVoiceBridge
              inputMode={inputMode}
              onInputModeChange={setInputMode}
              onHoldingPttChange={setIsHoldingPtt}
              onSnapshotChange={setVoiceSnapshot}
              onTracksChange={setVoiceTracks}
              onCaptionChange={setLiveVoiceCaption}
              onRegisterControls={handleRegisterControls}
              onDisconnectCallback={disconnect}
              onQuotaEvent={(topic, q) => {
                if (q) setQuotaStatus(q);
                if (topic === "lk.quota.exceeded") {
                  showDeviceNotice(q?.reason || "Usage quota reached. Voice call ending.");
                } else {
                  showDeviceNotice(q?.reason || "Approaching usage quota threshold.");
                }
              }}
            />
          </LiveKitRoom>
        </div>
      )}

      {/* Device Notice Toast */}
      {deviceNotice && (
        <div className="fixed bottom-20 left-1/2 -translate-x-1/2 z-50">
          <Toast
            message={deviceNotice}
            type="info"
            onClose={() => setDeviceNotice(null)}
          />
        </div>
      )}

      {/* Voice Error Toast */}
      {voiceError && (
        <div className="fixed bottom-20 left-1/2 -translate-x-1/2 z-50">
          <Toast
            message={voiceError}
            type="error"
            onClose={() => setError("")}
          />
        </div>
      )}

      {/* Right Slide-Over Sources & Grounding Drawer */}
      <SourcesDrawer
        isOpen={isSourcesOpen}
        onClose={() => {
          setIsSourcesOpen(false);
          setActiveCitation(null);
        }}
        activeCitation={activeCitation}
        onSelectCitation={setActiveCitation}
        initialTab={activeCitation ? "citations" : "sources"}
      />
    </div>
  );
}
