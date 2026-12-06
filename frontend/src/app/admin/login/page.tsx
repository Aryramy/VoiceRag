"use client";

import React, { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { sanitizeReturnUrl } from "@/lib/apiClient";

function RedirectHandler() {
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    const ret = sanitizeReturnUrl(searchParams.get("returnUrl"), "/admin");
    router.replace(`/login?returnUrl=${encodeURIComponent(ret)}`);
  }, [router, searchParams]);

  return null;
}

export default function LegacyAdminLoginRedirect() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-canvas text-content-muted text-xs">
      <Suspense fallback={null}>
        <RedirectHandler />
      </Suspense>
      Redirecting to sign-in...
    </div>
  );
}
