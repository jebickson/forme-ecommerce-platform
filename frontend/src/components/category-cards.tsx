"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Layers3 } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { getCategories } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

const colorClasses = ["category-art-1", "category-art-2", "category-art-3", "category-art-4"];

export function CategoryCards() {
  const isClient = useIsClient();
  const query = useQuery({
    queryKey: ["categories"],
    queryFn: getCategories,
    enabled: isClient,
  });

  if (query.isPending) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton className="h-48 rounded-3xl" key={index} />
        ))}
      </div>
    );
  }

  if (query.isError) {
    return (
      <EmptyState
        description={query.error.message}
        error
        title="Categories are unavailable"
      />
    );
  }

  if (query.data.length === 0) {
    return (
      <EmptyState
        description="Our collection is taking shape. Browse all products in the meantime."
        title="New categories are on the way"
      />
    );
  }

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {query.data.map((category, index) => (
        <Link
          className={`category-art ${colorClasses[index % colorClasses.length]} group relative flex min-h-48 flex-col justify-between overflow-hidden rounded-3xl p-5 transition-transform duration-300 hover:-translate-y-1`}
          href={`/categories/${category.id}`}
          key={category.id}
        >
          <span className="flex size-10 items-center justify-center rounded-full bg-background/70 backdrop-blur">
            <Layers3 aria-hidden="true" className="size-4 text-primary" />
          </span>
          <div className="flex items-end justify-between gap-3">
            <div>
              <p className="font-heading text-xl font-medium tracking-tight">{category.name}</p>
              {category.description && (
                <p className="mt-1 line-clamp-1 max-w-[220px] text-xs text-muted-foreground">
                  {category.description}
                </p>
              )}
            </div>
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-border/60 bg-background/60 transition group-hover:bg-primary group-hover:text-primary-foreground">
              <ArrowUpRight aria-hidden="true" className="size-4" />
            </span>
          </div>
        </Link>
      ))}
    </div>
  );
}
