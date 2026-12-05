"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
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
    <div className="page-container max-w-3xl py-12 sm:py-16">
      <div className="mb-5 flex size-12 items-center justify-center rounded-full bg-primary/10 text-primary">
        <CheckCircle2 className="size-6" />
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
      <Button
        className="rounded-full"
        nativeButton={false}
        render={<Link href={`/orders/${encodeURIComponent(orderId)}`} />}
        variant="outline"
      >
        View order details
      </Button>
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
