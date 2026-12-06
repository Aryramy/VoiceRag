"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  LiveKitRoom,
  RoomAudioRenderer,
} from "@livekit/components-react";
import {
  DisconnectReason,
  MediaDeviceFailure,
  type AudioCaptureOptions,
  type RoomOptions,
} from "livekit-client";
import {
  PhoneCall,
  PhoneOff,
  BookOpen,
  Send,
  PanelLeftClose,
  PanelLeftOpen,
  ArrowUp,
  User,
  Bot,
  HelpCircle,
  FileText,
  CheckCircle2,
  VolumeX,
} from "lucide-react";
import { AudioDeviceResilience } from "@/components/AudioDeviceResilience";
import { useLiveKitSession } from "@/hooks/useLiveKitSession";
import { useAuth } from "@/context/AuthContext";
import { authFetch } from "@/lib/apiClient";
import {
  ClientSidebar,
  SourcesDrawer,
  VoiceStageBar,
  type SessionItem,
  type CitationItem,
} from "@/components/client";
import { MarkdownRenderer } from "@/components/ui/MarkdownRenderer";
import { Badge } from "@/components/ui/Badge";
import { Toast } from "@/components/ui/Toast";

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

interface ChatMessage {
  id: string;
  sender: "user" | "agent";
  content: string;
  citations?: CitationItem[];
  timestamp?: string;
}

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

