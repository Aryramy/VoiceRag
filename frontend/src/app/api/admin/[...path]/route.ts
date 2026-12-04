import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

async function proxyAdmin(
  request: NextRequest,
  { params }: { params: { path?: string[] } }
) {
  const subPath = params.path ? params.path.join("/") : "";
  const search = request.nextUrl.search || "";
  const targetUrl = `${BACKEND_URL}/api/admin/${subPath}${search}`;

  try {
    const headers: Record<string, string> = {};
    const cookie = request.headers.get("cookie");
    if (cookie) headers["cookie"] = cookie;
    const auth = request.headers.get("authorization");
    if (auth) headers["authorization"] = auth;
    const contentType = request.headers.get("content-type");
    if (contentType) headers["content-type"] = contentType;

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
    console.error("Admin proxy error for", targetUrl, ":", err);
    return NextResponse.json(
      { error: err.message || "Failed to proxy request to admin API" },
      { status: 500 }
    );
  }
}

export const GET = proxyAdmin;
export const POST = proxyAdmin;
export const PUT = proxyAdmin;
export const PATCH = proxyAdmin;
export const DELETE = proxyAdmin;
