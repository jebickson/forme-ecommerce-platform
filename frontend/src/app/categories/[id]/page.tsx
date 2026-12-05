import { Suspense } from "react";

import { CategoryExperience } from "@/components/category-experience";
import { Skeleton } from "@/components/ui/skeleton";

type RouteParams = { params: Promise<{ id: string }> };

export default function CategoryDetailPage({ params }: RouteParams) {
  return (
    <Suspense fallback={<CategoryDetailFallback />}>
      <CategoryDetailContent params={params} />
    </Suspense>
  );
}

async function CategoryDetailContent({ params }: RouteParams) {
  const { id } = await params;
  return <CategoryExperience categoryId={id} />;
}

function CategoryDetailFallback() {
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
