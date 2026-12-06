import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  return proxyToBackend(request, "/api/providers/test", {
    errorStatus: 500,
    errorPayload: { success: false, latency_ms: 0, message: "Test failed" },
  });
}
