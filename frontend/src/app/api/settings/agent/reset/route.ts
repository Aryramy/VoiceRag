import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function POST() {
  try {
    const response = await fetch(`${BACKEND_URL}/api/settings/agent/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("Agent Settings Reset POST proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to reset agent settings on backend" },
      { status: 500 }
    );
  }
}
