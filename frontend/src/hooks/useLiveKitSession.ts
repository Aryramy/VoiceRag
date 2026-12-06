"use client";

import { useState, useCallback } from "react";
import { authFetch } from "@/lib/apiClient";

export interface SessionState {
  token: string | null;
  url: string | null;
  isLoading: boolean;
  error: string | null;
}

export function useLiveKitSession() {
  const [session, setSession] = useState<SessionState>({
    token: null,
    url: null,
    isLoading: false,
    error: null,
  });

  const connect = useCallback(
    async (
      roomName?: string,
      username?: string,
      sessionId?: string
    ) => {
      setSession((prev) => ({ ...prev, isLoading: true, error: null }));
      try {
        const uname = username || `user-${Math.floor(Math.random() * 10000)}`;
        const resolvedRoom = roomName || `voice-room-${(sessionId || "default").replace(/[^a-zA-Z0-9_-]/g, "").slice(-16)}-${Date.now()}`;
        const params = new URLSearchParams({
          room: resolvedRoom,
          username: uname,
        });
        if (sessionId) {
          params.append("session_id", sessionId);
        }
        const res = await authFetch(`/api/token?${params.toString()}`);
        
        if (!res.ok) {
          const errorData = await res.json().catch(() => ({}));
          throw new Error(errorData.detail || errorData.error || `Failed to fetch join token (${res.status})`);
        }

        const data = await res.json();
        setSession({
          token: data.token,
          url: data.url,
          isLoading: false,
          error: null,
        });
      } catch (err: any) {
        setSession({
          token: null,
          url: null,
          isLoading: false,
          error: err.message || "Failed to establish voice session",
        });
      }
    },
    []
  );

  const disconnect = useCallback((reason?: string) => {
    setSession((prev) => ({
      token: null,
      url: null,
      isLoading: false,
      error: reason || prev.error || null,
    }));
  }, []);

  const setError = useCallback((errMsg: string) => {
    setSession((prev) => ({
      ...prev,
      token: null,
      url: null,
      isLoading: false,
      error: errMsg,
    }));
  }, []);

  return {
    ...session,
    connect,
    disconnect,
    setError,
  };
}

