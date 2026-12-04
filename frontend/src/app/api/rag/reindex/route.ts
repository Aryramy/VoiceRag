import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    const response = await fetch(`${BACKEND_URL}/api/rag/reindex`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("RAG reindex POST proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to trigger re-index" },
      { status: 500 }
    );
  }
}
