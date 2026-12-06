import { NextRequest, NextResponse } from "next/server";
import { proxyJsonToBackend, proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    const { session_id, message, stream } = body || {};
    if (!session_id || !message) {
      return NextResponse.json(
        { error: "session_id and message are required" },
        { status: 400 }
      );
    }

    if (stream) {
      return proxyJsonToBackend(
        request,
        "/api/chat/stream",
        { session_id, message, stream: true },
        { streamSse: true, errorStatus: 500 }
      );
    }

    return proxyJsonToBackend(
      request,
      "/api/chat",
      { session_id, message },
      { errorStatus: 500 }
    );
  } catch (error: any) {
    return NextResponse.json(
      { error: error?.message || "Failed to parse chat request" },
      { status: 400 }
    );
  }
}

export async function GET(request: NextRequest) {
  const sessionId = request.nextUrl.searchParams.get("session_id");
  const endpoint = sessionId
    ? `/api/chat/history/${encodeURIComponent(sessionId)}`
    : "/api/sessions";
  return proxyToBackend(request, endpoint, { errorStatus: 500 });
}
