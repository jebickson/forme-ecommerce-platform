import Link from "next/link";
import { LifeBuoy } from "lucide-react";
import { AdminShell } from "@/components/admin-shell";
import { Button } from "@/components/ui/button";
import { authorizeSupportAgent } from "@/lib/server/auth";
import type { ReactNode } from "react";

export async function SupportAgentPage({ children }: { children: ReactNode }) {
  const authorization = await authorizeSupportAgent();
  if ("response" in authorization) {
    const signIn = authorization.response.status === 401;
    return <div className="page-container max-w-3xl py-16"><p className="eyebrow mb-3">JebicksonShop support</p><h1 className="font-heading text-4xl tracking-tight">{signIn ? "Sign in to continue" : "Support agent access only"}</h1><p className="mt-3 max-w-xl text-sm leading-6 text-muted-foreground">{signIn ? "Sign in with an authorized support account to open the inbox." : "This account is not configured as an administrator or support agent."}</p><Button className="mt-6 rounded-full" nativeButton={false} render={<Link href={signIn ? "/admin/login?next=%2Fadmin%2Fsupport" : "/"} />}>{signIn ? "Sign in" : "Return to storefront"}</Button></div>;
  }
  return <AdminShell admin={authorization.user} supportAgentOnly><div className="mb-6 flex items-center gap-3"><span className="flex size-11 items-center justify-center rounded-2xl bg-accent text-primary"><LifeBuoy className="size-5" /></span><div><p className="eyebrow">Support workspace</p><h1 className="font-heading text-2xl tracking-tight">Customer Support</h1></div></div>{children}</AdminShell>;
}
