export function getCsrfTokenFromCookie(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie
    .split(";")
    .map((c) => c.trim())
    .find((c) => c.startsWith("voicerag_csrf="));
  if (!match) return "";
  try {
    return decodeURIComponent(match.slice("voicerag_csrf=".length));
  } catch {
    return match.slice("voicerag_csrf=".length);
  }
}

export function sanitizeReturnUrl(raw: string | null | undefined, fallback = "/"): string {
  if (!raw) return fallback;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return fallback;
  if (trimmed.startsWith("/login") || trimmed.startsWith("/admin/login")) return fallback;
  return trimmed;
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export async function authFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (MUTATING_METHODS.has(method) && !headers.has("X-CSRF-Token")) {
    const csrf = getCsrfTokenFromCookie();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(input, {
    ...init,
    headers,
    credentials: init.credentials ?? "include",
  });

  if (response.status === 401 && typeof window !== "undefined") {
    const urlStr = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const isAuthProbe =
      urlStr.includes("/api/auth/login") ||
      urlStr.includes("/api/auth/accept-invite") ||
      urlStr.includes("/api/auth/invite-status") ||
      urlStr.includes("/api/auth/me");
    if (!isAuthProbe) {
      window.dispatchEvent(new CustomEvent("voicerag:unauthorized"));
    }
  }

  return response;
}
