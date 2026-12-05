"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { ProductGrid } from "@/components/product-grid";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import type { Category } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

export function CategoryExperience({ categoryId }: { categoryId: string }) {
  const isClient = useIsClient();
  const category = useQuery({
    queryKey: ["category", categoryId],
    queryFn: () => apiFetch<Category>(`/api/categories/${encodeURIComponent(categoryId)}`),
    retry: false,
    enabled: isClient,
  });

  if (category.isPending) {
    return (
      <div className="page-container py-12">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-4 h-10 w-80" />
        <Skeleton className="mb-10 h-5 w-96 max-w-full" />
        <div className="product-grid columns-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton className="aspect-[0.88] rounded-[22px]" key={index} />
          ))}
        </div>
      </div>
    );
  }

  if (category.isError) {
    return (
      <div className="page-container py-12">
        <EmptyState
          action={
            <Button
              nativeButton={false}
              render={<Link href="/categories" />}
              variant="outline"
            >
              Browse categories
            </Button>
          }
          description={category.error.message}
          error
          title="We couldn’t find that category"
        />
      </div>
    );
  }

  return (
    <div className="page-container py-12 sm:py-16">
      <Link className="eyebrow mb-4 inline-block hover:underline" href="/categories">
        Categories / {category.data.name}
      </Link>
      <SectionHeading
        description={category.data.description ?? "Considered pieces, chosen for your everyday."}
        title={category.data.name}
      />
      <ProductGrid
        columns={4}
        emptyDescription="There are no products in this category just yet."
        emptyTitle="A little more is on the way"
        filters={{ category_id: categoryId, offset: 0, limit: 12 }}
      />
    </div>
  );
}
