import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

export async function PATCH(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  return proxyToBackend(request, `/api/sessions/${encodeURIComponent(params.id)}`, { errorStatus: 500 });
}

export async function DELETE(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  return proxyToBackend(request, `/api/sessions/${encodeURIComponent(params.id)}`, { errorStatus: 500 });
}
