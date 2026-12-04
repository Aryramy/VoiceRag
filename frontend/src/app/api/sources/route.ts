import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET() {
  try {
    const response = await fetch(`${BACKEND_URL}/api/sources`, {
      cache: "no-store",
    });
    const data = await response.json().catch(() => ({ sources: [] }));
    return NextResponse.json(data, { status: response.status });
  } catch (err: any) {
    console.error("Sources proxy error:", err);
    return NextResponse.json(
      { error: err.message || "Failed to load sources" },
      { status: 500 }
    );
  }
}
