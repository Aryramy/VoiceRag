import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const sessionId = searchParams.get("session_id");
  const limit = searchParams.get("limit") || "50";
  const offset = searchParams.get("offset") || "0";

  const endpoint = sessionId
    ? `/api/analytics/conversations/${encodeURIComponent(sessionId)}`
    : `/api/analytics/conversations?limit=${encodeURIComponent(limit)}&offset=${encodeURIComponent(offset)}`;

  return proxyToBackend(request, endpoint, { errorStatus: 500 });
}
