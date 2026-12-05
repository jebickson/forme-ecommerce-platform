"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { AdminProducts } from "@/components/admin-products";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import type { User } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

type AdminSession = Pick<User, "id" | "email" | "first_name" | "last_name">;
type AdminAccess =
  | { access: "admin"; user: AdminSession }
  | { access: "anonymous" | "forbidden" };

export default function AdminProductsPage() {
  const isClient = useIsClient();
  const access = useQuery({
    queryKey: ["admin-session"],
    queryFn: () => apiFetch<AdminAccess>("/api/admin/session"),
    retry: false,
    enabled: isClient,
  });

  if (access.isPending) {
    return (
      <div className="page-container py-12">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-72" />
        <Skeleton className="h-80 rounded-[24px]" />
      </div>
    );
  }

  const session = access.data;
  if (access.isError || !session || session.access !== "admin") {
    const unauthorized = session?.access === "anonymous";
    const forbidden = session?.access === "forbidden";
    return (
      <div className="page-container max-w-3xl py-12">
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href={unauthorized ? "/login" : "/"} />}
            >
              {unauthorized ? "Sign in" : "Back to the store"}
            </Button>
          }
          description={
            forbidden
              ? "Product management is restricted. Add your user UUID to ADMIN_USER_IDS in frontend/.env.local, then restart Next.js. The server verifies this allowlist for every admin request."
              : access.isError
                ? access.error.message
                : "Sign in to continue."
          }
          error={access.isError}
          title={
            unauthorized
              ? "Sign in to continue"
              : forbidden
                ? "Admin access only"
                : "Admin tools unavailable"
          }
        />
      </div>
    );
  }

  return <AdminProducts admin={session.user} />;
}
