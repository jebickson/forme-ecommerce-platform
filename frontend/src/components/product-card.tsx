"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, Check, Package2, Plus } from "lucide-react";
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
  const imageUrl = productImageSrc(product.image_urls[0] ?? "");
  const stockStatus = getStockStatus(product);
  const inStock = stockStatus !== "out_of_stock";
  const atLimit = (items.find((line) => line.product.id === product.id)?.quantity ?? 0) >= product.stock_quantity;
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
    <article className="group min-w-0">
      <div className={`product-art art-${index % 4} relative aspect-[0.88] overflow-hidden rounded-[22px]`}>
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
            className="object-cover transition duration-700 group-hover:scale-[1.045]"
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
        <div className="pointer-events-none absolute left-3 top-3 z-20">
          <StockBadge product={product} className="shadow-sm backdrop-blur" />
        </div>
        {showActions && <FavoriteButton id={product.id} name={product.name} className="absolute right-3 top-3 z-20" />}
        {showActions && inStock && (
          <Button
            aria-label={`Add ${product.name} to bag`}
            className="absolute bottom-3 right-3 z-20 size-10 rounded-full bg-background shadow-md transition duration-300 hover:bg-primary hover:text-primary-foreground sm:translate-y-2 sm:opacity-0 sm:group-hover:translate-y-0 sm:group-hover:opacity-100"
            onClick={() => void added()}
            disabled={isAdding || atLimit}
            size="icon"
            variant="secondary"
          >
            <Plus aria-hidden="true" />
          </Button>
        )}
        {showActions && !inStock && (
          <StockAlertButton className="absolute bottom-3 right-3 z-20 size-10 rounded-full bg-background shadow-md" compact product={product} />
        )}
        <Link
          aria-label={`See details for ${product.name}`}
          className="absolute bottom-3 left-3 z-20 inline-flex size-10 items-center justify-center rounded-full bg-background/90 shadow-sm backdrop-blur transition hover:bg-background"
          href={`/products/${product.id}`}
          prefetch={false}
        >
          <ArrowUpRight aria-hidden="true" className="size-4" />
        </Link>
      </div>
      <div className="flex items-start justify-between gap-3 px-0.5 pt-4">
        <div className="min-w-0">
          <Link
            className="line-clamp-1 text-sm font-medium tracking-[-0.01em] transition-colors hover:text-primary sm:text-base"
            href={`/products/${product.id}`}
            prefetch={false}
            onClick={trackClick}
          >
            {product.name}
          </Link>
          <p className="mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground">
            {inStock ? (
              <>
                <Check aria-hidden="true" className="size-3.5 text-primary" />
                {product.stock_quantity} available
              </>
            ) : (
              "Currently unavailable"
            )}
          </p>
          <RatingLabel id={product.id} average={product.rating_average} count={product.rating_count} />
        </div>
        <span className="shrink-0 pt-0.5 text-right text-sm font-semibold tabular-nums">
          {formatPrice(product.price)}
          {product.compare_at_price && Number(product.compare_at_price) > Number(product.price) && (
            <span className="ml-1.5 text-xs font-normal text-muted-foreground line-through">{formatPrice(product.compare_at_price)}</span>
          )}
        </span>
      </div>
    </article>
  );
}
