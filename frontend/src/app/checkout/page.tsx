"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, LoaderCircle, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { CheckoutAddresses } from "@/components/checkout-addresses";
import { CouponEntry, useCoupon } from "@/components/coupon-entry";
import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ApiError,
  createOrder,
  getAddresses,
  useCurrentUserQueryOptions,
} from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useCart } from "@/lib/use-cart";

function getIdempotencyKey(scope: string): string {
  const keyName = `forme-checkout:${scope}`;
  const existing = sessionStorage.getItem(keyName);
  if (existing) return existing;
  const key = crypto.randomUUID();
  sessionStorage.setItem(keyName, key);
  return key;
}

export default function CheckoutPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const userQuery = useQuery(useCurrentUserQueryOptions());
  const cart = useCart();
  const coupon = useCoupon(cart.subtotal);
  const couponBlocked = Boolean(coupon.code && (coupon.validated.isFetching || coupon.validated.isError || !coupon.validated.data));
  const [selectedAddress, setSelectedAddress] = useState<string>();
  const [addressBusy, setAddressBusy] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submitting = useRef(false);
  const userId = userQuery.data?.id;
  const addressQueryKey = ["addresses", userId] as const;
  const addressesQuery = useQuery({
    queryKey: addressQueryKey,
    queryFn: getAddresses,
    enabled: Boolean(userId),
    retry: false,
  });

  const savedAddresses = addressesQuery.data ?? [];
  const activeAddress = savedAddresses.find((address) => address.id === selectedAddress)
    ?? savedAddresses.find((address) => address.is_default)
    ?? savedAddresses[0];
  const unavailable = cart.items.some(
    ({ product, quantity, is_available }) =>
      !is_available || quantity > product.stock_quantity,
  );

  async function submitCheckout(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!userId || !activeAddress || addressBusy || unavailable || couponBlocked || submitting.current) return;
    submitting.current = true;
    setIsSubmitting(true);
    const scope = `${userId}:${activeAddress.id}`;
    try {
      const result = await createOrder(activeAddress.id, getIdempotencyKey(scope), coupon.code, coupon.validated.data?.discount);
      coupon.store(null);
      sessionStorage.removeItem(`forme-checkout:${scope}`);
      await queryClient.invalidateQueries({ queryKey: ["cart"] });
      if (!result.cart_cleared) {
        toast.warning("Your order was placed. Check your shopping bag before placing another order.");
      } else {
        toast.success("Your order is confirmed and awaiting payment.");
      }
      router.push(`/orders/${result.order.id}`);
    } catch (error) {
      if (
        error instanceof ApiError &&
        [404, 409, 422].includes(error.status)
      ) {
        sessionStorage.removeItem(`forme-checkout:${scope}`);
        if (coupon.code) void coupon.validated.refetch();
      }
      toast.error(
        error instanceof ApiError
          ? error.message
          : "We couldn’t place your order. You can safely retry.",
      );
    } finally {
      submitting.current = false;
      setIsSubmitting(false);
    }
  }

  if (userQuery.isPending || cart.isPending) {
    return (
      <div className="page-container max-w-6xl py-12">
        <Skeleton className="mb-8 h-10 w-56" />
        <div className="grid gap-8 lg:grid-cols-[1fr_360px]">
          <Skeleton className="h-[460px] rounded-[24px]" />
          <Skeleton className="h-72 rounded-[24px]" />
        </div>
      </div>
    );
  }

  if (!userQuery.data) {
    return (
      <div className="page-container max-w-3xl py-12">
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/login" />}
            >
              Sign in to continue
            </Button>
          }
          description="Sign in before checkout so your order and shipping details are saved to your account."
          title="Your bag is ready when you are"
        />
      </div>
    );
  }

  if (!cart.items.length || cart.error) {
    return (
      <div className="page-container max-w-3xl py-12">
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/cart" />}
              variant="outline"
            >
              Return to your bag
            </Button>
          }
          description={cart.error?.message ?? "Add something to your bag before checkout."}
          error={Boolean(cart.error)}
          title={cart.error ? "Your bag is unavailable" : "Your bag is empty"}
        />
      </div>
    );
  }

  return (
    <div className="page-container py-10 sm:py-14">
      <SectionHeading
        description="Review your delivery details and order summary before continuing to payment."
        eyebrow="The final details"
        title="Checkout"
      />
      <div className="grid gap-8 lg:grid-cols-[1fr_360px] lg:items-start">
        <div className="space-y-6">
          <CheckoutAddresses
            addresses={savedAddresses}
            disabled={isSubmitting}
            error={addressesQuery.isError}
            loading={addressesQuery.isPending}
            onBusyChange={setAddressBusy}
            onRetry={() => void addressesQuery.refetch()}
            onSelect={setSelectedAddress}
            queryKey={addressQueryKey}
            selectedId={activeAddress?.id}
          />
          <form className="space-y-6" onSubmit={submitCheckout}>
            <section className="rounded-[24px] border border-border bg-card p-5 sm:p-7">
              <p className="eyebrow">02 · Review</p>
              <h2 className="mt-2 font-heading text-2xl tracking-tight">Your pieces</h2>
              <div className="mt-5 divide-y divide-border">
                {cart.items.map(({ product, quantity, line_subtotal }) => (
                  <div className="flex items-center justify-between gap-4 py-4 first:pt-0 last:pb-0" key={product.id}>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{product.name}</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        Qty {quantity} · {formatPrice(product.price)} each
                      </p>
                    </div>
                    <span className="shrink-0 text-sm font-semibold tabular-nums">
                      {formatPrice(line_subtotal)}
                    </span>
                  </div>
                ))}
              </div>
            </section>

            <Button
              className="h-12 w-full rounded-full sm:w-auto sm:px-8"
              disabled={isSubmitting || addressBusy || !activeAddress || unavailable || couponBlocked}
              type="submit"
            >
              {isSubmitting && <LoaderCircle className="size-4 animate-spin" />}
              {isSubmitting ? "Confirming your order…" : "Place order · payment pending"}
            </Button>
            {unavailable && (
              <p className="text-sm text-destructive">
                Update your bag quantities to match current stock before continuing.
              </p>
            )}
          </form>
        </div>

        <aside className="rounded-[24px] border border-border bg-card p-5 sm:p-6 lg:sticky lg:top-32">
          <p className="font-heading text-xl tracking-tight">Order summary</p>
          <div className="mt-5 flex justify-between border-b border-border pb-4 text-sm">
            <span className="text-muted-foreground">Subtotal</span>
            <span className="font-semibold tabular-nums">{formatPrice(cart.subtotal)}</span>
          </div>
          <CouponEntry subtotal={cart.subtotal} coupon={coupon} />
          <p className="mt-4 text-xs leading-5 text-muted-foreground">
            Delivery and taxes are not calculated. Inventory is reserved briefly after order confirmation.
          </p>
          <div className="mt-5 flex gap-2 rounded-xl bg-muted/55 p-3 text-xs leading-5 text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />
            You can complete payment securely on the order page.
          </div>
          <Link
            className="mt-5 flex items-center justify-center gap-2 text-sm font-medium text-muted-foreground transition hover:text-foreground"
            href="/cart"
          >
            <ArrowLeft className="size-4" /> Back to your bag
          </Link>
        </aside>
      </div>
    </div>
  );
}
