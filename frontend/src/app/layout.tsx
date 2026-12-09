import type { Metadata } from "next";
import type { ReactNode } from "react";
import { headers } from "next/headers";
import { connection } from "next/server";

import { Providers } from "@/components/providers";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { SupportLauncher } from "@/components/support-workspace";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "JebicksonShop — considered essentials for everyday living",
    template: "%s — JebicksonShop",
  },
  description:
    "Shop thoughtful objects, homewares and everyday essentials at JebicksonShop.",
  openGraph: {
    type: "website",
    siteName: "JebicksonShop",
    title: "JebicksonShop",
    description: "Considered homewares and essentials for everyday living.",
  },
  applicationName: "JebicksonShop",
};

export default async function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  let nonce: string | undefined;
  if (process.env.STRICT_CSP === "1") {
    await connection();
    nonce = (await headers()).get("x-csp-nonce") ?? undefined;
  }
  return (
    <html lang="en" data-scroll-behavior="smooth" suppressHydrationWarning>
      <body className="min-h-screen bg-background font-sans text-foreground antialiased">
        <Providers nonce={nonce}>
          <SiteHeader />
          <main className="flex-1">{children}</main>
          <SiteFooter />
          <SupportLauncher />
        </Providers>
      </body>
    </html>
  );
}
