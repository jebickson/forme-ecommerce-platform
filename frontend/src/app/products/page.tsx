import { Suspense } from "react";

import { CatalogExperience } from "@/components/catalog-experience";
import { Skeleton } from "@/components/ui/skeleton";

function CatalogFallback() {
  return (
    <div className="page-container py-12">
      <Skeleton className="mb-8 h-10 w-64" />
      <div className="product-grid columns-4">
        {Array.from({ length: 8 }, (_, index) => (
          <Skeleton className="aspect-[0.88] rounded-[22px]" key={index} />
        ))}
      </div>
    </div>
  );
}

export default function ProductsPage() {
  return (
    <Suspense fallback={<CatalogFallback />}>
      <CatalogExperience />
    </Suspense>
  );
}
