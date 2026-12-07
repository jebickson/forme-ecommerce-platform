import type { Metadata } from "next";
import Link from "next/link";

import { AuthShell } from "@/components/auth-shell";
import { ResetPasswordForm } from "@/components/password-recovery";

export const metadata: Metadata = {
  title: "Reset password",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function Page() {
  return (
    <AuthShell
      eyebrow="Account recovery"
      title="Choose a new password"
      description="Set a new password for your JebicksonShop account."
      footer={<Link className="font-semibold text-foreground hover:text-primary" href="/login">Back to sign in</Link>}
    >
      <ResetPasswordForm />
    </AuthShell>
  );
}
