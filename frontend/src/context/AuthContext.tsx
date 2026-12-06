"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { authFetch, getCsrfTokenFromCookie } from "@/lib/apiClient";

export type UserRole = "admin" | "user";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  capabilities: string[];
}

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isAdmin: boolean;
  refreshAuth: () => Promise<AuthUser | null>;
  setAuthenticatedUser: (user: AuthUser | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const PUBLIC_PATHS = ["/login", "/accept-invite", "/admin/login"];

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const pathname = usePathname();
  const router = useRouter();

  const isPublicPath = PUBLIC_PATHS.some(
    (p) => pathname === p || pathname.startsWith(`${p}/`)
  );

  const refreshAuth = useCallback(async (): Promise<AuthUser | null> => {
    try {
      const res = await fetch("/api/auth/me", {
        credentials: "include",
        cache: "no-store",
      });
      if (!res.ok) {
        setUser(null);
        return null;
      }
      const data = (await res.json()) as AuthUser;
      setUser(data);
      return data;
    } catch {
      setUser(null);
      return null;
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (pathname === "/accept-invite" || pathname.startsWith("/accept-invite/")) {
      setIsLoading(false);
      return;
    }
    if (isPublicPath && !getCsrfTokenFromCookie()) {
      setUser(null);
      setIsLoading(false);
      return;
    }
    void refreshAuth();
  }, [pathname, isPublicPath, refreshAuth]);

  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      if (!isPublicPath) {
        const ret = encodeURIComponent(pathname || "/");
        router.replace(`/login?returnUrl=${ret}`);
      }
    };
    window.addEventListener("voicerag:unauthorized", onUnauthorized);
    return () => window.removeEventListener("voicerag:unauthorized", onUnauthorized);
  }, [isPublicPath, pathname, router]);

  useEffect(() => {
    if (!isLoading && !user && !isPublicPath) {
      const ret = pathname && pathname !== "/" ? `?returnUrl=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login${ret}`);
    }
  }, [isLoading, user, isPublicPath, pathname, router]);

  const logout = useCallback(async () => {
    try {
      await authFetch("/api/auth/logout", { method: "POST" });
    } catch {
      // Ignore network errors on sign-out and clear local auth state regardless
    } finally {
      setUser(null);
      router.replace("/login");
      router.refresh();
    }
  }, [router]);

  const value: AuthContextValue = {
    user,
    isLoading,
    isAuthenticated: Boolean(user),
    isAdmin: user?.role === "admin",
    refreshAuth,
    setAuthenticatedUser: setUser,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }
  return ctx;
}
