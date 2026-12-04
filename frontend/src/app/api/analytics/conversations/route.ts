import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  try {
    const searchParams = request.nextUrl.searchParams;
    const sessionId = searchParams.get("session_id");
    const limit = searchParams.get("limit") || "50";
    const offset = searchParams.get("offset") || "0";

    const endpoint = sessionId
      ? `${BACKEND_URL}/api/analytics/conversations/${encodeURIComponent(sessionId)}`
      : `${BACKEND_URL}/api/analytics/conversations?limit=${limit}&offset=${offset}`;

    const response = await fetch(endpoint, {
      cache: "no-store",
    });

    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("Analytics conversations proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to proxy analytics conversations request" },
      { status: 500 }
    );
  }
}