export default function ClientWorkspacePage() {
  const { user, isLoading: authLoading, isAuthenticated, isAdmin } = useAuth();
  const { token, url, isLoading: isConnectingVoice, error: voiceError, connect, disconnect, setError } =
    useLiveKitSession();

  // Chat & Session states
  const [sessionId, setSessionId] = useState<string>("");
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputValue, setInputValue] = useState<string>("");
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [approvedSourcesCount, setApprovedSourcesCount] = useState<number>(0);

  // UI state
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(false);
  const [isSourcesOpen, setIsSourcesOpen] = useState<boolean>(false);
  const [activeCitation, setActiveCitation] = useState<CitationItem | null>(null);
  const [deviceNotice, setDeviceNotice] = useState<string | null>(null);
  const [isVoiceDisabled, setIsVoiceDisabled] = useState<boolean>(false);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const isUserDisconnectingRef = useRef<boolean>(false);
  const noticeTimerRef = useRef<NodeJS.Timeout | null>(null);
  const localUnsavedSessionRef = useRef<string | null>(null);

  const sessionStorageKey = user?.id ? `voicerag_active_session_id_${user.id}` : "voicerag_active_session_id";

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
  }, [refreshSessions]);

  // Load chat history whenever sessionId changes
  const loadChatHistory = useCallback(async (sid: string) => {
    if (!sid || authLoading || !isAuthenticated) return;
    if (localUnsavedSessionRef.current === sid) {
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
        setMessages([]);
        return;
      }
      if (res.ok) {
        const data = await res.json();
        if (data && Array.isArray(data.history)) {
          const loaded: ChatMessage[] = data.history.map((item: any, idx: number) => {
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
          setMessages(loaded);
        }
      }
    } catch (err) {
      console.error("Failed to load chat history:", err);
    }
  }, [authLoading, isAuthenticated, sessionStorageKey]);

  useEffect(() => {
    if (sessionId) {
      loadChatHistory(sessionId);
    }
  }, [sessionId, loadChatHistory]);

  // Auto-scroll chat to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isGenerating]);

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
        setError(`${label} could not be initialized. Please check your microphone/speaker settings.`);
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

      // Check connection/signaling errors before media failure inspection because
      // LiveKit's MediaDeviceFailure.getFailure(err) returns MediaDeviceFailure.Other
      // for any generic Error with a .name property (including ConnectionError).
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
          } else if (lowerMsg.includes("device in use") || lowerMsg.includes("could not start audio source")) {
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

  // New Chat
  const handleNewChat = useCallback(() => {
    const newId = `session-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
    localUnsavedSessionRef.current = newId;
    setSessionId(newId);
    localStorage.setItem(sessionStorageKey, newId);
    setMessages([]);
    setInputValue("");
    refreshSessions();
  }, [refreshSessions, sessionStorageKey]);

  // Select session
  const handleSelectSession = useCallback((id: string) => {
    localUnsavedSessionRef.current = null;
    setSessionId(id);
    localStorage.setItem(sessionStorageKey, id);
  }, [sessionStorageKey]);

  // Rename session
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

  // Delete session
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

  // Send message
  const handleSendMessage = async (textToSend?: string) => {
    const text = (textToSend || inputValue).trim();
    if (!text || isGenerating) return;

    const currentSid = sessionId || `session-${Date.now()}`;
    localUnsavedSessionRef.current = null;
    if (!sessionId) {
      setSessionId(currentSid);
      localStorage.setItem(sessionStorageKey, currentSid);
    }

    const userMsg: ChatMessage = {
      id: `msg-${Date.now()}`,
      sender: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInputValue("");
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
        throw new Error(`Request failed with status ${res.status}`);
      }

      const contentType = res.headers.get("content-type") || "";
      if (contentType.includes("text/event-stream") && res.body) {
        const assistantId = `msg-${Date.now()}-agent`;
        let streamedContent = "";
        let streamedCitations: CitationItem[] = [];

        // Append placeholder assistant message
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
              } else if (data.type === "error") {
                const errText = data.error || "An error occurred while formulating the answer.";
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
      } else {
        const data = await res.json();
        const assistantMsg: ChatMessage = {
          id: `msg-${Date.now()}-agent`,
          sender: "agent",
          content: data.answer || "No response received.",
          citations: data.citations || [],
          timestamp: new Date().toISOString(),
        };

        setMessages((prev) => [...prev, assistantMsg]);
        refreshSessions();
      }
    } catch (err: any) {
      const errorMsg: ChatMessage = {
        id: `msg-${Date.now()}-err`,
        sender: "agent",
        content: `Error: Unable to process request. Please ensure the backend is available. (${err?.message || "Unknown error"})`,
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setIsGenerating(false);
    }
  };

  // Toggle Voice Call
  const handleToggleVoice = useCallback(() => {
    if (token) {
      isUserDisconnectingRef.current = true;
      disconnect();
      setTimeout(() => {
        isUserDisconnectingRef.current = false;
      }, 500);
    } else {
      if (isVoiceDisabled) {
        setError("Voice calls are currently disabled in Settings (100% Offline Text Mode). You can enable a voice provider in AI Provider & Voice Control Center.");
        return;
      }
      isUserDisconnectingRef.current = false;
      const roomSlug = (sessionId || "default").replace(/[^a-zA-Z0-9_-]/g, "").slice(-16) || "default";
      const uniqueRoomName = `voice-room-${roomSlug}-${Date.now()}`;
      connect(uniqueRoomName, undefined, sessionId);
    }
  }, [token, disconnect, connect, sessionId, isVoiceDisabled, setError]);

  // Click on citation pill [1], [2] inside message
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

  if (authLoading || !isAuthenticated) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-canvas text-content-muted text-xs">
        Verifying workspace session...
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-canvas text-content-primary">
      {/* 1. Left Sidebar */}
      <ClientSidebar
        sessions={sessions}
        activeSessionId={sessionId}
        onSelectSession={handleSelectSession}
        onNewChat={handleNewChat}
        onRenameSession={handleRenameSession}
        onDeleteSession={handleDeleteSession}
        onOpenSourcesDrawer={() => {
          setActiveCitation(null);
          setIsSourcesOpen(true);
        }}
        approvedSourcesCount={approvedSourcesCount}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
      />

      {/* 2. Main Workspace */}
      <main className="flex-1 flex flex-col h-full overflow-hidden relative">
        {/* Workspace Top Bar */}
        <header className="h-14 px-5 border-b border-border bg-surface/80 backdrop-blur-sm flex items-center justify-between shrink-0 z-10">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
              className="p-1.5 rounded-md text-content-muted hover:text-content-primary hover:bg-surface-hover transition-colors"
              title={isSidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-label="Toggle sidebar"
            >
              {isSidebarCollapsed ? (
                <PanelLeftOpen className="w-4 h-4" />
              ) : (
                <PanelLeftClose className="w-4 h-4" />
              )}
            </button>
            <div className="flex items-center gap-2">
              <span className="font-serif text-sm font-medium text-content-primary">
                Knowledge Assistant
              </span>
              <span className="text-content-muted text-xs">•</span>
              <span className="text-xs text-content-muted truncate max-w-[200px] sm:max-w-xs">
                {sessions.find((s) => s.session_id === sessionId)?.title || "Current Conversation"}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Knowledge Base Sources Pill */}
            <button
              onClick={() => {
                setActiveCitation(null);
                setIsSourcesOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-full bg-surface-subtle hover:bg-surface-hover border border-border text-content-primary transition-colors"
              title="Inspect verified knowledge base"
            >
              <BookOpen className="w-3.5 h-3.5 text-accent" />
              <span>{approvedSourcesCount} Verified Sources</span>
            </button>

            {/* Voice Call Start / Stop Button */}
            <button
              onClick={handleToggleVoice}
              disabled={isConnectingVoice}
              title={
                isVoiceDisabled
                  ? "Voice disabled in Settings (100% Offline Mode)"
                  : token
                  ? "End voice call"
                  : "Start live voice call"
              }
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                token
                  ? "bg-danger/10 hover:bg-danger/20 text-danger-content border border-danger/30"
                  : isVoiceDisabled
                  ? "bg-surface border border-border text-content-muted hover:bg-surface-hover"
                  : "bg-accent text-white hover:bg-accent-hover shadow-sm"
              }`}
            >
              {token ? (
                <>
                  <PhoneOff className="w-3.5 h-3.5" />
                  <span>End Voice</span>
                </>
              ) : isVoiceDisabled ? (
                <>
                  <VolumeX className="w-3.5 h-3.5 text-content-muted" />
                  <span>Voice Disabled</span>
                </>
              ) : (
                <>
                  <PhoneCall className="w-3.5 h-3.5" />
                  <span>{isConnectingVoice ? "Connecting..." : "Voice Call"}</span>
                </>
              )}
            </button>
          </div>
        </header>

        {/* Workspace Body: Conversation Timeline */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-8 py-6 space-y-6">
          <div className="max-w-3xl mx-auto space-y-6">
            {/* Empty State */}
            {messages.length === 0 && (
              <div className="py-12 sm:py-20 text-center space-y-6 animate-in fade-in duration-300">
                <div className="space-y-2 max-w-lg mx-auto">
                  <h1 className="font-serif text-2xl sm:text-3xl text-content-primary tracking-tight">
                    What can I help you find in your organization's knowledge base?
                  </h1>
                  <p className="text-xs sm:text-sm text-content-muted leading-relaxed">
                    Grounded answers backed by verified internal documentation. All responses strictly
                    cite approved materials.
                  </p>
                </div>

                {/* Grounding guarantee badge */}
                <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-success/10 text-success border border-success/20">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Fail-Closed Grounding Active</span>
                </div>

                {/* Starter Prompts */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-left pt-4">
                  {STARTER_PROMPTS.map((p, idx) => (
                    <button
                      key={idx}
                      onClick={() => handleSendMessage(p.query)}
                      className="p-3.5 rounded-xl border border-border bg-surface hover:bg-surface-hover hover:border-accent/40 text-left transition-all group flex flex-col justify-between"
                    >
                      <div className="text-xs font-medium text-content-primary group-hover:text-accent transition-colors">
                        {p.title}
                      </div>
                      <div className="text-[11px] text-content-muted mt-2 line-clamp-2">
                        {p.query}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Message Thread */}
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex gap-3 text-sm ${
                  msg.sender === "user" ? "justify-end" : "justify-start"
                }`}
              >
                {msg.sender === "agent" && (
                  <div className="w-7 h-7 rounded-full bg-surface-subtle border border-border flex items-center justify-center shrink-0 mt-0.5 text-accent">
                    <Bot className="w-4 h-4" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.sender === "user"
                      ? "bg-accent text-white shadow-sm"
                      : "bg-surface border border-border text-content-primary"
                  }`}
                >
                  {msg.sender === "user" ? (
                    <div className="whitespace-pre-wrap">{msg.content}</div>
                  ) : (
                    <div>
                      {!msg.content ? (
                        <div className="flex items-center gap-2 text-xs text-content-muted py-1">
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
                          onCitationClick={(idx) => handleCitationClick(msg.citations, idx)}
                        />
                      )}

                      {/* Cited Sources Summary Pills below message */}
                      {msg.citations && msg.citations.length > 0 && (
                        <div
                          className={`flex items-center gap-1.5 flex-wrap ${
                            msg.content
                              ? "mt-3 pt-3 border-t border-border"
                              : "mt-2 pt-2 border-t border-border/40"
                          }`}
                        >
                          <span className="text-[11px] font-medium text-content-muted flex items-center gap-1">
                            <BookOpen className="w-3 h-3 text-accent" />
                            Sources:
                          </span>
                          {msg.citations.map((c, cIdx) => (
                            <button
                              key={cIdx}
                              onClick={() => {
                                setActiveCitation(c);
                                setIsSourcesOpen(true);
                              }}
                              className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-canvas hover:bg-surface-hover border border-border text-content-muted hover:text-content-primary transition-colors truncate max-w-[160px]"
                              title={`Inspect ${c.source_file} (${c.chunk_id})`}
                            >
                              [{cIdx + 1}] {c.source_file}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {msg.sender === "user" && (
                  <div className="w-7 h-7 rounded-full bg-accent/20 border border-accent/40 flex items-center justify-center shrink-0 mt-0.5 text-accent">
                    <User className="w-4 h-4" />
                  </div>
                )}
              </div>
            ))}

            {/* Generating indicator (only shown if no assistant placeholder exists yet) */}
            {isGenerating && (!messages.length || messages[messages.length - 1].sender === "user") && (
              <div className="flex gap-3 text-sm justify-start">
                <div className="w-7 h-7 rounded-full bg-surface-subtle border border-border flex items-center justify-center shrink-0 mt-0.5 text-accent animate-pulse">
                  <Bot className="w-4 h-4" />
                </div>
                <div className="bg-surface border border-border rounded-2xl px-4 py-3 text-xs text-content-muted flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full bg-accent animate-ping" />
                  <span>Searching verified knowledge base & formulating answer...</span>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* LiveKit Voice Stage (docked floating bar when in voice call) */}
        {token && url && (
          <div className="px-4 pb-2 z-20 animate-in fade-in slide-in-from-bottom duration-200">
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
              <VoiceStageBar onDisconnect={disconnect} />
            </LiveKitRoom>
          </div>
        )}

        {/* Workspace Bottom Composer */}
        <div className="p-4 sm:p-5 bg-surface/90 border-t border-border shrink-0 z-10">
          <div className="max-w-3xl mx-auto">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSendMessage();
              }}
              className="relative flex items-center gap-2 rounded-xl border border-border bg-canvas focus-within:ring-1 focus-within:ring-accent focus-within:border-accent p-1.5 transition-all shadow-subtle"
            >
              <textarea
                ref={textareaRef}
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSendMessage();
                  }
                }}
                rows={1}
                placeholder="Ask anything about verified policies, SLAs, or documentation..."
                className="flex-1 bg-transparent border-0 px-3 py-1.5 text-xs sm:text-sm text-content-primary placeholder:text-content-muted focus:outline-none resize-none max-h-32"
              />

              <button
                type="submit"
                disabled={!inputValue.trim() || isGenerating}
                className="p-2 rounded-lg bg-accent text-white hover:bg-accent-hover disabled:opacity-40 disabled:hover:bg-accent transition-colors"
                title="Send query"
                aria-label="Send query"
              >
                <ArrowUp className="w-4 h-4" />
              </button>
            </form>

            <div className="text-[11px] text-content-muted text-center mt-2 flex items-center justify-center gap-1.5">
              <span>Answers are strictly grounded in verified knowledge base documents.</span>
            </div>
          </div>
        </div>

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
      </main>
    </div>
  );
}
