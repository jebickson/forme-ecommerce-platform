"use client";

import Image from "next/image";
import Link from "next/link";
import { Check, Package2, ShoppingCart } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { FavoriteButton } from "@/components/wishlist-controls";
import { RatingLabel } from "@/components/rating-label";
import { Button } from "@/components/ui/button";
import { getStockStatus, StockAlertButton, StockBadge } from "@/components/stock-availability";
import { ApiError, apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { productImageSrc } from "@/lib/product-image";
import { useCart } from "@/lib/use-cart";
import type { Product } from "@/lib/types";

export function ProductCard({ product, index = 0, showActions = true, trackRecommendation = false }: { product: Product; index?: number; showActions?: boolean; trackRecommendation?: boolean }) {
  const [imageFailed, setImageFailed] = useState(false);
  const { addItem, isAdding, items } = useCart();
  const imageUrl = productImageSrc(product.image_urls[0] ?? "", product.id);
  const stockStatus = getStockStatus(product);
  const inStock = stockStatus !== "out_of_stock";
  const atLimit = (items.find((line) => line.product.id === product.id)?.quantity ?? 0) >= product.stock_quantity;
  const original = Number(product.compare_at_price);
  const current = Number(product.price);
  const hasDiscount = original > current && current >= 0;
  const percentOff = hasDiscount ? Math.floor((1 - current / original) * 100) : 0;
  const added = async () => {
    try {
      if (!await addItem(product)) return;
      toast.success(`${product.name} added to your bag.`);
    } catch (error) {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "We couldn’t add this piece to your bag.",
      );
    }
  };
  const trackClick = () => {
    if (typeof window !== "undefined") {
      const query = new URLSearchParams(window.location.search).get("q")?.trim();
      if (query) {
        void apiFetch("/api/search/click", {
          method: "POST",
          body: JSON.stringify({ query, product_id: product.id }),
        }).catch(() => undefined);
      }
    }
    if (trackRecommendation) {
      void apiFetch("/api/recommendations/activity", {
        method: "POST",
        body: JSON.stringify({ product_id: product.id, event_type: "click" }),
      }).catch(() => undefined);
    }
  };

  return (
    <article className="market-product-card group flex min-w-0 flex-col">
      <div className={`product-art art-${index % 4} relative aspect-[1.15] overflow-hidden rounded-md`}>
        <Link
          aria-label={`View ${product.name}`}
          className="absolute inset-0 z-10"
          href={`/products/${product.id}`}
          prefetch={false}
          onClick={trackClick}
        />
        {imageUrl && !imageFailed ? (
          <Image
            alt={product.name}
            className="object-cover transition duration-300 group-hover:scale-[1.035]"
            fill
            onError={() => setImageFailed(true)}
            sizes="(max-width: 640px) 48vw, (max-width: 1024px) 33vw, 25vw"
            src={imageUrl}
            unoptimized={!imageUrl.startsWith("/product-images/")}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center">
            <Package2
              aria-hidden="true"
              className="size-20 text-primary/35 transition duration-500 group-hover:scale-110 group-hover:text-primary/55"
              strokeWidth={0.8}
            />
          </div>
        )}
        <div className="pointer-events-none absolute left-1.5 top-2 z-20 sm:left-2">
          <StockBadge product={product} className="shadow-sm backdrop-blur" />
        </div>
        {showActions && <FavoriteButton id={product.id} name={product.name} className="absolute right-1.5 top-1.5 z-20" />}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1 px-0.5 pt-2.5">
        <Link className="line-clamp-2 min-h-9 text-sm font-semibold leading-[1.28] hover:text-primary" href={`/products/${product.id}`} prefetch={false} onClick={trackClick}>
          {product.name}
        </Link>
        <RatingLabel id={product.id} average={product.rating_average} count={product.rating_count} />
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm font-bold tabular-nums sm:text-base">
          <span>{formatPrice(product.price)}</span>
          {hasDiscount && <span className="text-xs font-normal text-muted-foreground line-through">{formatPrice(product.compare_at_price!)}</span>}
          {percentOff > 0 && <span className="market-positive text-xs font-semibold">{percentOff}% off</span>}
        </div>
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          {inStock ? <><Check aria-hidden="true" className="market-positive size-3.5" />{product.stock_quantity} available</> : "Currently unavailable"}
        </p>
      </div>
      <div className="mt-3">
        {showActions && inStock && (
          <Button
            aria-label={`Add ${product.name} to bag`}
            className="min-h-10 w-full justify-center rounded-md text-xs font-semibold hover:border-primary hover:text-primary"
            onClick={() => void added()}
            disabled={isAdding || atLimit}
            size="sm"
            variant="outline"
          >
            <ShoppingCart aria-hidden="true" className="size-4" /> {atLimit ? "In cart" : "Add to cart"}
          </Button>
        )}
        {showActions && !inStock && (
          <StockAlertButton className="h-10 w-full rounded-md text-xs" product={product} />
        )}
      </div>
    </article>
  );
}
