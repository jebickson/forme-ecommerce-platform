import type { Metadata } from "next";
import Link from "next/link";

import { AuthShell } from "@/components/auth-shell";
import { LoginForm } from "@/components/login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <AuthShell
      description="Sign in to manage orders, saved addresses and your wishlist."
      eyebrow="Welcome back"
      footer={
        <>
          New to JebicksonShop?{" "}
          <Link className="font-semibold text-foreground hover:text-primary" href="/register">
            Create an account
          </Link>
        </>
      }
      title="Sign in"
    >
      <LoginForm />
    </AuthShell>
  );
}
