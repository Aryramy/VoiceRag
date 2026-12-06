import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const search = request.nextUrl.search || "";
  return proxyToBackend(request, `/api/token${search}`, { errorStatus: 500 });
}

export async function POST(request: NextRequest) {
  const search = request.nextUrl.search || "";
  return proxyToBackend(request, `/api/token${search}`, { errorStatus: 500 });
}
