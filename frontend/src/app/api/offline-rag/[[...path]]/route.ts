import { NextRequest } from "next/server";
import { BACKEND_URL, proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

async function proxyOfflineRag(
  request: NextRequest,
  { params }: { params: { path?: string[] } }
) {
  const subPath = params?.path && params.path.length > 0 ? params.path.join("/") : "";
  const search = request.nextUrl.search || "";
  const target = `/api/offline-rag${subPath ? `/${subPath}` : ""}${search}`;
  return proxyToBackend(request, target, {
    errorStatus: 502,
    errorPayload: {
      error: "Failed to reach backend Offline RAG service",
      error_detail: `Next.js proxy could not connect to backend at ${BACKEND_URL}`,
    },
  });
}

export const GET = proxyOfflineRag;
export const POST = proxyOfflineRag;
export const PUT = proxyOfflineRag;
export const DELETE = proxyOfflineRag;
