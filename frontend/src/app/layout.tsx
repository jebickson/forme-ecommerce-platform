import type { Metadata } from "next";
import type { ReactNode } from "react";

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

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en" data-scroll-behavior="smooth" suppressHydrationWarning>
      <body className="min-h-screen bg-background font-sans text-foreground antialiased">
        <Providers>
          <SiteHeader />
          <main className="flex-1">{children}</main>
          <SiteFooter />
          <SupportLauncher />
        </Providers>
      </body>
    </html>
  );
}
