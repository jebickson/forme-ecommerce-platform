import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { AdminShell } from "@/components/admin-shell";
import { Button } from "@/components/ui/button";
import { authorizeAdmin } from "@/lib/server/auth";

async function AuthorizedAdminPage({
  children,
}: {
  children: ReactNode;
}) {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) {
    const unauthenticated = authorization.response.status === 401;
    return (
      <div className="page-container max-w-3xl py-16">
        <p className="eyebrow mb-3">JebicksonShop administration</p>
        <h1 className="font-heading text-4xl tracking-tight">
          {unauthenticated ? "Sign in to continue" : "Admin access only"}
        </h1>
        <p className="mt-3 max-w-xl text-sm leading-6 text-muted-foreground">
          {authorization.response.status === 503
            ? "Admin access could not be verified because the account service is unavailable."
            : unauthenticated
              ? "Sign in with an administrator account to open this workspace."
              : "This account is not authorized to use the administration workspace."}
        </p>
        <Button
          className="mt-6 rounded-full"
          nativeButton={false}
          render={<Link href={unauthenticated ? "/admin/login" : "/"} />}
        >
          {unauthenticated ? "Sign in" : "Return to storefront"}
        </Button>
      </div>
    );
  }

  return <AdminShell admin={authorization.user}>{children}</AdminShell>;
}

export function AdminPage({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={
      <div className="page-container max-w-3xl py-16" role="status">
        <p className="eyebrow mb-3">JebicksonShop administration</p>
        <p className="text-sm text-muted-foreground">Checking admin access...</p>
      </div>
    }>
      <AuthorizedAdminPage>{children}</AuthorizedAdminPage>
    </Suspense>
  );
}
