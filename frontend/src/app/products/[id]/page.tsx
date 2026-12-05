import { Suspense } from "react";

import { ProductExperience } from "@/components/product-experience";
import { Skeleton } from "@/components/ui/skeleton";

type RouteParams = { params: Promise<{ id: string }> };

export default function ProductDetailPage({ params }: RouteParams) {
  return (
    <Suspense fallback={<ProductDetailFallback />}>
      <ProductDetailContent params={params} />
    </Suspense>
  );
}

async function ProductDetailContent({ params }: RouteParams) {
  const { id } = await params;
  return <ProductExperience productId={id} />;
}

function ProductDetailFallback() {
  return (
    <div className="page-container grid gap-10 py-10 md:grid-cols-2 md:py-16">
      <Skeleton className="aspect-square rounded-[28px]" />
      <div className="space-y-5 py-5">
        <Skeleton className="h-4 w-28" />
        <Skeleton className="h-12 w-4/5" />
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-12 w-44" />
      </div>
    </div>
  );
}
