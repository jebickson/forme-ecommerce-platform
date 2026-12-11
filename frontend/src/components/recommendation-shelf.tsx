"use client";

import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ProductCard } from "@/components/product-card";
import { ProductRail } from "@/components/product-grid";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";
import type { Product } from "@/lib/types";

type ProductList = { items: Product[]; personalized?: boolean; disabled?: boolean };

export function RecommendationShelf({
  mode = "home",
  productId,
  title,
  description,
}: {
  mode?: "home" | "recently-viewed" | "similar";
  productId?: string;
  title?: string;
  description?: string;
}) {
  const isClient = useIsClient();
  const user = useQuery(useCurrentUserQueryOptions());
  const queryClient = useQueryClient();
  const recorded = useRef(new Set<string>());
  const query = useQuery({
    queryKey: ["recommendations", mode, user.data?.id ?? "guest", productId],
    enabled: isClient && (mode !== "recently-viewed" || Boolean(user.data?.id)) && (mode !== "similar" || Boolean(productId)),
    staleTime: 60_000,
    queryFn: async (): Promise<ProductList> => {
      if (mode === "recently-viewed") return apiFetch<ProductList>("/api/recommendations/recently-viewed");
      if (mode === "similar") return apiFetch<ProductList>(`/api/recommendations/products/${encodeURIComponent(productId!)}/similar`);
      return apiFetch<ProductList>(user.data?.id ? "/api/recommendations/home" : "/api/recommendations/trending");
    },
  });

  useEffect(() => {
    const userId = user.data?.id;
    if (!userId || !query.data?.items.length || mode === "recently-viewed") return;
    for (const product of query.data.items) {
      const key = `${userId}:${mode}:${product.id}`;
      if (recorded.current.has(key)) continue;
      recorded.current.add(key);
      void apiFetch("/api/recommendations/activity", {
        method: "POST",
        body: JSON.stringify({ product_id: product.id, event_type: "impression" }),
      }).catch(() => undefined);
    }
  }, [mode, query.data, user.data?.id]);

  if (mode === "recently-viewed" && !user.data?.id) return null;
  if (query.isPending) {
    return <section className="page-container market-panel market-shelf my-4" aria-label="Loading recommendations"><div className="product-grid columns-4">{Array.from({ length: 4 }, (_, index) => <Skeleton className="aspect-[1.15] rounded-md" key={index} />)}</div></section>;
  }
  if (query.isError || !query.data?.items.length || query.data.disabled) return null;

  const heading = title ?? (mode === "recently-viewed" ? "Recently viewed" : mode === "similar" ? "Similar pieces" : user.data?.id ? "Recommended for you" : "Trending now");
  return (
    <div className="my-4 sm:my-5">
      <ProductRail title={heading} href={mode === "home" ? "/products" : undefined} action={mode === "recently-viewed" ? (
          <Button
            className="shrink-0 rounded-full"
            onClick={async () => {
              try {
                await apiFetch<void>("/api/recommendations/history", { method: "DELETE" });
                await queryClient.invalidateQueries({ queryKey: ["recommendations", "recently-viewed"] });
              } catch { /* History remains visible if the service is briefly offline. */ }
            }}
            variant="outline"
          ><X className="size-4" /> Clear history</Button>
        ) : null}>
      {description && <p className="mb-3 text-sm text-muted-foreground">{description}</p>}
      <div className="market-product-track">
        {query.data.items.slice(0, 8).map((product, index) => <ProductCard key={product.id} product={product} index={index} trackRecommendation={mode !== "recently-viewed"} />)}
      </div>
      </ProductRail>
    </div>
  );
}
