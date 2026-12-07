"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { CouponEntry, useCoupon } from "@/components/coupon-entry";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useCart } from "@/lib/use-cart";

export default function CartPage() {
  const cart = useCart();
  const coupon = useCoupon(cart.subtotal);
  const [busyItem, setBusyItem] = useState<string | null>(null);
  const canCheckout =
    cart.isAuthenticated &&
    cart.items.length > 0 &&
    cart.items.every(
      ({ product, quantity, is_available }) =>
        is_available && quantity <= product.stock_quantity,
    );

  async function runCartAction(
    productId: string,
    action: () => Promise<void>,
  ): Promise<void> {
    setBusyItem(productId);
    try {
      await action();
    } catch (error) {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Your bag could not be updated. Please try again.",
      );
    } finally {
      setBusyItem(null);
    }
  }

  return (
    <div className="page-container py-10 sm:py-14">
      <SectionHeading
        description={
          cart.isAuthenticated
            ? "Your bag is synced to your account, with prices and availability checked against the catalogue."
            : "A local bag for your saved pieces. Sign in to sync it with your account."
        }
        eyebrow="Your edit"
        title="Shopping bag"
      />
      {cart.isPending ? (
        <div className="grid gap-4">
          <Skeleton className="h-28 rounded-[24px]" />
          <Skeleton className="h-28 rounded-[24px]" />
        </div>
      ) : cart.error ? (
        <EmptyState
          action={
            <Button
              className="rounded-full"
              onClick={() => void cart.retry()}
              variant="outline"
            >
              Try again
            </Button>
          }
          description={cart.error.message}
          error
          title="Your bag is unavailable"
        />
      ) : cart.items.length === 0 ? (
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/products" />}
            >
                Find something thoughtful
            </Button>
          }
          description="When something feels just right, you can keep it here while you browse."
          title="Your bag is taking a breather"
        />
      ) : (
        <div className="grid gap-8 lg:grid-cols-[1fr_360px] lg:items-start">
          <div className="overflow-hidden rounded-[24px] border border-border bg-card">
            {cart.items.map(({ product, quantity, line_subtotal, is_available }, index) => (
              <article
                className="grid grid-cols-[84px_1fr_auto] gap-4 border-b border-border p-4 last:border-b-0 sm:grid-cols-[112px_1fr_auto] sm:gap-5 sm:p-5"
                key={product.id}
              >
                <Link
                  aria-label={`View ${product.name}`}
                  className={`product-art art-${index % 4} relative aspect-square overflow-hidden rounded-2xl`}
                  href={`/products/${product.id}`}
                >
                  {product.image_urls[0] ? (
                    <Image
                      alt=""
                      className="object-cover"
                      fill
                      sizes="112px"
                      src={product.image_urls[0]}
                      unoptimized
                    />
                  ) : (
                    <ShoppingBag className="absolute left-1/2 top-1/2 size-7 -translate-x-1/2 -translate-y-1/2 text-primary/45" />
                  )}
                </Link>
                <div className="min-w-0 py-1">
                  <Link
                    className="line-clamp-2 font-medium leading-5 hover:text-primary"
                    href={`/products/${product.id}`}
                  >
                    {product.name}
                  </Link>
                  <p className="mt-1 text-xs text-muted-foreground">SKU {product.sku}</p>
                  <p className="mt-3 text-sm font-semibold tabular-nums">
                    {formatPrice(product.price)}
                  </p>
                  {(!is_available || quantity > product.stock_quantity) && (
                    <p className="mt-2 text-xs font-medium text-destructive">
                      {!is_available
                        ? "This piece is no longer available. Please remove it."
                        : `Only ${product.stock_quantity} remain. Please adjust the quantity.`}
                    </p>
                  )}
                  <div className="mt-3 flex items-center gap-1">
                    <Button
                      aria-label={`Decrease ${product.name} quantity`}
                      className="size-8 rounded-full"
                      disabled={
                        quantity <= 1 ||
                        !is_available ||
                        product.stock_quantity < 1 ||
                        busyItem === product.id
                      }
                      onClick={() =>
                        void runCartAction(product.id, () =>
                          cart.setQuantity(
                            product.id,
                            quantity > product.stock_quantity &&
                              product.stock_quantity > 0
                              ? product.stock_quantity
                              : quantity - 1,
                          ),
                        )
                      }
                      size="icon"
                      variant="outline"
                    >
                      <Minus />
                    </Button>
                    <span className="min-w-8 text-center text-sm tabular-nums">{quantity}</span>
                    <Button
                      aria-label={`Increase ${product.name} quantity`}
                      className="size-8 rounded-full"
                      disabled={
                        !is_available ||
                        quantity >= product.stock_quantity ||
                        busyItem === product.id
                      }
                      onClick={() =>
                        void runCartAction(product.id, () =>
                          cart.setQuantity(product.id, quantity + 1),
                        )
                      }
                      size="icon"
                      variant="outline"
                    >
                      <Plus />
                    </Button>
                  </div>
                </div>
                <div className="flex flex-col items-end justify-between py-1">
                  <Button
                    aria-label={`Remove ${product.name}`}
                    className="size-8 rounded-full text-muted-foreground hover:text-destructive"
                    disabled={busyItem === product.id}
                    onClick={() =>
                      void runCartAction(product.id, () =>
                        cart.removeItem(product.id),
                      )
                    }
                    size="icon"
                    variant="ghost"
                  >
                    <Trash2 />
                  </Button>
                  <span className="text-sm font-semibold tabular-nums">
                    {formatPrice(line_subtotal)}
                  </span>
                </div>
              </article>
            ))}
          </div>

          <aside className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
            <p className="font-heading text-xl tracking-tight">A little summary</p>
            <div className="mt-5 flex justify-between border-b border-border pb-4 text-sm">
              <span className="text-muted-foreground">Subtotal</span>
              <span className="font-semibold tabular-nums">
                {formatPrice(cart.subtotal)}
              </span>
            </div>
            <CouponEntry subtotal={cart.subtotal} coupon={coupon} />
            <p className="mt-4 text-xs leading-5 text-muted-foreground">
              Taxes and delivery aren’t calculated here. No order or payment will be submitted.
            </p>
            {cart.isAuthenticated ? (
              <Button
                className="mt-5 h-12 w-full rounded-full"
                disabled={!canCheckout}
                nativeButton={false}
                render={<Link href="/checkout" />}
              >
                {canCheckout ? "Continue to checkout" : "Resolve stock to continue"}
              </Button>
            ) : (
              <Button
                className="mt-5 h-12 w-full rounded-full"
                nativeButton={false}
                render={<Link href="/login" />}
              >
                Sign in to checkout
              </Button>
            )}
            <Link
              className="mt-5 flex items-center justify-center gap-2 text-sm font-medium text-muted-foreground transition hover:text-foreground"
              href="/products"
            >
              <ArrowLeft className="size-4" /> Keep looking around
            </Link>
            <div className="mt-6 rounded-2xl bg-muted/55 p-4">
              <p className="text-xs font-medium">
                {cart.isAuthenticated ? "Synced to your account" : "Saved on this device"}
              </p>
              <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                {cart.isAuthenticated
                    ? "Payment is not available yet. Orders are created as pending payment."
                    : "Sign in to sync your bag and place an order. Payment is not available yet."}
              </p>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
