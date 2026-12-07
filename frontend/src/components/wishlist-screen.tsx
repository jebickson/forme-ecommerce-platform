"use client";

import { useQuery } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { ProductCard } from "@/components/product-card";
import { Button } from "@/components/ui/button";
import { ApiError, apiFetch } from "@/lib/api";
import { useCart } from "@/lib/use-cart";
import { useWishlist } from "@/lib/use-wishlist";
import type { Product } from "@/lib/types";

function SavedProduct({ id }: { id: string }) {
  const { addItem, isAuthenticated } = useCart();
  const { save } = useWishlist();
  const [busy, setBusy] = useState(false);
  const product = useQuery({
    queryKey: ["wishlist-product", id],
    queryFn: async () => {
      try {
        return await apiFetch<Product>(`/api/products/${id}`);
      } catch (error) {
        if (error instanceof ApiError && (error.status === 404 || error.status === 410)) return null;
        throw error;
      }
    },
  });

  async function update(move: boolean) {
    setBusy(true);
    let added = false;
    try {
      if (move && product.data) {
        if (!isAuthenticated) throw new Error("Sign in to move this item.");
        if (!await addItem(product.data)) return;
        added = true;
      }
      await save(id, false);
      toast.success(move ? "Moved to your bag." : "Removed from your wishlist.");
    } catch (error) {
      toast.error(added ? "Added to your bag, but still saved. Use Remove to clear it." :
        error instanceof Error ? error.message : "Could not update your wishlist.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      {product.isPending ? <p role="status">Loading product…</p> :
        product.isError ? <Button variant="outline" onClick={() => void product.refetch()}>Retry product</Button> :
        product.data ? <ProductCard product={product.data} showActions={false} /> :
        <p className="rounded-2xl bg-muted p-5">This product is no longer available.</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || !product.data || product.data.stock_quantity <= 0} onClick={() => void update(true)}>
          {busy ? "Updating…" : product.data?.stock_quantity === 0 ? "Out of stock" : "Move to bag"}
        </Button>
        <Button variant="ghost" disabled={busy} onClick={() => void update(false)}>Remove</Button>
      </div>
    </div>
  );
}

export function WishlistScreen() {
  const { user, ids, query } = useWishlist();
  const router = useRouter();
  useEffect(() => {
    if (user.isSuccess && user.data === null) router.replace("/login?next=%2Fwishlist");
  }, [router, user.data, user.isSuccess]);
  return (
    <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8">
      <h1 className="font-heading text-5xl tracking-tight">Your wishlist</h1>
      {user.isPending || (user.data && query.isPending) ? <p className="mt-6" role="status">Loading wishlist…</p> :
        !user.data ? <Link className="mt-6 inline-block text-primary underline" href="/login?next=%2Fwishlist">Sign in to view your wishlist</Link> :
        query.isError && !ids ? <Button className="mt-6" variant="outline" onClick={() => void query.refetch()}>Retry wishlist</Button> :
        ids?.length ? <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {ids.map((id) => <SavedProduct id={id} key={id} />)}
        </div> :
        <div className="mt-8 flex flex-col items-center gap-5 rounded-3xl bg-muted/50 px-6 py-20 text-center">
          <Heart aria-hidden="true" className="size-12 text-primary" strokeWidth={1.25} />
          <h2 className="font-heading text-3xl">A place for your favorites</h2>
          <p className="text-muted-foreground">Tap the heart on pieces you love to save them here.</p>
          <Link href="/products" className="rounded-full bg-primary px-5 py-3 text-primary-foreground">Explore the collection</Link>
        </div>}
    </section>
  );
}
