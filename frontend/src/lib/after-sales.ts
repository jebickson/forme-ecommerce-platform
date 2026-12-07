export type AfterSalesCase = {
  id: string;
  order_id: string;
  order_number: string;
  kind: "cancellation" | "return";
  status: "cancelling" | "cancelled" | "requested" | "approved" | "rejected" | "restocking" | "received";
  reason: string;
  decision_note: string | null;
  description?: string | null;
  return_items?: { product_id: string; product_name: string; quantity: number }[] | null;
  created_at: string;
  updated_at: string;
  refund_eligible: boolean;
  captured_amount_paise: number | null;
  refund_limit_paise?: number;
  payment_reference?: string | null;
  refund: { status: "queued" | "pending" | "processed" | "failed"; amount_paise: number;
    refund_reference?: string | null; updated_at?: string;
    timeline?: { action: string; occurred_at: string }[] } | null;
  refund_status_available: boolean;
  audit?: { action: string; actor_id: string | null; note: string | null; occurred_at: string }[];
  timeline?: { action: string; occurred_at: string }[];
};

export const refundLabels = {
  queued: "Authorized",
  pending: "Processing",
  processed: "Completed",
  failed: "Failed",
} as const;

export const cancellationReasons = {
  changed_mind: "Changed my mind",
  wrong_address: "Wrong shipping address",
  ordered_by_mistake: "Ordered by mistake",
  other: "Other",
};

export const returnReasons = {
  damaged: "Arrived damaged",
  wrong_item: "Received the wrong item",
  not_as_described: "Item was not as described",
  changed_mind: "Changed my mind",
  other: "Other",
};

export function caseReason(item: AfterSalesCase) {
  const reasons: Record<string, string> = item.kind === "return" ? returnReasons : cancellationReasons;
  return reasons[item.reason] ?? item.reason;
}
