import { Skeleton } from "@/components/ui/skeleton";

export default function Loading() {
  return (
    <div className="page-container py-12">
      <Skeleton className="mb-4 h-3 w-28" />
      <Skeleton className="mb-8 h-10 w-72" />
      <div className="product-grid columns-4">
        {Array.from({ length: 8 }, (_, index) => (
          <Skeleton className="aspect-[0.88] rounded-[22px]" key={index} />
        ))}
      </div>
    </div>
  );
}
