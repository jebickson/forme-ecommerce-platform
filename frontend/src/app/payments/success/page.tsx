"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock3 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Skeleton } from "@/components/ui/skeleton";
import { getOrder } from "@/lib/api";

function PaymentSuccessContent() {
  const searchParams = useSearchParams();
  const orderId = searchParams.get("order_id");
  const orderQuery = useQuery({
    queryKey: ["order", orderId],
    queryFn: () => getOrder(orderId ?? ""),
    enabled: Boolean(orderId),
    retry: false,
  });

  if (!orderId || orderQuery.isError) {
    return (
      <div className="page-container max-w-3xl py-12">
        <EmptyState
          description="We couldn’t verify this order. Check your order history before trying to pay again."
          error
          title="Payment status unavailable"
        />
      </div>
    );
  }
  if (orderQuery.isPending) {
    return (
      <div className="page-container max-w-3xl py-12">
        <Skeleton className="mb-6 h-10 w-72" />
        <Skeleton className="h-36 rounded-[24px]" />
      </div>
    );
  }

  const paid = orderQuery.data.status === "paid";
  return (
    <div className="page-container max-w-3xl py-7 sm:py-10">
      <div className="market-panel p-5 sm:p-7">
      <div className={`mb-4 flex size-12 items-center justify-center rounded-lg bg-muted ${paid ? "market-positive" : "text-primary"}`}>
        {paid ? <CheckCircle2 aria-hidden="true" className="size-6" /> : <Clock3 aria-hidden="true" className="size-6" />}
      </div>
      <SectionHeading
        description={
          paid
            ? `Razorpay confirmed payment for ${orderQuery.data.order_number}.`
            : "Razorpay is still confirming the payment. Do not retry until this order status updates."
        }
        eyebrow={paid ? "Payment confirmed" : "Confirmation in progress"}
        title={paid ? "Thank you for your order" : "We’re confirming your payment"}
      />
      <Link className="inline-flex min-h-10 items-center rounded-md border border-border px-3 text-sm font-semibold text-primary hover:bg-muted" href={`/orders/${encodeURIComponent(orderId)}`}>
        View order details
      </Link>
      </div>
    </div>
  );
}

export default function PaymentSuccessPage() {
  return (
    <Suspense
      fallback={
        <div className="page-container max-w-3xl py-12">
          <Skeleton className="mb-6 h-10 w-72" />
          <Skeleton className="h-36 rounded-[24px]" />
        </div>
      }
    >
      <PaymentSuccessContent />
    </Suspense>
  );
}
