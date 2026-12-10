import { NextRequest, NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  try {
    const reqHeaders = new Headers();
    const ifNoneMatch = request.headers.get("if-none-match");
    if (ifNoneMatch) {
      reqHeaders.set("if-none-match", ifNoneMatch);
    }

    const upstream = await fetch(`${BACKEND_URL}/api/branding`, {
      method: "GET",
      headers: reqHeaders,
      cache: "no-store",
    });

    const respHeaders = new Headers();
    respHeaders.set("Cache-Control", upstream.headers.get("cache-control") || "no-cache");
    const etag = upstream.headers.get("etag");
    if (etag) {
      respHeaders.set("ETag", etag);
    }

    if (upstream.status === 304) {
      return new NextResponse(null, { status: 304, headers: respHeaders });
    }

    const data = await upstream.json().catch(() => null);
    if (!data) {
      return NextResponse.json({ error: "Invalid branding payload" }, { status: 502 });
    }
    return NextResponse.json(data, { status: upstream.status, headers: respHeaders });
  } catch (err: any) {
    return NextResponse.json(
      { error: err?.message || "Failed to fetch branding" },
      { status: 502 }
    );
  }
}
