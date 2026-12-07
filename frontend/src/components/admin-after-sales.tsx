"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { AdminResourceTable, type AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch } from "@/lib/api";
import { caseReason, refundLabels, type AfterSalesCase } from "@/lib/after-sales";
import { formatPrice } from "@/lib/format";

const endpoint = "/api/admin/after-sales";
const actionLabels = {
  approve: "Approve return",
  reject: "Reject return",
  receive: "Confirm receipt and restock",
  receive_without_restock: "Confirm receipt without restocking",
  refund: "Authorize refund",
} as const;
type Action = keyof typeof actionLabels;

function CaseActions({ item }: { item: AfterSalesCase }) {
  const client = useQueryClient();
  const [action, setAction] = useState<Action | null>(null);
  const [note, setNote] = useState("");
  const [amount, setAmount] = useState("");
  const limit = item.refund_limit_paise ?? item.captured_amount_paise ?? 0;
  const mutation = useMutation({
    mutationFn: (values: { action: Action; note: string; amount_paise?: number }) =>
      apiFetch<AfterSalesCase>(`${endpoint}/${item.id}/actions`, {
        method: "POST", body: JSON.stringify(values),
      }),
    onSuccess: async () => {
      setAction(null);
      setNote("");
      await client.invalidateQueries({ queryKey: ["admin-resource", endpoint] });
    },
    onError: (error) => toast.error(error.message),
  });
  const actions: Action[] = [];
  if (item.kind === "return" && item.status === "requested") actions.push("approve", "reject");
  if (item.kind === "return" && item.status === "approved") actions.push("receive", "receive_without_restock");
  if (item.refund_eligible && item.refund_status_available && !item.refund) actions.push("refund");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action || !note.trim() || mutation.isPending) return;
    const paise = action === "refund" ? Math.round(Number(amount) * 100) : undefined;
    if (paise !== undefined && (!Number.isSafeInteger(paise) || paise < 100 || paise > limit)) {
      toast.error("Enter a refund amount within the eligible limit.");
      return;
    }
    if (paise !== undefined && !window.confirm(`Authorize ${formatPrice(paise / 100)} in Razorpay Test Mode?`)) return;
    mutation.mutate({ action, note: note.trim(), amount_paise: paise });
  }

  return (
    <div className="min-w-48 space-y-3">
      {!action ? (
        <div className="flex flex-wrap gap-2">
          {actions.map((option) => <Button key={option} size="sm" variant="outline"
            onClick={() => { setAction(option); setAmount((limit / 100).toFixed(2)); }} type="button">{actionLabels[option]}</Button>)}
        </div>
      ) : (
        <form method="post" className="space-y-2" onSubmit={submit}>
          <label className="form-label" htmlFor={`note-${item.id}`}>{actionLabels[action]} / reason</label>
          {action === "refund" && <label className="grid gap-1 text-xs">
            Refund amount (max {formatPrice(limit / 100)})
            <input className="w-full rounded border border-border bg-background p-2" type="number"
              min="1" max={(limit / 100).toFixed(2)} step="0.01" required value={amount}
              onChange={(event) => setAmount(event.target.value)} />
          </label>}
          {action === "receive_without_restock" && <p className="text-xs text-muted-foreground">Confirm the requested items were received and inspected. Keep them out of sellable stock.</p>}
          {action === "receive" && <p className="text-xs text-muted-foreground">Confirm the requested items passed inspection and can return to stock.</p>}
          <Textarea id={`note-${item.id}`} maxLength={500} required value={note}
            onChange={(event) => setNote(event.target.value)} />
          <div className="flex gap-2">
            <Button size="sm" type="submit" disabled={mutation.isPending || !note.trim()}>
              {mutation.isPending && <LoaderCircle className="animate-spin" />}
              Confirm
            </Button>
            <Button size="sm" type="button" variant="ghost" disabled={mutation.isPending}
              onClick={() => { setAction(null); setNote(""); }}>Cancel</Button>
          </div>
        </form>
      )}
      {!!item.audit?.length && (
        <details className="text-xs">
          <summary className="cursor-pointer">Audit history</summary>
          <ol className="mt-2 space-y-2">
            {item.audit.map((entry, index) => (
              <li key={index} className="break-words">
                <p>{entry.action.replaceAll("_", " ")} / {new Date(entry.occurred_at).toLocaleString("en-IN")}</p>
                {entry.actor_id && <p className="break-all text-muted-foreground">{entry.actor_id}</p>}
                {entry.note && <p>{entry.note}</p>}
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}

const columns: AdminColumn<AfterSalesCase>[] = [
  { label: "Order", render: (item) => <p className="font-medium">{item.order_number}</p> },
  { label: "Request", render: (item) => (
    <div className="space-y-1">
      <p className="capitalize">{item.kind}</p>
      <p>{caseReason(item)}</p>
      {item.description && <p className="whitespace-pre-wrap break-words">{item.description}</p>}
      {item.return_items?.map((line) => <p key={line.product_id}>{line.product_name} × {line.quantity}</p>)}
      {item.decision_note && <p className="text-muted-foreground">{item.decision_note}</p>}
    </div>
  ) },
  { label: "Status", render: (item) => <Badge variant="outline">{item.status}</Badge> },
  { label: "Refund", render: (item) => item.refund
    ? <div><p>{formatPrice(item.refund.amount_paise / 100)} / {refundLabels[item.refund.status]}</p>
      {item.refund.refund_reference && <p className="break-all text-xs">{item.refund.refund_reference}</p>}
    </div>
    : <p>{!item.refund_status_available ? "Unavailable" : item.refund_eligible ? "Awaiting authorization" : "None"}</p> },
  { label: "Actions", render: (item) => <CaseActions item={item} /> },
];

export function AdminAfterSales() {
  return (
    <AdminResourceTable endpoint={endpoint} title="Returns and refunds"
      description="Review cancellations and returned products, record inspections, and authorize eligible refunds."
      emptyMessage="No cancellation or return requests found." columns={columns} refreshInterval={10_000}
      statusOptions={["requested", "approved", "rejected", "cancelling", "cancelled", "restocking", "received"]} />
  );
}
