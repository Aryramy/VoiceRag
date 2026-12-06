import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

export function middleware(_request: NextRequest) {
  // Authentication and role gating are enforced client-side by <AuthProvider> / <AdminGuard>
  // (preserving the browser's exact origin without 127.0.0.1 <-> localhost redirect drift)
  // and server-side on every FastAPI route via HttpOnly JWT + CSRF checks.
  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/login", "/accept-invite", "/admin/:path*", "/settings/:path*", "/analytics/:path*"],
};
