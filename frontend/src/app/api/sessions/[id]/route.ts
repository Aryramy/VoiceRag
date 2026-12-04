import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND_URL = process.env.FASTAPI_BACKEND_URL || "http://127.0.0.1:8000";

export async function PATCH(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  try {
    const body = await request.json();
    const response = await fetch(`${BACKEND_URL}/api/sessions/${params.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    return NextResponse.json(data, { status: response.status });
  } catch (err: any) {
    console.error("Session rename proxy error:", err);
    return NextResponse.json(
      { error: err.message || "Failed to rename session" },
      { status: 500 }
    );
  }
}

export async function DELETE(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  try {
    const response = await fetch(`${BACKEND_URL}/api/sessions/${params.id}`, {
      method: "DELETE",
    });
    const data = await response.json().catch(() => ({}));
    return NextResponse.json(data, { status: response.status });
  } catch (err: any) {
    console.error("Session delete proxy error:", err);
    return NextResponse.json(
      { error: err.message || "Failed to delete session" },
      { status: 500 }
    );
  }
}
