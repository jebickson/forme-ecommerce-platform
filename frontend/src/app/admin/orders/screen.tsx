"use client";

import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import type { Order } from "@/lib/types";
import { formatPrice } from "@/lib/format";

type AdminOrder = Order & { user_id: string };

const columns: AdminColumn<AdminOrder>[] = [
  {
    label: "Order",
    render: (order) => (
      <div>
        <p className="font-medium">{order.order_number}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          {new Date(order.created_at).toLocaleDateString("en-IN")}
        </p>
      </div>
    ),
  },
  {
    label: "Customer",
    render: (order) => (
      <span className="font-mono text-xs">{order.user_id.slice(0, 8)}…</span>
    ),
  },
  {
    label: "Items",
    render: (order) => (
      <details>
        <summary className="cursor-pointer text-primary">
          {order.items.length} items · Details
        </summary>
        <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
          {order.items.map((item) => (
            <li key={`${item.product_id}-${item.sku}`}>
              {item.product_name} × {item.quantity}
            </li>
          ))}
        </ul>
        <p className="mt-2 max-w-48 text-xs text-muted-foreground">
          {order.shipping_address.city}, {order.shipping_address.state}
        </p>
      </details>
    ),
  },
  {
    label: "Total",
    render: (order) => <div><span className="font-medium">{formatPrice(order.subtotal)}</span>
      {order.coupon_code && <p className="text-xs text-primary">{order.coupon_code} · −{formatPrice(order.discount_amount ?? "0")}</p>}
    </div>,
  },
  {
    label: "Status",
    render: (order) => <Badge variant="secondary">{order.status.replaceAll("_", " ")}</Badge>,
  },
];

export default function AdminOrdersPage() {
  return (
    <AdminResourceTable<AdminOrder>
      columns={columns}
      description="Search and review order snapshots and fulfillment status. Payment state changes remain owned by the verified checkout workflow."
      emptyMessage="No orders match this search."
      endpoint="/api/admin/orders"
      statusOptions={[
        "reservation_pending",
        "pending_payment",
        "cancellation_pending",
        "expiry_pending",
        "cancelled",
        "expired",
        "reservation_failed",
        "paid",
      ]}
      title="Orders"
    />
  );
}
