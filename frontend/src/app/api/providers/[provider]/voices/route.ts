import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  { params }: { params: { provider: string } }
) {
  const search = request.nextUrl.search || "";
  return proxyToBackend(
    request,
    `/api/providers/${encodeURIComponent(params.provider)}/voices${search}`,
    { errorStatus: 500 }
  );
}
