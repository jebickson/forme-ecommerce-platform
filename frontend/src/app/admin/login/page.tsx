import type { Metadata } from "next";
import Link from "next/link";

import { AuthShell } from "@/components/auth-shell";
import { LoginForm } from "@/components/login-form";

export const metadata: Metadata = { title: "Admin sign-in" };

export default function AdminLoginPage() {
  return (
    <AuthShell
      admin
      description="Use your authorized JebicksonShop account to open the administration dashboard."
      eyebrow="JebicksonShop administration"
      title="Admin sign-in"
      footer={
        <Link className="font-semibold text-foreground hover:text-primary" href="/">
          Return to storefront
        </Link>
      }
    >
      <LoginForm admin />
    </AuthShell>
  );
}
