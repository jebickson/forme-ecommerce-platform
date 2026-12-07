"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { CreditNoteLinks } from "@/components/credit-note-links";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { cancellationReasons, caseReason, refundLabels, returnReasons, type AfterSalesCase } from "@/lib/after-sales";
import { formatPrice } from "@/lib/format";
import type { Order } from "@/lib/types";

export function OrderAfterSales({ order }: { order: Order }) {
  const queryClient = useQueryClient();
  const [action, setAction] = useState<"cancel" | "return" | null>(null);
  const [reason, setReason] = useState("");
  const [description, setDescription] = useState("");
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const invoiceQuery = useQuery({
    queryKey: ["invoice", order.id],
    queryFn: () => apiFetch<{ status: "pending" | "generated" | "failed"; invoice_number: string | null }>(`/api/orders/${order.id}/invoice`),
    enabled: Boolean(order.payment_reference),
    retry: false,
    refetchInterval: (query) => query.state.data?.status === "pending" ? 3000 : false,
  });
  const endpoint = `/api/orders/${order.id}/after-sales`;
  const caseQuery = useQuery({
    queryKey: ["after-sales", order.id],
    queryFn: () => apiFetch<AfterSalesCase[]>(endpoint),
    refetchInterval: (query) => query.state.data?.length ? 10_000 : false,
    retry: false,
  });
  const eligibility = useQuery({
    queryKey: ["after-sales-eligibility", order.id],
    queryFn: () => apiFetch<{ can_return: boolean; can_cancel: boolean; return_until: string | null }>(`${endpoint}/eligibility`),
    retry: false,
    refetchInterval: order.status === "paid" ? 10_000 : false,
  });
  const request = useMutation({
    mutationFn: ({ action, reason, details }: { action: "cancel" | "return"; reason: string;
      details?: { description: string; items: { product_id: string; quantity: number }[] } }) =>
      apiFetch<AfterSalesCase>(`${endpoint}/${action}`, {
        method: "POST", body: JSON.stringify({ reason, ...details }),
      }),
    onSuccess: async (result) => {
      setAction(null);
      setReason("");
      setDescription("");
      setQuantities({});
      if (result.status === "rejected") {
        toast.error(result.decision_note ?? "Order cancellation was rejected.");
      } else {
        toast.success(result.status === "cancelled" ? "Order cancelled." : "Request received.");
      }
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["after-sales", order.id] }),
        queryClient.invalidateQueries({ queryKey: ["after-sales-eligibility", order.id] }),
        queryClient.invalidateQueries({ queryKey: ["order", order.id] }),
        queryClient.invalidateQueries({ queryKey: ["orders"] }),
        queryClient.invalidateQueries({ queryKey: ["shipment", order.id] }),
      ]);
    },
    onError: (error) => toast.error(error.message),
  });
  const cases = caseQuery.data ?? [];
  const canCancel = caseQuery.isSuccess && !cases.some((item) => item.kind === "cancellation")
    && (eligibility.data?.can_cancel ?? ["pending_payment", "reservation_pending"].includes(order.status));
  const canReturn = caseQuery.isSuccess && !cases.some((item) => item.kind === "return")
    && eligibility.data?.can_return;
  const selected = Object.entries(quantities).filter(([, quantity]) => quantity > 0)
    .map(([product_id, quantity]) => ({ product_id, quantity }));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action || !reason || request.isPending || (action === "return" && !selected.length)) return;
    if (!window.confirm(action === "cancel" ? "Cancel this order?" : "Submit this return request?")) return;
    request.mutate({ action, reason, details: action === "return" ? { description, items: selected } : undefined });
  }

  return (
    <section id="order-help" className="mb-6 scroll-mt-28 space-y-4 rounded-[24px] border border-border bg-card p-5 sm:p-6" aria-label="Order actions and requests">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-heading text-xl tracking-tight">Order help</h2>
        <div className="flex flex-wrap gap-2">
          {order.payment_reference && <CreditNoteLinks orderId={order.id} />}
          {order.payment_reference && invoiceQuery.data?.status === "generated" && invoiceQuery.data.invoice_number && (
            <Button nativeButton={false} render={<a href={`/api/orders/${order.id}/invoice/download`} download={`${invoiceQuery.data.invoice_number}.pdf`} />} variant="outline">
              <Download aria-hidden="true" /> Download invoice
            </Button>
          )}
          {order.payment_reference && (invoiceQuery.isPending || invoiceQuery.data?.status === "pending") && (
            <span className="self-center text-sm text-muted-foreground" role="status">Invoice is being prepared…</span>
          )}
          {order.payment_reference && (invoiceQuery.data?.status === "failed" || invoiceQuery.isError) && (
            <span className="self-center text-sm text-muted-foreground" role="status">Invoice temporarily unavailable.</span>
          )}
          {canCancel && (
            <Button type="button" variant="outline" onClick={() => { setAction("cancel"); setReason(""); }}>
              Cancel order
            </Button>
          )}
          {canReturn && (
            <Button type="button" variant="outline" onClick={() => {
              setAction("return"); setReason(""); setDescription("");
              setQuantities(Object.fromEntries(order.items.map((item) => [item.product_id, item.quantity])));
            }}>
              Request return
            </Button>
          )}
        </div>
      </div>
      {eligibility.data?.return_until && <p className="text-sm text-muted-foreground">
        {eligibility.data.can_return ? "Returns open until" : "Return window closed on"} {new Date(eligibility.data.return_until).toLocaleString("en-IN")}.
      </p>}
      {eligibility.isError && <p role="status" className="text-sm text-muted-foreground">Shipment eligibility could not be checked.</p>}
      {caseQuery.isPending && <p className="text-sm text-muted-foreground" role="status">Checking order requests...</p>}
      {caseQuery.isError && (
        <div className="flex flex-wrap items-center gap-2 text-sm" role="status">
          <p>Order requests are temporarily unavailable.</p>
          <Button type="button" variant="outline" onClick={() => void caseQuery.refetch()}>Retry</Button>
        </div>
      )}
      {action && (
        <form method="post" className="space-y-3 rounded-xl border border-border p-4" onSubmit={submit}>
          <p className="text-sm">{action === "cancel"
            ? "Confirm cancellation of the entire order. If payment was captured, JebicksonShop will review the refund."
            : "Choose how many of each product to return. Enter zero for products you are keeping."}</p>
          {action === "return" && <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">Return quantities</legend>
            {order.items.map((item) => <label className="flex items-center justify-between gap-2 text-sm" key={item.product_id}>
              {item.product_name}
              <input className="w-20 rounded border border-border bg-background p-2" type="number" min={0} max={item.quantity}
                value={quantities[item.product_id] ?? 0} onChange={(event) => setQuantities({
                  ...quantities, [item.product_id]: Number(event.target.value),
                })} />
            </label>)}
            <label className="grid gap-1 text-sm">Additional details (optional)
              <textarea className="rounded border border-border bg-background p-2" maxLength={1000}
                value={description} onChange={(event) => setDescription(event.target.value)} />
            </label>
          </fieldset>}
          <label className="form-label" htmlFor="after-sales-reason">Reason</label>
          <select className="w-full rounded-lg border border-border bg-background p-2 sm:w-auto"
            id="after-sales-reason" value={reason} onChange={(event) => setReason(event.target.value)} required>
            <option value="">Select a reason</option>
            {Object.entries(action === "cancel" ? cancellationReasons : returnReasons).map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
          <div className="flex flex-wrap gap-2">
            <Button disabled={!reason || request.isPending || (action === "return" && !selected.length)} type="submit">
              {request.isPending && <LoaderCircle className="animate-spin" />}
              {action === "cancel" ? "Confirm cancellation" : "Submit return request"}
            </Button>
            <Button disabled={request.isPending} type="button" variant="ghost" onClick={() => setAction(null)}>Go back</Button>
          </div>
        </form>
      )}
      {cases.map((item) => (
        <div className="space-y-2 border-t border-border pt-3 text-sm" key={item.id}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{item.kind === "return" ? "Return" : "Cancellation"}</span>
            <Badge variant="outline">{item.status.replaceAll("_", " ")}</Badge>
          </div>
          <p>{caseReason(item)}{item.decision_note && ` / ${item.decision_note}`}</p>
          {item.description && <p className="whitespace-pre-wrap break-words">{item.description}</p>}
          {item.return_items?.map((line) => <p key={line.product_id}>{line.product_name} × {line.quantity}</p>)}
          {item.refund && <p>Refund {formatPrice(item.refund.amount_paise / 100)} / {refundLabels[item.refund.status]}</p>}
          {item.payment_reference && <p className="break-all">Payment reference: {item.payment_reference}</p>}
          {item.refund?.refund_reference && <p className="break-all">Refund reference: {item.refund.refund_reference}</p>}
          {!!item.timeline?.length && <ol className="space-y-1 border-l border-border pl-3 text-muted-foreground">
            {item.timeline.map((entry, index) => <li key={index}>{entry.action.replaceAll("_", " ")} · {new Date(entry.occurred_at).toLocaleString("en-IN")}</li>)}
            {item.refund?.timeline?.map((entry, index) => <li key={`refund-${index}`}>
              {entry.action.split(".")[1]} refund · {new Date(entry.occurred_at).toLocaleString("en-IN")}
            </li>)}
            {item.refund?.status === "pending" && <li>Refund processing</li>}
          </ol>}
          {!item.refund_status_available && <p>Refund status temporarily unavailable.</p>}
          {item.refund_eligible && item.refund_status_available && !item.refund && (
            <p className="text-muted-foreground">Awaiting refund authorization.</p>
          )}
        </div>
      ))}
    </section>
  );
}
