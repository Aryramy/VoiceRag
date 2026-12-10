import { NextRequest, NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

const ASSET_FILENAME_RE = /^(logo_light|logo_dark|logo_mark|favicon)_[a-f0-9]{12}\.(png|jpg|webp|ico)$/;

export async function GET(
  request: NextRequest,
  { params }: { params: { filename?: string } }
) {
  const filename = (params?.filename || "").trim();
  if (!ASSET_FILENAME_RE.test(filename)) {
    return NextResponse.json({ error: "Invalid branding asset filename" }, { status: 400 });
  }

  try {
    const reqHeaders = new Headers();
    const ifNoneMatch = request.headers.get("if-none-match");
    if (ifNoneMatch) {
      reqHeaders.set("if-none-match", ifNoneMatch);
    }

    const search = request.nextUrl.search || "";
    const upstream = await fetch(
      `${BACKEND_URL}/api/branding/assets/${encodeURIComponent(filename)}${search}`,
      {
        method: "GET",
        headers: reqHeaders,
        cache: "no-store",
      }
    );

    const respHeaders = new Headers();
    respHeaders.set("X-Content-Type-Options", "nosniff");
    respHeaders.set(
      "Cache-Control",
      upstream.headers.get("cache-control") || "public, max-age=31536000, immutable"
    );
    const contentType = upstream.headers.get("content-type");
    if (contentType) {
      respHeaders.set("Content-Type", contentType);
    }
    const etag = upstream.headers.get("etag");
    if (etag) {
      respHeaders.set("ETag", etag);
    }

    if (upstream.status === 304) {
      return new NextResponse(null, { status: 304, headers: respHeaders });
    }

    const rawBuf = await upstream.arrayBuffer();
    return new NextResponse(rawBuf, {
      status: upstream.status,
      headers: respHeaders,
    });
  } catch (err: any) {
    return NextResponse.json(
      { error: err?.message || "Failed to fetch branding asset" },
      { status: 502 }
    );
  }
}
