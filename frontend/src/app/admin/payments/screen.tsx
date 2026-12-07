"use client";

import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import { formatPrice } from "@/lib/format";

type AdminPayment = {
  id: string;
  order_id: string;
  user_id: string;
  amount_paise: number;
  currency: "INR";
  status: string;
  gateway_order_reference: string | null;
  gateway_payment_reference: string | null;
  refund_reference: string | null;
  created_at: string;
  updated_at: string;
};

const columns: AdminColumn<AdminPayment>[] = [
  {
    label: "Payment",
    render: (payment) => (
      <div>
        <p className="font-mono text-xs">{payment.id.slice(0, 8)}…</p>
        <p className="mt-1 text-xs text-muted-foreground">
          Order {payment.order_id.slice(0, 8)}…
        </p>
      </div>
    ),
  },
  {
    label: "Amount",
    render: (payment) => (
      <span className="font-medium">{formatPrice(payment.amount_paise / 100)}</span>
    ),
  },
  {
    label: "Status",
    render: (payment) => <Badge variant="secondary">{payment.status.replaceAll("_", " ")}</Badge>,
  },
  {
    label: "Razorpay references",
    render: (payment) => (
      <div className="space-y-1 font-mono text-xs text-muted-foreground">
        <p>Order {payment.gateway_order_reference ?? "—"}</p>
        <p>Payment {payment.gateway_payment_reference ?? "—"}</p>
        {payment.refund_reference && <p>Refund {payment.refund_reference}</p>}
      </div>
    ),
  },
  {
    label: "Created",
    render: (payment) => new Date(payment.created_at).toLocaleString("en-IN"),
  },
];

export default function AdminPaymentsPage() {
  return (
    <AdminResourceTable<AdminPayment>
      columns={columns}
      description="Transaction history and captured amounts. Gateway references are masked; signatures, credentials and payment secrets are not exposed."
      emptyMessage="No transactions match this search."
      endpoint="/api/admin/payments"
      statusOptions={[
        "creating",
        "created",
        "authorized",
        "captured",
        "failed",
        "late_payment",
        "refund_pending",
        "refunded",
      ]}
      title="Payments"
    />
  );
}
