"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CircleCheck,
  LoaderCircle,
  MapPin,
  PackageCheck,
  Truck,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { PaymentButton } from "@/components/payment-button";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, cancelOrder, getOrder, getOrderShipment } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { OrderStatus, Shipment } from "@/lib/types";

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

export default function OrderDetailPage() {
  const params = useParams<{ orderId: string }>();
  const queryClient = useQueryClient();
  const [isCancelling, setIsCancelling] = useState(false);
  const orderQuery = useQuery({
    queryKey: ["order", params.orderId],
    queryFn: () => getOrder(params.orderId),
    enabled: Boolean(params.orderId),
    retry: false,
  });

  async function onCancel() {
    if (!window.confirm("Cancel this order and release its inventory reservation?")) {
      return;
    }
    setIsCancelling(true);
    try {
      const order = await cancelOrder(params.orderId);
      queryClient.setQueryData(["order", params.orderId], order);
      await queryClient.invalidateQueries({ queryKey: ["orders"] });
      toast.success(
        order.status === "cancellation_pending"
          ? "Cancellation is being processed."
          : "Your order has been cancelled.",
      );
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "The order couldn’t be cancelled.");
    } finally {
      setIsCancelling(false);
    }
  }

  if (orderQuery.isPending) {
    return (
      <div className="page-container max-w-4xl py-12">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-64" />
        <Skeleton className="h-80 rounded-[24px]" />
      </div>
    );
  }

  if (orderQuery.isError) {
    return (
      <div className="page-container max-w-4xl py-12">
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/orders" />}
              variant="outline"
            >
              View your orders
            </Button>
          }
          description={orderQuery.error.message}
          error
          title="Order details unavailable"
        />
      </div>
    );
  }

  const order = orderQuery.data;
  return (
    <div className="page-container max-w-4xl py-10 sm:py-14">
      <Link
        className="mb-7 inline-flex items-center gap-2 text-sm text-muted-foreground transition hover:text-foreground"
        href="/orders"
      >
        <ArrowLeft className="size-4" /> All orders
      </Link>
      <SectionHeading
        action={
          order.status === "pending_payment" || order.status === "reservation_pending" ? (
            <Button
              className="rounded-full"
              disabled={isCancelling}
              onClick={() => void onCancel()}
              variant="outline"
            >
              {isCancelling && <LoaderCircle className="size-4 animate-spin" />}
              Cancel order
            </Button>
          ) : undefined
        }
        description={`Placed ${new Date(order.created_at).toLocaleString("en-IN")}. ${
          order.status === "paid" ? "Payment has been confirmed." : "Payment has not been taken."
        }`}
        eyebrow={`Order ${order.order_number}`}
        title={statusLabels[order.status]}
      />
      {order.status === "pending_payment" && (
        <div className="mb-6 flex flex-col gap-4 rounded-2xl border border-primary/20 bg-primary/5 p-4 text-sm leading-6 sm:flex-row sm:items-center sm:justify-between">
          <p>
            Your items are reserved until{" "}
            <time dateTime={order.reservation_expires_at}>
              {new Date(order.reservation_expires_at).toLocaleString("en-IN")}
            </time>
            . Payment is not processed until you continue to Razorpay Checkout.
          </p>
          <PaymentButton orderId={order.id} orderNumber={order.order_number} />
        </div>
      )}
      {order.status === "paid" && <ShipmentTracking orderId={order.id} />}
      <div className="grid gap-5 md:grid-cols-[1fr_0.8fr]">
        <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
          <div className="flex items-center gap-2">
            <PackageCheck className="size-4 text-primary" />
            <h2 className="font-heading text-xl tracking-tight">Order items</h2>
          </div>
          <div className="mt-4 divide-y divide-border">
            {order.items.map((item) => (
              <div className="flex justify-between gap-4 py-4 first:pt-0 last:pb-0" key={item.product_id}>
                <div className="min-w-0">
                  <p className="font-medium">{item.product_name}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    SKU {item.sku} · Qty {item.quantity}
                  </p>
                  <p className="mt-2 text-xs text-muted-foreground">
                    {formatPrice(item.unit_price)} each
                  </p>
                </div>
                <span className="shrink-0 text-sm font-semibold tabular-nums">
                  {formatPrice(item.line_subtotal)}
                </span>
              </div>
            ))}
          </div>
          <div className="mt-4 flex justify-between border-t border-border pt-4 font-medium">
            <span>Subtotal</span>
            <span className="tabular-nums">{formatPrice(order.subtotal)}</span>
          </div>
        </section>

        <div className="space-y-5">
          <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
            <div className="flex items-center gap-2">
              <MapPin className="size-4 text-primary" />
              <h2 className="font-heading text-xl tracking-tight">Delivering to</h2>
            </div>
            <div className="mt-4 text-sm leading-6">
              <p className="font-medium">{order.shipping_address.recipient_name}</p>
              <p className="text-muted-foreground">{order.shipping_address.phone}</p>
              <p className="mt-2 text-muted-foreground">
                {order.shipping_address.address_line1}
                {order.shipping_address.address_line2
                  ? `, ${order.shipping_address.address_line2}`
                  : ""}
                <br />
                {order.shipping_address.city}, {order.shipping_address.state}{" "}
                {order.shipping_address.postal_code}
                <br />
                {order.shipping_address.country}
              </p>
            </div>
          </section>
          <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
            <h2 className="font-heading text-xl tracking-tight">Status history</h2>
            <ol className="mt-4 space-y-4">
              {order.status_history.map((event, index) => (
                <li className="flex gap-3" key={`${event.status}-${event.created_at}-${index}`}>
                  <span className="mt-1.5 size-2 shrink-0 rounded-full bg-primary" />
                  <span>
                    <span className="block text-sm font-medium">{statusLabels[event.status]}</span>
                    <span className="mt-1 block text-xs leading-5 text-muted-foreground">
                      {event.note}
                    </span>
                    <time className="mt-1 block text-[11px] text-muted-foreground" dateTime={event.created_at}>
                      {new Date(event.created_at).toLocaleString("en-IN")}
                    </time>
                  </span>
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
      <Button
        className="mt-7 rounded-full"
        nativeButton={false}
        render={<Link href="/products" />}
        variant="outline"
      >
        Keep browsing
      </Button>
    </div>
  );
}

function ShipmentTracking({ orderId }: { orderId: string }) {
  const shipmentQuery = useQuery({
    queryKey: ["shipment", orderId],
    queryFn: () => getOrderShipment(orderId),
    retry: (failureCount, error) =>
      !(error instanceof ApiError && error.status === 404) && failureCount < 2,
    refetchInterval: (query) =>
      query.state.error instanceof ApiError && query.state.error.status === 404
        ? 5_000
        : false,
  });

  if (shipmentQuery.isPending) {
    return (
      <section
        aria-label="Shipment tracking"
        className="mb-6 rounded-[24px] border border-border bg-card p-5 sm:p-6"
      >
        <Skeleton className="h-6 w-48" />
        <Skeleton className="mt-4 h-16 w-full" />
      </section>
    );
  }

  if (shipmentQuery.isError) {
    const waitingForShipment =
      shipmentQuery.error instanceof ApiError && shipmentQuery.error.status === 404;
    return (
      <section className="mb-6 rounded-[24px] border border-border bg-card p-5 sm:p-6">
        <div className="flex items-center gap-2">
          <Truck className="size-4 text-primary" />
          <h2 className="font-heading text-xl tracking-tight">Shipment tracking</h2>
        </div>
        <p className="mt-3 text-sm text-muted-foreground">
          {waitingForShipment
            ? "Your shipment is being prepared. Tracking details will appear here shortly."
            : "Shipment tracking is temporarily unavailable. Please try again later."}
        </p>
      </section>
    );
  }

  return <ShipmentTimeline shipment={shipmentQuery.data} />;
}

function ShipmentTimeline({ shipment }: { shipment: Shipment }) {
  return (
    <section className="mb-6 rounded-[24px] border border-border bg-card p-5 sm:p-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Truck className="size-4 text-primary" />
            <h2 className="font-heading text-xl tracking-tight">Shipment tracking</h2>
          </div>
          <p className="mt-2 text-sm text-muted-foreground">
            {shipment.status} · Tracking {shipment.tracking_number}
          </p>
        </div>
        <p className="text-sm text-muted-foreground">
          Estimated delivery{" "}
          <time dateTime={shipment.estimated_delivery_at}>
            {new Date(shipment.estimated_delivery_at).toLocaleDateString("en-IN", {
              day: "numeric",
              month: "long",
              year: "numeric",
            })}
          </time>
        </p>
      </div>
      <ol className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shipment.status_history.map((event, index) => (
          <li
            className="flex gap-3 rounded-xl bg-muted/40 p-3"
            key={`${event.status}-${event.created_at}-${index}`}
          >
            <CircleCheck className="mt-0.5 size-4 shrink-0 text-primary" />
            <span>
              <span className="block text-sm font-medium">{event.status}</span>
              <span className="mt-1 block text-xs leading-5 text-muted-foreground">
                {event.note}
              </span>
              <time
                className="mt-1 block text-[11px] text-muted-foreground"
                dateTime={event.created_at}
              >
                {new Date(event.created_at).toLocaleString("en-IN")}
              </time>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
