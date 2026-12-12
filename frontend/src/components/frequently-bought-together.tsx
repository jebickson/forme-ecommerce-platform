"use client";

import Image from "next/image";
import { useQuery } from "@tanstack/react-query";
import { LoaderCircle, Package2, Plus, Sparkles } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { productImageSrc } from "@/lib/product-image";
import type { Product } from "@/lib/types";
import { useCart } from "@/lib/use-cart";
import { useIsClient } from "@/lib/use-is-client";

type BundleItem = { product: Product; orders: number };

export function FrequentlyBoughtTogether({ productId }: { productId: string }) {
  const isClient = useIsClient();
  const [adding, setAdding] = useState(false);
  const { addItem } = useCart();
  const query = useQuery({
    queryKey: ["recommendations", "frequently-bought", productId],
    queryFn: () => apiFetch<{ items: BundleItem[] }>(`/api/recommendations/products/${encodeURIComponent(productId)}/frequently-bought-together`),
    enabled: isClient,
    staleTime: 5 * 60_000,
  });

  if (query.isPending) return <section className="page-container py-10"><Skeleton className="h-48 rounded-[24px]" /></section>;
  if (query.isError || !query.data.items.length) return null;

  const available = query.data.items.filter(({ product }) => product.stock_quantity > 0);
  async function addAll() {
    if (adding || !available.length) return;
    setAdding(true);
    let added = 0;
    try {
      for (const item of available) {
        if (await addItem(item.product)) added += 1;
      }
      if (added === available.length) toast.success(`${added} often-paired items added to your bag.`);
      else if (added) toast.warning(`${added} items were added. Check stock for the remaining items.`);
      else toast.error("Those items couldn’t be added to your bag.");
    } catch (error) {
      if (added) toast.warning(`${added} items were added. ${error instanceof ApiError ? error.message : "Check your bag before retrying."}`);
      else toast.error(error instanceof ApiError ? error.message : "Those items couldn’t be added to your bag.");
    } finally {
      setAdding(false);
    }
  }

  return (
    <section className="page-container py-10 sm:py-14">
      <div className="rounded-[28px] border border-border bg-card p-5 sm:p-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="eyebrow mb-2 inline-flex items-center gap-1.5"><Sparkles className="size-3.5" /> From real orders</p>
            <h2 className="font-heading text-3xl tracking-tight">Frequently bought together</h2>
            <p className="mt-2 text-sm text-muted-foreground">A selection based on products customers purchased in the same order.</p>
          </div>
          <Button className="rounded-full" disabled={!available.length || adding} onClick={() => void addAll()}>
            {adding ? <LoaderCircle className="size-4 animate-spin" /> : <Plus className="size-4" />}
            Add all to bag
          </Button>
        </div>
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {query.data.items.map(({ product }) => (
            <article className="flex min-w-0 items-center gap-3 rounded-2xl bg-muted/50 p-3" key={product.id}>
              <div className="relative flex size-16 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-background">
                {productImageSrc(product.image_urls[0] ?? "", product.id) ? <Image alt="" className="object-cover" fill sizes="64px" src={productImageSrc(product.image_urls[0] ?? "", product.id)} unoptimized /> : <Package2 aria-hidden="true" className="size-7 text-primary/45" />}
              </div>
              <div className="min-w-0">
                <p className="line-clamp-2 text-sm font-medium">{product.name}</p>
                <p className="mt-1 text-xs tabular-nums text-muted-foreground">{formatPrice(product.price)}</p>
                <p className="mt-1 text-[11px] text-muted-foreground">{product.stock_quantity > 0 ? "In stock" : "Out of stock"}</p>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
