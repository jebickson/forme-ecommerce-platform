"use client";

import Image from "next/image";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check, Package2, Plus, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { RecommendationShelf } from "@/components/recommendation-shelf";
import { FrequentlyBoughtTogether } from "@/components/frequently-bought-together";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getStockStatus, StockAlertButton, StockBadge } from "@/components/stock-availability";
import { ApiError, apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { productImageSrc } from "@/lib/product-image";
import type { Category, Product } from "@/lib/types";
import { FavoriteButton } from "@/components/wishlist-controls";
import { ProductReviews } from "@/components/reviews";
import { useCart } from "@/lib/use-cart";
import { useIsClient } from "@/lib/use-is-client";

export function ProductExperience({ productId }: { productId: string }) {
  const isClient = useIsClient();
  const product = useQuery({
    queryKey: ["product", productId],
    queryFn: () => apiFetch<Product>(`/api/products/${encodeURIComponent(productId)}`),
    retry: false,
    enabled: isClient,
    refetchInterval: 15_000,
  });
  const user = useQuery(useCurrentUserQueryOptions());
  const category = useQuery({
    queryKey: ["category", product.data?.category_id],
    queryFn: () =>
      apiFetch<Category>(
        `/api/categories/${encodeURIComponent(product.data!.category_id!)}`,
      ),
    enabled: isClient && Boolean(product.data?.category_id),
    retry: false,
  });
  const [selectedImage, setSelectedImage] = useState(0);
  const [imageFailed, setImageFailed] = useState(false);
  const { addItem, isAdding, items } = useCart();

  useEffect(() => {
    if (product.data?.id && user.data?.id) {
      void apiFetch("/api/recommendations/activity", {
        method: "POST",
        body: JSON.stringify({ product_id: product.data.id, event_type: "view" }),
      }).catch(() => undefined);
    }
  }, [product.data?.id, user.data?.id]);

  if (product.isPending) {
    return (
      <div className="page-container grid gap-10 py-10 md:grid-cols-2 md:py-16">
        <Skeleton className="aspect-square rounded-[28px]" />
        <div className="space-y-5 py-5">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-12 w-4/5" />
          <Skeleton className="h-6 w-32" />
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-12 w-44" />
        </div>
      </div>
    );
  }

  if (product.isError) {
    return (
      <div className="page-container py-12">
        <EmptyState
          action={
            <Button
              nativeButton={false}
              render={<Link href="/products" />}
              variant="outline"
            >
              Browse the collection
            </Button>
          }
          description={product.error.message}
          error
          title="We couldn’t find that piece"
        />
      </div>
    );
  }

  const item = product.data;
  const imageUrl = productImageSrc(item.image_urls[selectedImage] ?? "");
  const inStock = getStockStatus(item) !== "out_of_stock";
  const inBag = items.find((line) => line.product.id === item.id)?.quantity ?? 0;
  const atLimit = inBag >= item.stock_quantity;
  const addToBag = async () => {
    try {
      if (!await addItem(item)) return;
      toast.success(`${item.name} added to your bag.`);
    } catch (error) {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "We couldn’t add this piece to your bag.",
      );
    }
  };

  return (
    <>
      <div className="page-container py-8 sm:py-12">
        <Link
          className="mb-6 inline-flex items-center gap-2 text-xs font-medium text-muted-foreground transition hover:text-foreground"
          href="/products"
        >
          <ArrowLeft className="size-4" /> Back to the collection
        </Link>
        <div className="grid gap-8 lg:grid-cols-[1.05fr_0.95fr] lg:gap-16">
          <div>
            <div className={`product-art art-${item.id.charCodeAt(0) % 4} relative aspect-[0.94] overflow-hidden rounded-[28px]`}>
              {imageUrl && !imageFailed ? (
                <Image
                  alt={item.name}
                  className="object-cover"
                  fill
                  onError={() => setImageFailed(true)}
                  preload={selectedImage === 0}
                  sizes="(max-width: 1024px) 100vw, 55vw"
                  src={imageUrl}
                  unoptimized={!imageUrl.startsWith("/product-images/")}
                />
              ) : (
                <div className="absolute inset-0 flex items-center justify-center">
                  <Package2 className="size-28 text-primary/35" strokeWidth={0.75} />
                </div>
              )}
              {item.image_urls.length > 1 && (
                <div className="absolute inset-x-4 bottom-4 flex justify-center gap-2">
                  {item.image_urls.map((url, index) => (
                    <button
                      aria-label={`View product image ${index + 1}`}
                      aria-pressed={selectedImage === index}
                      className={`size-2.5 rounded-full border border-foreground/30 ${selectedImage === index ? "bg-primary" : "bg-background/80"}`}
                      key={`${url}-${index}`}
                      onClick={() => {
                        setSelectedImage(index);
                        setImageFailed(false);
                      }}
                      type="button"
                    />
                  ))}
                </div>
              )}
            </div>
            <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="size-3.5 text-primary" />
                A thoughtful addition to your everyday
              </span>
              <span>SKU {item.sku}</span>
            </div>
          </div>

          <div className="flex flex-col justify-center py-2 lg:py-8">
            {category.data && (
              <Link className="eyebrow mb-4 hover:underline" href={`/categories/${category.data.id}`}>
                {category.data.name}
              </Link>
            )}
            <h1 className="font-heading text-4xl leading-[1.06] tracking-[-0.055em] sm:text-5xl">
              {item.name}
            </h1>
            <FavoriteButton id={item.id} name={item.name} />
            <p className="mt-5 text-2xl font-medium tracking-tight tabular-nums">
              {formatPrice(item.price)}
            </p>
            <div className="my-6 h-px bg-border" />
            <p className="max-w-xl whitespace-pre-line text-sm leading-7 text-muted-foreground">
              {item.description || "A considered piece, selected to bring lasting function and quiet character to your everyday."}
            </p>
            <div className="mt-7 flex items-center gap-2 text-sm">
              <StockBadge product={item} />
              {inStock && (
                <span><strong className="font-medium">{item.stock_quantity}</strong> available</span>
              )}
            </div>
            {inStock ? (
              <Button
                className="mt-5 h-12 w-full rounded-full sm:w-auto sm:min-w-56"
                disabled={atLimit || isAdding}
                onClick={() => void addToBag()}
              >
                <Plus className="size-4" />
                {atLimit ? "All available stock is in your bag" : "Add to your bag"}
              </Button>
            ) : (
              <StockAlertButton className="mt-5 h-12 w-full rounded-full sm:w-auto sm:min-w-56" product={item} />
            )}
            <div className="mt-8 grid grid-cols-2 gap-3">
              <div className="rounded-2xl bg-muted/55 p-4">
                <p className="text-xs font-medium">Made for everyday</p>
                <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                  Useful forms, chosen to feel right at home.
                </p>
              </div>
              <div className="rounded-2xl bg-muted/55 p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium">
                  <Check className="size-3.5 text-primary" /> Stock checked live
                </p>
                <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                  Availability comes from the current product catalogue.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      <ProductReviews key={item.id} id={item.id} />
      <FrequentlyBoughtTogether productId={item.id} />
      <RecommendationShelf mode="similar" productId={item.id} title="Similar pieces" description="Find considered pieces with details and materials in common." />
      <RecommendationShelf mode="home" title="You may also like" />
      <RecommendationShelf mode="recently-viewed" />
    </>
  );
}
