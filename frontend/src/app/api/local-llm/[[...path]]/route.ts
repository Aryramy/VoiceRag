import { NextRequest } from "next/server";
import { BACKEND_URL, proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

async function proxyLocalLlm(
  request: NextRequest,
  { params }: { params: { path?: string[] } }
) {
  const subPath = params?.path && params.path.length > 0 ? params.path.join("/") : "";
  const search = request.nextUrl.search || "";
  const target = `/api/local-llm${subPath ? `/${subPath}` : ""}${search}`;
  return proxyToBackend(request, target, {
    errorStatus: 502,
    errorPayload: {
      error: "Failed to reach backend Local LLM service",
      online: false,
      error_detail: `Next.js proxy could not connect to backend at ${BACKEND_URL}`,
    },
  });
}

export const GET = proxyLocalLlm;
export const POST = proxyLocalLlm;
export const PUT = proxyLocalLlm;
export const DELETE = proxyLocalLlm;
