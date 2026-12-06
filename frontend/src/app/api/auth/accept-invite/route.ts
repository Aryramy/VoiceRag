import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  return proxyToBackend(request, "/api/auth/accept-invite", { errorStatus: 500 });
}
