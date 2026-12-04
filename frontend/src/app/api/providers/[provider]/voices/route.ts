import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(
  request: NextRequest,
  { params }: { params: { provider: string } }
) {
  try {
    const search = request.nextUrl.search || "";
    const provider = params.provider;
    const targetUrl = `${BACKEND_URL}/api/providers/${provider}/voices${search}`;
    const response = await fetch(
      targetUrl,
      {
        cache: "no-store",
        headers: {
          ...(request.headers.get("x-api-key")
            ? { "x-api-key": request.headers.get("x-api-key")! }
            : {}),
        },
      }
    );
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch (error: any) {
    console.error("Provider voices GET proxy error:", error);
    return NextResponse.json(
      { error: error.message || "Failed to fetch voices from backend" },
      { status: 500 }
    );
  }
}
