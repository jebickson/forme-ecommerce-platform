"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

type CreditNote = { id: string; credit_note_number: string; invoice_number: string; amount: string; status: string };

export function CreditNoteLinks({ orderId }: { orderId: string }) {
  const query = useQuery({
    queryKey: ["credit-notes", orderId],
    queryFn: () => apiFetch<CreditNote[]>(`/api/orders/${encodeURIComponent(orderId)}/credit-notes`),
    refetchInterval: (state) => state.state.data?.some((item) => item.status === "pending") ? 5000 : false,
    retry: false,
  });
  if (!query.data?.length) return null;
  return <div className="flex flex-wrap items-center gap-2">
    {query.data.map((note) => note.status === "generated" ? <Button key={note.id} className="rounded-full" nativeButton={false}
      render={<a href={`/api/orders/${encodeURIComponent(orderId)}/credit-notes/${note.id}/download`} download={`${note.credit_note_number}.pdf`} />}
      size="sm" variant="outline"><Download aria-hidden="true" /> Credit note</Button> : <span className="text-xs text-muted-foreground" key={note.id}>Credit note preparing…</span>)}
  </div>;
}
