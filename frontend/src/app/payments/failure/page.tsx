"use client";

import { AlertCircle, ArrowLeft, CheckCircle2, Clock3 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SectionHeading } from "@/components/section-heading";
import { Skeleton } from "@/components/ui/skeleton";

function PaymentFailureContent() {
  const searchParams = useSearchParams();
  const orderId = searchParams.get("order_id");
  const status = searchParams.get("status");
  const refundPending = status === "refund_pending";
  const refunded = status === "refunded";

  return (
    <div className="page-container max-w-3xl py-7 sm:py-10">
      <div className="market-panel p-5 sm:p-7">
      <div className={`mb-4 flex size-12 items-center justify-center rounded-lg bg-muted ${refunded ? "market-positive" : refundPending ? "text-primary" : "text-destructive"}`}>
        {refunded ? <CheckCircle2 aria-hidden="true" className="size-6" /> : refundPending ? <Clock3 aria-hidden="true" className="size-6" /> : <AlertCircle aria-hidden="true" className="size-6" />}
      </div>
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
          <Link className="inline-flex min-h-10 items-center gap-2 rounded-md bg-primary px-3 text-sm font-semibold text-primary-foreground hover:bg-primary/90" href={`/orders/${encodeURIComponent(orderId)}`}>
            <ArrowLeft className="size-4" /> Return to order
          </Link>
        )}
        <Link className="inline-flex min-h-10 items-center rounded-md border border-border px-3 text-sm font-semibold text-primary hover:bg-muted" href="/orders">
          Order history
        </Link>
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
