"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Package2, ShoppingCart, Truck, Zap } from "lucide-react";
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
import { RatingLabel } from "@/components/rating-label";
import { useCart } from "@/lib/use-cart";
import { useIsClient } from "@/lib/use-is-client";

export function ProductExperience({ productId }: { productId: string }) {
  const router = useRouter();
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
  const imageUrl = productImageSrc(item.image_urls[selectedImage] ?? "", item.id);
  const inStock = getStockStatus(item) !== "out_of_stock";
  const inBag = items.find((line) => line.product.id === item.id)?.quantity ?? 0;
  const atLimit = inBag >= item.stock_quantity;
  const addToBag = async (checkout = false) => {
    try {
      if ((!checkout || inBag === 0) && !await addItem(item)) return;
      if (checkout) router.push("/checkout");
      else toast.success(`${item.name} added to your bag.`);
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
      <div className="page-container py-5 sm:py-7">
        <Link
          className="mb-3 inline-flex min-h-9 items-center gap-2 text-sm font-medium text-muted-foreground transition hover:text-primary"
          href="/products"
        >
          <ArrowLeft className="size-4" /> All products
        </Link>
        <div className="market-panel grid items-start gap-5 p-3 sm:p-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:gap-8 lg:p-6">
          <div className="min-w-0">
            <div className={`product-art art-${item.id.charCodeAt(0) % 4} relative aspect-[1.15] overflow-hidden rounded-lg`}>
              {imageUrl && !imageFailed ? (
                <Image
                  alt={item.name}
                  className="object-contain"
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
              <FavoriteButton className="absolute right-3 top-3" id={item.id} name={item.name} />
            </div>
              {item.image_urls.length > 1 && (
                <div className="mt-2 flex gap-2 overflow-x-auto py-1" aria-label="Product gallery thumbnails">
                  {item.image_urls.map((url, index) => (
                    <button
                      aria-label={`View product image ${index + 1}`}
                      aria-pressed={selectedImage === index}
                      className={`relative size-14 shrink-0 overflow-hidden rounded-md border-2 bg-muted ${selectedImage === index ? "border-primary" : "border-border"}`}
                      key={`${url}-${index}`}
                      onClick={() => {
                        setSelectedImage(index);
                        setImageFailed(false);
                      }}
                      type="button"
                    >{productImageSrc(url, item.id) && <Image alt="" fill className="object-cover" sizes="56px" src={productImageSrc(url, item.id)} unoptimized={!productImageSrc(url, item.id).startsWith("/product-images/")} />}</button>
                  ))}
                </div>
              )}
          </div>

          <div className="min-w-0 px-1 py-1">
            {category.data && (
              <Link className="mb-2 inline-block text-xs font-semibold text-primary hover:underline" href={`/categories/${category.data.id}`}>
                {category.data.name}
              </Link>
            )}
            <h1 className="text-2xl font-bold tracking-tight break-words sm:text-3xl lg:text-4xl">
              {item.name}
            </h1>
            <div className="my-3"><RatingLabel id={item.id} average={item.rating_average} count={item.rating_count} /></div>
            <div className="flex flex-wrap items-baseline gap-2">
              <p className="text-3xl font-bold tracking-tight tabular-nums">{formatPrice(item.price)}</p>
              {item.compare_at_price && Number(item.compare_at_price) > Number(item.price) && <span className="text-sm text-muted-foreground line-through">{formatPrice(item.compare_at_price)}</span>}
            </div>
            <div className="mt-3 flex items-center gap-2 text-sm">
              <StockBadge product={item} />
              {inStock && (
                <span><strong className="font-medium">{item.stock_quantity}</strong> available</span>
              )}
            </div>
            {inStock ? <div className="market-purchase market-purchase-fixed mt-5">
              <Button
                className="h-11 min-w-0 rounded-md px-1 text-xs sm:px-3 sm:text-sm"
                disabled={atLimit || isAdding}
                onClick={() => void addToBag()}
              >
                <ShoppingCart aria-hidden="true" className="size-4" />
                {atLimit ? "Stock limit reached" : "Add to cart"}
              </Button>
              <Button className="market-buy-now h-11 min-w-0 rounded-md px-1 text-xs sm:px-3 sm:text-sm" disabled={isAdding} onClick={() => void addToBag(true)}><Zap aria-hidden="true" className="size-4" /> Buy now</Button>
            </div> : <StockAlertButton className="mt-5 h-11 w-full rounded-md sm:w-auto" product={item} />}
            <section className="mt-5 flex gap-3 rounded-md bg-muted p-3" aria-label="Delivery information">
              <Truck aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-primary" />
              <div><h2 className="text-sm font-semibold">Delivery</h2><p className="mt-1 text-xs leading-5 text-muted-foreground">Enter your shipping address at checkout. Track the shipment from My Orders once it’s dispatched.</p></div>
            </section>
            {item.description && <section className="mt-5 border-t border-border pt-4"><h2 className="mb-1.5 text-base font-bold">Product description</h2><p className="whitespace-pre-line text-sm leading-6 text-muted-foreground">{item.description}</p></section>}
            <section className="mt-5 border-t border-border pt-4">
              <h2 className="mb-2 text-base font-bold">Specifications</h2>
              <dl className="overflow-hidden rounded-md border border-border text-sm">
                {[["SKU", item.sku], ...Object.entries(item.attributes ?? {})].map(([key, value]) => <div className="grid grid-cols-[minmax(0,0.75fr)_minmax(0,1fr)] gap-2 border-b border-border px-3 py-2 last:border-b-0 even:bg-muted/55" key={key}><dt className="font-medium break-words capitalize">{key.replaceAll("_", " ")}</dt><dd className="break-words text-muted-foreground">{value}</dd></div>)}
              </dl>
            </section>
          </div>
        </div>
      </div>

      <ProductReviews key={item.id} id={item.id} />
      <FrequentlyBoughtTogether productId={item.id} />
      <RecommendationShelf mode="similar" productId={item.id} title="Related products" />
      <RecommendationShelf mode="home" title="You may also like" />
      <RecommendationShelf mode="recently-viewed" />
    </>
  );
}
