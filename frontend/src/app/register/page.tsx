import type { Metadata } from "next";
import Link from "next/link";

import { AuthShell } from "@/components/auth-shell";
import { RegisterForm } from "@/components/register-form";

export const metadata: Metadata = { title: "Create an account" };

export default function RegisterPage() {
  return (
    <AuthShell
      description="A few details, and your own little corner of JebicksonShop is ready."
      eyebrow="Make yourself at home"
      footer={
        <>
          Already have an account?{" "}
          <Link className="font-semibold text-foreground hover:text-primary" href="/login">
            Sign in
          </Link>
        </>
      }
      title="Create your account."
    >
      <RegisterForm />
    </AuthShell>
  );
}
