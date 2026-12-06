import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/bffProxy";

export const dynamic = "force-dynamic";

async function handleAdminProxy(
  request: NextRequest,
  { params }: { params: { path?: string[] } }
) {
  const subPath = params.path ? params.path.join("/") : "";
  const search = request.nextUrl.search || "";
  return proxyToBackend(request, `/api/admin/${subPath}${search}`, { errorStatus: 500 });
}

export const GET = handleAdminProxy;
export const POST = handleAdminProxy;
export const PUT = handleAdminProxy;
export const PATCH = handleAdminProxy;
export const DELETE = handleAdminProxy;
