import type { Metadata } from "next";
import type { ReactNode } from "react";
import { headers } from "next/headers";
import { connection } from "next/server";

import { Providers } from "@/components/providers";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { SupportLauncher } from "@/components/support-launcher";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "JebicksonShop | Furniture, home & everyday essentials",
    template: "%s — JebicksonShop",
  },
  description:
    "Shop furniture, home décor, lighting, kitchenware and everyday essentials at JebicksonShop.",
  openGraph: {
    type: "website",
    siteName: "JebicksonShop",
    title: "JebicksonShop",
    description: "Shop furniture, home décor and everyday essentials.",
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
      <body className="flex min-h-screen flex-col bg-background font-sans text-foreground antialiased">
        <Providers nonce={nonce}>
          <a className="market-skip" href="#main-content">Skip to content</a>
          <SiteHeader />
          <main id="main-content" className="min-w-0 flex-1">{children}</main>
          <SiteFooter />
          <SupportLauncher />
        </Providers>
      </body>
    </html>
  );
}
