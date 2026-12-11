"use client";

import { useQuery } from "@tanstack/react-query";
import { Headset } from "lucide-react";
import Link from "next/link";

import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";

export function SupportLauncher() {
  const user = useQuery(useCurrentUserQueryOptions());
  const tickets = useQuery({
    queryKey: ["support-tickets", "launcher", user.data?.id],
    queryFn: () => apiFetch<{ items: { unread_count: number }[] }>("/api/support/tickets?limit=50"),
    enabled: Boolean(user.data),
    staleTime: 60_000,
  });
  if (!user.data) return null;
  const unread = tickets.data?.items.reduce((total, ticket) => total + ticket.unread_count, 0) ?? 0;
  return <Link href="/support" prefetch={false} aria-label={"Customer support" + (unread ? ", " + unread + " unread" : "")} className="market-help fixed bottom-5 right-4 z-40 flex h-11 items-center gap-2 rounded-full bg-primary px-3.5 text-sm font-medium text-primary-foreground shadow-lg transition hover:-translate-y-0.5 focus-visible:ring-4 focus-visible:ring-primary/30"><Headset className="size-4" /> Help{unread > 0 && <span className="flex size-5 items-center justify-center rounded-full bg-background text-[10px] text-foreground">{unread > 9 ? "9+" : unread}</span>}</Link>;
}
