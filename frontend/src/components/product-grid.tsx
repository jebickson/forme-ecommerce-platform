"use client";

import { useQuery } from "@tanstack/react-query";

import { EmptyState } from "@/components/empty-state";
import { ProductCard } from "@/components/product-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getProducts } from "@/lib/api";
import type { ProductFilters } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

export function ProductGrid({
  filters,
  emptyTitle = "Nothing in the collection just yet",
  emptyDescription = "Check back soon for considered pieces made for everyday living.",
  columns = 4,
}: {
  filters?: ProductFilters;
  emptyTitle?: string;
  emptyDescription?: string;
  columns?: 2 | 3 | 4;
}) {
  const isClient = useIsClient();
  const query = useQuery({
    queryKey: ["products", filters ?? {}],
    queryFn: ({ signal }) => getProducts(filters, signal),
    enabled: isClient,
    refetchOnWindowFocus: true,
  });

  if (query.isPending) {
    return (
      <div className={`product-grid columns-${columns}`}>
        {Array.from({ length: Math.min(filters?.limit ?? 8, 8) }, (_, index) => (
          <div className="space-y-4" key={index}>
            <Skeleton className="aspect-[0.88] rounded-[22px]" />
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-3 w-1/2" />
          </div>
        ))}
      </div>
    );
  }

  if (query.isError) {
    return (
      <EmptyState
        action={
          <Button onClick={() => void query.refetch()} variant="outline">
            Try again
          </Button>
        }
        description={query.error.message}
        error
        title="We couldn’t load the collection"
      />
    );
  }

  if (query.data.items.length === 0) {
    return (
      <EmptyState
        description={emptyDescription}
        title={emptyTitle}
      />
    );
  }

  return (
    <div className={`product-grid columns-${columns}`}>
      {query.data.items.map((product, index) => (
        <ProductCard index={index} key={product.id} product={product} />
      ))}
    </div>
  );
}
