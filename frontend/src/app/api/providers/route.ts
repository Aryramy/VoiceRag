import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  try {
    const search = request.nextUrl.search;
    const response = await fetch(`${BACKEND_URL}/api/providers${search}`, {
      cache: "no-store",
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("Providers GET proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to fetch providers from backend" },
      { status: 500 }
    );
  }
}
