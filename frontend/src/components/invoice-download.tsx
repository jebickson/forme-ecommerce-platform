"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

export function InvoiceDownload({ orderId, enabled }: { orderId: string; enabled: boolean }) {
  const invoice = useQuery({
    queryKey: ["invoice", orderId],
    queryFn: () => apiFetch<{ status: "pending" | "generated" | "failed"; invoice_number: string | null }>(`/api/orders/${encodeURIComponent(orderId)}/invoice`),
    enabled,
    retry: false,
    refetchInterval: (query) => query.state.data?.status === "pending" ? 3000 : false,
  });
  if (!enabled || invoice.data?.status !== "generated" || !invoice.data.invoice_number) return null;
  return <Button className="rounded-full" nativeButton={false}
    render={<a href={`/api/orders/${encodeURIComponent(orderId)}/invoice/download`} download={`${invoice.data.invoice_number}.pdf`} />}
    size="sm" variant="outline"><Download aria-hidden="true" /> Invoice</Button>;
}
