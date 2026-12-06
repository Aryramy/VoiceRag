import { NextRequest, NextResponse } from "next/server";

export const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

const FORWARDED_HEADERS = [
  "cookie",
  "authorization",
  "x-csrf-token",
  "origin",
  "referer",
  "x-request-id",
  "x-invite-token",
  "x-api-key",
  "accept",
  "content-type",
] as const;

export interface BffProxyOptions {
  streamSse?: boolean;
  errorStatus?: number;
  errorPayload?: Record<string, unknown>;
}

function appendSetCookies(source: Headers, target: Headers): void {
  const anyHeaders = source as Headers & { getSetCookie?: () => string[] };
  if (typeof anyHeaders.getSetCookie === "function") {
    const cookies = anyHeaders.getSetCookie();
    for (const cookieStr of cookies) {
      if (cookieStr) {
        target.append("set-cookie", cookieStr);
      }
    }
    return;
  }
  const single = source.get("set-cookie");
  if (single) {
    target.append("set-cookie", single);
  }
}

export async function proxyToBackend(
  request: NextRequest,
  backendPath: string,
  options: BffProxyOptions = {}
): Promise<Response> {
  const normalizedPath = backendPath.startsWith("/") ? backendPath : `/${backendPath}`;
  const targetUrl = `${BACKEND_URL}${normalizedPath}`;

  try {
    const headers = new Headers();
    for (const headerName of FORWARDED_HEADERS) {
      const value = request.headers.get(headerName);
      if (value) {
        headers.set(headerName, value);
      }
    }

    let body: BodyInit | undefined = undefined;
    if (request.method !== "GET" && request.method !== "HEAD") {
      const rawBuf = await request.arrayBuffer();
      if (rawBuf.byteLength > 0) {
        body = rawBuf;
      }
    }

    return await forwardPreparedRequest(targetUrl, request.method, headers, body, options);
  } catch (err: any) {
    console.error("BFF proxy error for", targetUrl, ":", err);
    return NextResponse.json(
      options.errorPayload || {
        error: err?.message || "Failed to reach backend service",
      },
      { status: options.errorStatus ?? 502 }
    );
  }
}

export async function proxyJsonToBackend(
  request: NextRequest,
  backendPath: string,
  payload: unknown,
  options: BffProxyOptions = {}
): Promise<Response> {
  const normalizedPath = backendPath.startsWith("/") ? backendPath : `/${backendPath}`;
  const targetUrl = `${BACKEND_URL}${normalizedPath}`;
  try {
    const headers = new Headers();
    for (const headerName of FORWARDED_HEADERS) {
      const value = request.headers.get(headerName);
      if (value) {
        headers.set(headerName, value);
      }
    }
    headers.set("content-type", "application/json");
    return await forwardPreparedRequest(
      targetUrl,
      request.method,
      headers,
      JSON.stringify(payload),
      options
    );
  } catch (err: any) {
    console.error("BFF JSON proxy error for", targetUrl, ":", err);
    return NextResponse.json(
      options.errorPayload || {
        error: err?.message || "Failed to reach backend service",
      },
      { status: options.errorStatus ?? 502 }
    );
  }
}

async function forwardPreparedRequest(
  targetUrl: string,
  method: string,
  headers: Headers,
  body: BodyInit | undefined,
  options: BffProxyOptions
): Promise<Response> {
  const upstream = await fetch(targetUrl, {
    method,
    headers,
    body,
    cache: "no-store",
  });

  const respContentType = upstream.headers.get("content-type") || "";
  if (options.streamSse || respContentType.includes("text/event-stream")) {
    const sseHeaders = new Headers({
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
    });
    appendSetCookies(upstream.headers, sseHeaders);
    return new Response(upstream.body, {
      status: upstream.status,
      headers: sseHeaders,
    });
  }

  const text = await upstream.text();
  let nextResponse: NextResponse;
  if (!text) {
    nextResponse = new NextResponse(null, { status: upstream.status });
  } else {
    try {
      const parsed = JSON.parse(text);
      nextResponse = NextResponse.json(parsed, { status: upstream.status });
    } catch {
      const responseHeaders: Record<string, string> = {};
      if (respContentType) {
        responseHeaders["Content-Type"] = respContentType;
      }
      const contentDisposition = upstream.headers.get("content-disposition");
      if (contentDisposition) {
        responseHeaders["Content-Disposition"] = contentDisposition;
      }
      nextResponse = new NextResponse(text, {
        status: upstream.status,
        headers: Object.keys(responseHeaders).length > 0 ? responseHeaders : undefined,
      });
    }
  }

  appendSetCookies(upstream.headers, nextResponse.headers);
  return nextResponse;
}
