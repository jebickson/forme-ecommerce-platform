"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, LoaderCircle, MapPin, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ApiError,
  createAddress,
  createOrder,
  getAddresses,
  useCurrentUserQueryOptions,
} from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { shippingAddressSchema, type ShippingAddressValues } from "@/lib/schemas";
import { useCart } from "@/lib/use-cart";
import type { ShippingAddress } from "@/lib/types";

const addressFields = [
  { name: "recipient_name", label: "Recipient name", autoComplete: "name" },
  { name: "phone", label: "Phone number", autoComplete: "tel" },
  { name: "address_line1", label: "Address line 1", autoComplete: "address-line1" },
  { name: "address_line2", label: "Address line 2 (optional)", autoComplete: "address-line2" },
  { name: "city", label: "City", autoComplete: "address-level2" },
  { name: "state", label: "State", autoComplete: "address-level1" },
  { name: "postal_code", label: "Postal code", autoComplete: "postal-code" },
  { name: "country", label: "Country", autoComplete: "country-name" },
] as const;

function getIdempotencyKey(): string {
  const keyName = "forme-checkout-idempotency-key";
  const existing = sessionStorage.getItem(keyName);
  if (existing) return existing;
  const key = crypto.randomUUID();
  sessionStorage.setItem(keyName, key);
  return key;
}

function AddressCard({
  address,
  selected,
  onSelect,
}: {
  address: ShippingAddress;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      aria-pressed={selected}
      className={`w-full rounded-2xl border p-4 text-left transition ${
        selected
          ? "border-primary bg-primary/5 ring-2 ring-primary/15"
          : "border-border bg-background hover:border-primary/40"
      }`}
      onClick={onSelect}
      type="button"
    >
      <span className="flex items-start gap-3">
        <MapPin className="mt-0.5 size-4 shrink-0 text-primary" />
        <span className="min-w-0">
          <span className="block font-medium">{address.recipient_name}</span>
          <span className="mt-1 block text-sm leading-6 text-muted-foreground">
            {address.address_line1}
            {address.address_line2 ? `, ${address.address_line2}` : ""}
            <br />
            {address.city}, {address.state} {address.postal_code}
            <br />
            {address.country} · {address.phone}
          </span>
          {address.is_default && (
            <span className="mt-2 inline-block text-[11px] font-medium text-primary">
              Default address
            </span>
          )}
        </span>
      </span>
    </button>
  );
}

