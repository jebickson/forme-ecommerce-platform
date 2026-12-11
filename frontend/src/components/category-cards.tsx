import { connection } from "next/server";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state";
import { CategoryTile } from "@/components/marketplace-home";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchBackend, productServiceUrl } from "@/lib/server/backend";
import type { Category } from "@/lib/types";

export function CategoryCards() {
  return <Suspense fallback={
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton className="h-48 rounded-3xl" key={index} />
        ))}
      </div>
  }><CategoryList /></Suspense>;
}

async function CategoryList() {
  await connection();
  const response = await fetchBackend(`${productServiceUrl}/categories`, { signal: AbortSignal.timeout(2000) });
  if (!response.ok) {
    return (
      <EmptyState
        description="The categories service is temporarily unavailable. Refresh to try again."
        error
        title="Categories are unavailable"
      />
    );
  }

  const categories = await response.json() as Category[];
  if (categories.length === 0) {
    return (
      <EmptyState
        description="Our collection is taking shape. Browse all products in the meantime."
        title="New categories are on the way"
      />
    );
  }

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {categories.map((category) => <CategoryTile category={category} expanded key={category.id} />)}
    </div>
  );
}
