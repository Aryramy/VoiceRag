import { NextRequest, NextResponse } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  return proxyToBackend(request, "/api/upload", { errorStatus: 500 });
}

export async function GET(request: NextRequest) {
  return proxyToBackend(request, "/api/documents", { errorStatus: 500 });
}

export async function DELETE(request: NextRequest) {
  const { searchParams } = new URL(request.url);
  const filename = searchParams.get("filename");
  if (!filename) {
    return NextResponse.json({ error: "No filename provided" }, { status: 400 });
  }
  return proxyToBackend(
    request,
    `/api/documents/${encodeURIComponent(filename)}`,
    { errorStatus: 500 }
  );
}