export default function CheckoutPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const userQuery = useQuery(useCurrentUserQueryOptions());
  const cart = useCart();
  const [selectedAddress, setSelectedAddress] = useState<string | null>(null);
  const addressesQuery = useQuery({
    queryKey: ["addresses", userQuery.data?.id],
    queryFn: getAddresses,
    enabled: Boolean(userQuery.data?.id),
    retry: false,
  });
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ShippingAddressValues>({
    resolver: zodResolver(shippingAddressSchema),
    defaultValues: {
      recipient_name: "",
      phone: "",
      address_line1: "",
      address_line2: "",
      city: "",
      state: "",
      postal_code: "",
      country: "India",
      is_default: true,
    },
  });

  const savedAddresses = addressesQuery.data ?? [];
  const defaultAddressId =
    savedAddresses.find((address) => address.is_default)?.id ??
    savedAddresses[0]?.id;
  const activeAddress = selectedAddress ?? defaultAddressId ?? "new";

  async function submitCheckout(values: ShippingAddressValues) {
    try {
      let addressId = activeAddress;
      if (activeAddress === "new") {
        const address = await createAddress(values);
        addressId = address.id;
        setSelectedAddress(address.id);
        await queryClient.invalidateQueries({ queryKey: ["addresses"] });
      }
      const result = await createOrder(addressId, getIdempotencyKey());
      if (result.cart_cleared) {
        sessionStorage.removeItem("forme-checkout-idempotency-key");
      }
      await queryClient.invalidateQueries({ queryKey: ["cart"] });
      if (!result.cart_cleared) {
        toast.warning("Your order is confirmed, but the shopping bag could not be cleared.");
      } else {
        toast.success("Your order is confirmed and awaiting payment.");
      }
      router.push(`/orders/${result.order.id}`);
    } catch (error) {
      if (
        error instanceof ApiError &&
        [404, 409, 422].includes(error.status)
      ) {
        sessionStorage.removeItem("forme-checkout-idempotency-key");
      }
      toast.error(
        error instanceof ApiError
          ? error.message
          : "We couldn’t place your order. You can safely retry.",
      );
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

  const unavailable = cart.items.some(
    ({ product, quantity, is_available }) =>
      !is_available || quantity > product.stock_quantity,
  );

  return (
    <div className="page-container py-10 sm:py-14">
      <SectionHeading
        description="Review your delivery details and order summary. Payment is not available yet."
        eyebrow="The final details"
        title="Checkout"
      />
      <div className="grid gap-8 lg:grid-cols-[1fr_360px] lg:items-start">
        <form
          className="space-y-6"
          noValidate
          onSubmit={handleSubmit(submitCheckout)}
        >
          <section className="rounded-[24px] border border-border bg-card p-5 sm:p-7">
            <div className="flex items-end justify-between gap-4">
              <div>
                <p className="eyebrow">01 · Delivery</p>
                <h2 className="mt-2 font-heading text-2xl tracking-tight">
                  Shipping address
                </h2>
              </div>
              {savedAddresses.length ? (
                <button
                  className="text-xs font-medium text-primary hover:underline"
                  onClick={() =>
                    setSelectedAddress((value) =>
                      value === "new" ? defaultAddressId ?? "new" : "new",
                    )
                  }
                  type="button"
                >
                  {activeAddress === "new" ? "Use a saved address" : "Add a new address"}
                </button>
              ) : null}
            </div>

            {addressesQuery.isError && (
              <p className="mt-4 rounded-xl bg-destructive/10 p-3 text-sm text-destructive">
                Saved addresses could not be loaded. You can still enter a new one.
              </p>
            )}

            {activeAddress !== "new" && savedAddresses.length ? (
              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                {savedAddresses.map((address) => (
                  <AddressCard
                    address={address}
                    key={address.id}
                    onSelect={() => setSelectedAddress(address.id)}
                    selected={activeAddress === address.id}
                  />
                ))}
              </div>
            ) : (
              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                {addressFields.map((field) => (
                  <div
                    className={field.name === "address_line1" || field.name === "address_line2" ? "sm:col-span-2" : ""}
                    key={field.name}
                  >
                    <label className="form-label" htmlFor={field.name}>
                      {field.label}
                    </label>
                    <Input
                      autoComplete={field.autoComplete}
                      className="h-11 rounded-xl bg-background"
                      id={field.name}
                      {...register(field.name)}
                    />
                    {errors[field.name]?.message && (
                      <p className="field-error">{errors[field.name]?.message}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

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
            disabled={isSubmitting || unavailable}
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

        <aside className="rounded-[24px] border border-border bg-card p-5 sm:p-6 lg:sticky lg:top-32">
          <p className="font-heading text-xl tracking-tight">Order summary</p>
          <div className="mt-5 flex justify-between border-b border-border pb-4 text-sm">
            <span className="text-muted-foreground">Subtotal</span>
            <span className="font-semibold tabular-nums">{formatPrice(cart.subtotal)}</span>
          </div>
          <p className="mt-4 text-xs leading-5 text-muted-foreground">
            Delivery and taxes are not calculated. Inventory is reserved briefly after order confirmation.
          </p>
          <div className="mt-5 flex gap-2 rounded-xl bg-muted/55 p-3 text-xs leading-5 text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />
            No payment will be captured. Your order will remain pending payment until a Payment Service is available.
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
