"use client";

import { useQuery } from "@tanstack/react-query";
import { Star } from "lucide-react";

import { apiFetch } from "@/lib/api";

export function RatingLabel({ id, average, count }: { id: string; average?: number | null; count?: number | null }) {
  // Recommendation and wishlist responses may still carry the older product shape.
  const summary = useQuery({
    queryKey: ["reviews", "summary", id],
    queryFn: () => apiFetch<{ average: number; total: number }>(`/api/reviews/products/${id}/summary`),
    enabled: count == null,
    staleTime: 30_000,
    refetchOnWindowFocus: "always",
  });
  const rating = average ?? summary.data?.average ?? 0;
  const total = count ?? summary.data?.total;
  return total === undefined ? null : (
    <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      {total ? <><span aria-label={`${rating.toFixed(1)} out of 5 stars`} className="market-rating">{rating.toFixed(1)} <Star aria-hidden="true" className="size-3 fill-current" /></span><span>({total})</span></> : "No reviews yet"}
    </p>
  );
}
