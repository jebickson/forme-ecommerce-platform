"use client";

import { ArrowRight, PackageCheck } from "lucide-react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { EmptyState } from "@/components/empty-state";
import { InvoiceDownload } from "@/components/invoice-download";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getOrders } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { OrderStatus } from "@/lib/types";

const statusLabels: Record<OrderStatus, string> = {
  reservation_pending: "Confirming stock",
  pending_payment: "Pending payment",
  cancellation_pending: "Cancellation in progress",
  expiry_pending: "Reservation expiring",
  cancelled: "Cancelled",
  expired: "Reservation expired",
  reservation_failed: "Could not reserve stock",
  paid: "Payment confirmed",
};

export default function OrdersPage() {
  const ordersQuery = useQuery({
    queryKey: ["orders"],
    queryFn: getOrders,
    retry: false,
  });

  if (ordersQuery.isPending) {
    return (
      <div className="page-container max-w-4xl py-12">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-64" />
        <div className="grid gap-4">
          <Skeleton className="h-28 rounded-[24px]" />
          <Skeleton className="h-28 rounded-[24px]" />
        </div>
      </div>
    );
  }

  if (ordersQuery.isError) {
    return (
      <div className="page-container max-w-4xl py-12">
        <EmptyState
          action={
            <Button className="rounded-full" onClick={() => void ordersQuery.refetch()} variant="outline">
              Try again
            </Button>
          }
          description={ordersQuery.error.message}
          error
          title="Order history unavailable"
        />
      </div>
    );
  }

  const orders = ordersQuery.data.items;
  return (
    <div className="page-container max-w-4xl py-10 sm:py-14">
      <SectionHeading
        description="A clear record of your orders and their current status."
        eyebrow="Your account"
        title="Order history"
      />
      {orders.length === 0 ? (
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/products" />}
            >
              Explore the collection <ArrowRight className="size-4" />
            </Button>
          }
          description="Orders you place will appear here, along with their status and details."
          title="Nothing here just yet"
        />
      ) : (
        <div className="grid gap-3">
          {orders.map((order) => (
            <article
              className="group flex flex-col gap-4 rounded-[22px] border border-border bg-card p-5 transition hover:border-primary/35 hover:shadow-sm sm:flex-row sm:items-center sm:justify-between sm:p-6"
              key={order.id}
            >
              <div className="flex items-start gap-4">
                <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-accent text-primary">
                  <PackageCheck className="size-5" />
                </span>
                <span>
                  <Link className="block font-medium hover:underline" href={`/orders/${order.id}`}>{order.order_number}</Link>
                  <span className="mt-1 block text-xs text-muted-foreground">
                    {new Date(order.created_at).toLocaleDateString("en-IN", {
                      year: "numeric",
                      month: "long",
                      day: "numeric",
                    })}{" "}
                    · {order.items.length} {order.items.length === 1 ? "item" : "items"}
                  </span>
                  <span className="mt-2 inline-flex rounded-full bg-muted px-2.5 py-1 text-[11px] font-medium">
                    {statusLabels[order.status]}
                  </span>
                </span>
              </div>
              <span className="flex items-center justify-between gap-5 sm:justify-end">
                <span className="font-semibold tabular-nums">{formatPrice(order.subtotal)}
                  {order.coupon_code && <span className="block text-xs text-primary">{order.coupon_code} · −{formatPrice(order.discount_amount ?? "0")}</span>}
                </span>
                <span className="flex flex-wrap items-center justify-end gap-2">
                  <InvoiceDownload enabled={Boolean(order.payment_reference)} orderId={order.id} />
                  <Link className="inline-flex items-center gap-2 rounded-full border border-border px-3 py-2 text-xs hover:bg-muted"
                    href={`/orders/${order.id}#order-help`}>
                    Order help <ArrowRight className="size-4" />
                  </Link>
                </span>
              </span>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
