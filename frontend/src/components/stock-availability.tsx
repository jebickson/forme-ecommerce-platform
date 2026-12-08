"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellRing } from "lucide-react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import type { Product } from "@/lib/types";

type Stock = Pick<Product, "stock_quantity" | "low_stock_threshold">;

export function getStockStatus(product: Stock) {
  if (product.stock_quantity <= 0) return "out_of_stock";
  if (typeof product.low_stock_threshold === "number" && product.stock_quantity <= product.low_stock_threshold) {
    return "low_stock";
  }
  return "in_stock";
}

export function StockBadge({ product, className = "" }: { product: Stock; className?: string }) {
  const status = getStockStatus(product);
  return (
    <Badge
      className={`${status === "low_stock" ? "border-amber-500/35 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-200" : ""} ${className}`}
      variant={status === "out_of_stock" ? "outline" : "secondary"}
    >
      {status === "out_of_stock" ? "Out of stock" : status === "low_stock" ? "Low stock" : "In stock"}
    </Badge>
  );
}

type Subscription = { subscribed: boolean };

export function StockAlertButton({ product, compact = false, className = "" }: {
  product: Pick<Product, "id" | "name">;
  compact?: boolean;
  className?: string;
}) {
  const router = useRouter();
  const client = useQueryClient();
  const user = useQuery(useCurrentUserQueryOptions());
  const path = `/api/inventory/subscriptions/${encodeURIComponent(product.id)}`;
  const signIn = () => router.push(`/login?next=${encodeURIComponent(`/products/${product.id}`)}`);
  const queryKey = ["stock-alert", user.data?.id, product.id] as const;
  const subscription = useQuery({
    queryKey,
    queryFn: ({ signal }) => apiFetch<Subscription>(path, { signal, cache: "no-store" }),
    enabled: Boolean(user.data?.id),
    retry: false,
  });
  const save = useMutation({
    mutationFn: ({ remove }: { remove: boolean; accountId: string }) =>
      apiFetch<Subscription>(path, { method: remove ? "DELETE" : "POST" }),
    onSuccess: (result, { accountId }) => {
      client.setQueryData(["stock-alert", accountId, product.id], result);
      toast.success(result.subscribed ? "We’ll let you know when this item is back in stock." : "Stock alert cancelled.");
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 401) signIn();
      else toast.error(error.message);
    },
  });
  const selected = subscription.data?.subscribed === true;
  const busy = user.isPending || (Boolean(user.data) && subscription.isPending) || save.isPending;
  const Icon = selected ? BellRing : Bell;

  function toggle() {
    if (user.isError) {
      if (user.error instanceof ApiError && user.error.status === 401) signIn();
      else toast.error("We couldn’t check your account. Try again.");
    } else if (!user.data) {
      signIn();
    } else if (subscription.isError) {
      if (subscription.error instanceof ApiError && subscription.error.status === 401) signIn();
      else void subscription.refetch().then((current) => {
        if (current.isError) toast.error(current.error.message);
      });
    } else {
      save.mutate({ remove: selected, accountId: user.data.id });
    }
  }

  const label = selected ? "Cancel stock alert" : "Notify me";
  return (
    <Button
      aria-label={`${label} for ${product.name}`}
      aria-pressed={selected}
      className={className}
      disabled={busy}
      onClick={toggle}
      size={compact ? "icon" : "lg"}
      title={compact ? label : undefined}
      type="button"
      variant={compact ? "secondary" : "outline"}
    >
      <Icon aria-hidden="true" className="size-4" />
      {!compact && (save.isPending ? "Saving…" : label)}
    </Button>
  );
}
