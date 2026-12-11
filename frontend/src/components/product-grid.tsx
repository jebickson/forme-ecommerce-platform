"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useRef, type ReactNode } from "react";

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
  rail = false,
  optional = false,
}: {
  filters?: ProductFilters;
  emptyTitle?: string;
  emptyDescription?: string;
  columns?: 2 | 3 | 4;
  rail?: boolean;
  optional?: boolean;
}) {
  const isClient = useIsClient();
  const query = useQuery({
    queryKey: ["products", filters ?? {}],
    queryFn: ({ signal }) => getProducts(filters, signal),
    enabled: isClient,
    refetchOnWindowFocus: true,
  });

  const layout = rail ? "market-product-track" : `product-grid columns-${columns}`;
  if (query.isPending) {
    return (
      <div className={layout} aria-label="Loading products">
        {Array.from({ length: Math.min(filters?.limit ?? 8, 8) }, (_, index) => (
          <div className="market-product-card space-y-3 p-3" key={index}>
            <Skeleton className="aspect-[1.12] rounded-md" />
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
    if (optional) return <p className="text-sm text-muted-foreground">No products available in this collection.</p>;
    return (
      <EmptyState
        description={emptyDescription}
        title={emptyTitle}
      />
    );
  }

  return (
    <div className={layout}>
      {query.data.items.map((product, index) => (
        <ProductCard index={index} key={product.id} product={product} />
      ))}
    </div>
  );
}

export function ProductRail({ title, href, action, children }: { title: string; href?: string; action?: ReactNode; children: ReactNode }) {
  const viewport = useRef<HTMLDivElement>(null);

  function scroll(direction: number) {
    const element = viewport.current;
    if (!element) return;
    element.scrollBy({ left: element.clientWidth * 0.82 * direction, behavior: "auto" });
  }

  return (
    <section aria-label={title} className="page-container market-panel market-shelf">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 sm:mb-4">
        <h2 className="text-lg font-bold tracking-tight sm:text-[1.42rem]">{title}</h2>
        <div className="flex items-center gap-1.5 sm:gap-2">
          {href && <Link className="inline-flex min-h-9 items-center gap-1.5 px-1.5 text-xs font-semibold text-primary hover:underline sm:text-sm" href={href}>View all <ArrowRight aria-hidden="true" className="size-4" /></Link>}
          {action}
          <Button aria-label={`Scroll ${title} left`} className="hidden sm:inline-flex" size="icon-sm" variant="outline" onClick={() => scroll(-1)}><ChevronLeft /></Button>
          <Button aria-label={`Scroll ${title} right`} className="hidden sm:inline-flex" size="icon-sm" variant="outline" onClick={() => scroll(1)}><ChevronRight /></Button>
        </div>
      </div>
      <div aria-label={`${title} products`} className="market-rail-viewport" ref={viewport} tabIndex={0}>{children}</div>
    </section>
  );
}

export function ProductShelf({ title, filters, href = "/products", optional }: { title: string; filters: ProductFilters; href?: string; optional?: boolean }) {
  return (
    <ProductRail title={title} href={href}>
      <ProductGrid filters={filters} optional={optional} rail />
    </ProductRail>
  );
}
