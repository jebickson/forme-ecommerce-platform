"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CreditCard, LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  ApiError,
  recordPaymentFailure,
  startPaymentCheckout,
  verifyPayment,
} from "@/lib/api";

type RazorpaySuccess = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
};

type RazorpayFailureEvent = {
  error?: {
    metadata?: {
      order_id?: string;
      payment_id?: string;
    };
  };
};

type RazorpayOptions = {
  key: string;
  amount: number;
  currency: "INR";
  name: string;
  description: string;
  order_id: string;
  handler: (response: RazorpaySuccess) => void;
  modal: { ondismiss: () => void };
};

type RazorpayInstance = {
  open: () => void;
  on: (event: "payment.failed", handler: (event: RazorpayFailureEvent) => void) => void;
};

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => RazorpayInstance;
  }
}

let razorpayScript: Promise<boolean> | undefined;

function loadRazorpay(): Promise<boolean> {
  if (window.Razorpay) return Promise.resolve(true);
  if (!razorpayScript) {
    razorpayScript = new Promise((resolve) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.async = true;
      script.onload = () => {
        const available = Boolean(window.Razorpay);
        if (!available) razorpayScript = undefined;
        resolve(available);
      };
      script.onerror = () => {
        razorpayScript = undefined;
        resolve(false);
      };
      document.body.appendChild(script);
    });
  }
  return razorpayScript;
}

export function PaymentButton({
  orderId,
  orderNumber,
}: {
  orderId: string;
  orderNumber: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isStarting, setIsStarting] = useState(false);

  async function beginCheckout() {
    setIsStarting(true);
    try {
      const loaded = await loadRazorpay();
      if (!loaded || !window.Razorpay) {
        throw new ApiError("Razorpay Checkout could not be loaded.", 0);
      }
      const checkout = await startPaymentCheckout(orderId, crypto.randomUUID());
      const instance = new window.Razorpay({
        key: checkout.key_id,
        amount: checkout.amount_paise,
        currency: checkout.currency,
        name: "JebicksonShop",
        description: `Order ${checkout.order_number}`,
        order_id: checkout.gateway_order_id,
        handler: (response) => {
          void verifyPayment(response)
            .then(async (result) => {
              await queryClient.invalidateQueries({ queryKey: ["order", orderId] });
              await queryClient.invalidateQueries({ queryKey: ["orders"] });
              if (result.status === "paid") {
                router.push(`/payments/success?order_id=${encodeURIComponent(orderId)}`);
              } else {
                router.push(
                  `/payments/failure?order_id=${encodeURIComponent(orderId)}&status=${result.status}`,
                );
              }
            })
            .catch((error: unknown) => {
              toast.error(
                error instanceof ApiError
                  ? error.message
                  : "Payment verification is still pending. Please check your order shortly.",
              );
              void queryClient.invalidateQueries({ queryKey: ["order", orderId] });
            });
        },
        modal: {
          ondismiss: () => setIsStarting(false),
        },
      });
      instance.on("payment.failed", (event) => {
        setIsStarting(false);
        const metadata = event.error?.metadata;
        if (metadata?.order_id && metadata.payment_id) {
          void recordPaymentFailure({
            razorpay_order_id: metadata.order_id,
            razorpay_payment_id: metadata.payment_id,
          }).catch(() => undefined);
        }
        router.push(
          `/payments/failure?order_id=${encodeURIComponent(orderId)}&status=failed`,
        );
      });
      instance.open();
    } catch (error) {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Payment checkout could not be started.",
      );
      setIsStarting(false);
    }
  }

  return (
    <Button
      className="rounded-full"
      disabled={isStarting}
      onClick={() => void beginCheckout()}
    >
      {isStarting ? (
        <LoaderCircle className="size-4 animate-spin" />
      ) : (
        <CreditCard className="size-4" />
      )}
      {isStarting ? "Preparing checkout" : `Pay for ${orderNumber}`}
    </Button>
  );
}
