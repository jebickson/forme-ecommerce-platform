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
    <p className="mt-2 flex items-center gap-1 text-xs text-muted-foreground">
      <Star aria-hidden="true" className="size-3.5 fill-primary text-primary" />
      {total ? `${rating.toFixed(1)} / 5 (${total})` : "No reviews yet"}
    </p>
  );
}
