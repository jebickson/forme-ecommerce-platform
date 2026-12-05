"use client";

import { AlertCircle, ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

function PaymentFailureContent() {
  const searchParams = useSearchParams();
  const orderId = searchParams.get("order_id");
  const status = searchParams.get("status");
  const refundPending = status === "refund_pending";
  const refunded = status === "refunded";

  return (
    <div className="page-container max-w-3xl py-12 sm:py-16">
      <div className="mb-5 flex size-12 items-center justify-center rounded-full bg-destructive/10 text-destructive">
        <AlertCircle className="size-6" />
      </div>
      <SectionHeading
        description={
          refunded
            ? "The reservation had expired after capture. Razorpay confirmed the refund."
            : refundPending
              ? "The reservation had expired after capture. Razorpay is processing your refund; check your payment method for updates."
              : "No successful payment has been confirmed. You can retry while the inventory reservation remains active."
        }
        eyebrow="Payment update"
        title={
          refunded
            ? "Payment refunded"
            : refundPending
              ? "Refund in progress"
              : "Payment was not completed"
        }
      />
      <div className="flex flex-wrap gap-3">
        {orderId && (
          <Button
            className="rounded-full"
            nativeButton={false}
            render={<Link href={`/orders/${encodeURIComponent(orderId)}`} />}
          >
            <ArrowLeft className="size-4" /> Return to order
          </Button>
        )}
        <Button
          className="rounded-full"
          nativeButton={false}
          render={<Link href="/orders" />}
          variant="outline"
        >
          Order history
        </Button>
      </div>
    </div>
  );
}

export default function PaymentFailurePage() {
  return (
    <Suspense
      fallback={
        <div className="page-container max-w-3xl py-12">
          <Skeleton className="mb-6 h-10 w-72" />
          <Skeleton className="h-36 rounded-[24px]" />
        </div>
      }
    >
      <PaymentFailureContent />
    </Suspense>
  );
}
