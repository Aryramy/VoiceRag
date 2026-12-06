"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { AdminSidebar } from "@/components/admin/AdminSidebar";
import { AdminGuard } from "@/components/admin/AdminGuard";

export default function AdminRootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  if (pathname === "/admin/login") {
    return <>{children}</>;
  }

  return (
    <AdminGuard>
      <div className="flex h-screen w-screen overflow-hidden bg-canvas text-content-primary">
        <AdminSidebar />
        <main className="flex-1 flex flex-col h-full overflow-y-auto bg-canvas">
          {children}
        </main>
      </div>
    </AdminGuard>
  );
}
