import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

async function proxyLocalLlm(
  request: NextRequest,
  { params }: { params: { path?: string[] } }
) {
  const subPath = params?.path && params.path.length > 0 ? params.path.join("/") : "";
  const search = request.nextUrl.search || "";
  const targetUrl = `${BACKEND_URL}/api/local-llm${subPath ? `/${subPath}` : ""}${search}`;

  try {
    const headers: Record<string, string> = {};
    const cookie = request.headers.get("cookie");
    if (cookie) headers["cookie"] = cookie;
    const auth = request.headers.get("authorization");
    if (auth) headers["authorization"] = auth;
    const contentType = request.headers.get("content-type");
    if (contentType) headers["content-type"] = contentType;
    const accept = request.headers.get("accept");
    if (accept) headers["accept"] = accept;
    const xApiKey = request.headers.get("x-api-key");
    if (xApiKey) headers["x-api-key"] = xApiKey;

    let body: any = undefined;
    if (request.method !== "GET" && request.method !== "HEAD") {
      body = await request.text();
    }

    const response = await fetch(targetUrl, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
    });

    const respContentType = response.headers.get("content-type") || "";

    // If streaming SSE
    if (respContentType.includes("text/event-stream")) {
      return new NextResponse(response.body, {
        status: response.status,
        headers: {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-cache, no-transform",
          "Connection": "keep-alive",
        },
      });
    }

    const text = await response.text();
    let data: any;
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }

    const nextResponse =
      typeof data === "object" && data !== null
        ? NextResponse.json(data, { status: response.status })
        : new NextResponse(data, { status: response.status });

    const setCookie = response.headers.get("set-cookie");
    if (setCookie) {
      nextResponse.headers.set("set-cookie", setCookie);
    }

    return nextResponse;
  } catch (err: any) {
    console.error("Local LLM proxy error for", targetUrl, ":", err);
    return NextResponse.json(
      {
        error: err.message || "Failed to reach backend Local LLM service",
        online: false,
        error_detail: `Next.js proxy could not connect to backend at ${BACKEND_URL}: ${err.message}`,
      },
      { status: 502 }
    );
  }
}

export const GET = proxyLocalLlm;
export const POST = proxyLocalLlm;
export const PUT = proxyLocalLlm;
export const DELETE = proxyLocalLlm;
