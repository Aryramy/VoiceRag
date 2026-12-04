import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET() {
  try {
    const response = await fetch(`${BACKEND_URL}/api/analytics/breakdown`, {
      cache: "no-store",
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("Analytics breakdown proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to proxy analytics breakdown request" },
      { status: 500 }
    );
  }
}

