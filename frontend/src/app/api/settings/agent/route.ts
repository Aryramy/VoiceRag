import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  return proxyToBackend(request, "/api/settings/agent", { errorStatus: 500 });
}

export async function POST(request: NextRequest) {
  return proxyToBackend(request, "/api/settings/agent", { errorStatus: 500 });
}
