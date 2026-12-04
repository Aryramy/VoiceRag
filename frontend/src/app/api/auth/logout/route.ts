import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(request: NextRequest) {
  try {
    const response = await fetch(`${BACKEND_URL}/api/auth/logout`, {
      method: "POST",
      headers: {
        cookie: request.headers.get("cookie") || "",
      },
    });

    const data = await response.json().catch(() => ({}));
    const nextResponse = NextResponse.json(data, { status: response.status });

    const setCookie = response.headers.get("set-cookie");
    if (setCookie) {
      nextResponse.headers.set("set-cookie", setCookie);
    }

    return nextResponse;
  } catch (error: any) {
    console.error("Auth logout proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to reach backend auth" },
      { status: 500 }
    );
  }
}
