"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";

export function useWishlist() {
  const user = useQuery(useCurrentUserQueryOptions());
  const client = useQueryClient();
  const userId = user.data?.id;
  const key = ["wishlist", userId];
  const query = useQuery({
    queryKey: key,
    queryFn: () => apiFetch<string[]>("/api/wishlist"),
    enabled: Boolean(userId),
    staleTime: 15_000,
    refetchOnWindowFocus: "always",
    refetchInterval: 30_000,
  });

  async function save(id: string, favorite: boolean) {
    if (!userId) throw new Error("Sign in to update your wishlist.");
    await apiFetch<void>(`/api/wishlist/${id}`, { method: favorite ? "PUT" : "DELETE" });
    await client.cancelQueries({ queryKey: key });
    client.setQueryData<string[]>(key, (items = []) =>
      favorite ? [...new Set([id, ...items])] : items.filter((item) => item !== id),
    );
    void client.invalidateQueries({ queryKey: key });
  }

  return { user, ids: query.data, query, save };
}
