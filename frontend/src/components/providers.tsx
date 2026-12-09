"use client";

import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { toast, Toaster } from "sonner";

import { ApiError, apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { useCartStore } from "@/lib/cart-store";
import type { CartResponse } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

let browserQueryClient: QueryClient | undefined;

function getQueryClient(): QueryClient {
  if (typeof window === "undefined") return new QueryClient();
  browserQueryClient ??= new QueryClient({
    defaultOptions: {
      queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false },
    },
  });
  return browserQueryClient;
}

function CartHydration() {
  useEffect(() => {
    void useCartStore.persist.rehydrate();
  }, []);
  return null;
}

function CartSync() {
  const isClient = useIsClient();
  const queryClient = useQueryClient();
  const { data: user } = useQuery(useCurrentUserQueryOptions());
  const guestItems = useCartStore((state) => state.items);
  const mergeId = useCartStore((state) => state.mergeId);
  const ensureMergeId = useCartStore((state) => state.ensureMergeId);
  const clearGuestCart = useCartStore((state) => state.clearCart);
  const attemptedMergeId = useRef<string | null>(null);
  const mergeCart = useMutation({
    mutationFn: (payload: {
      merge_id: string;
      items: { product_id: string; quantity: number }[];
    }) =>
      apiFetch<CartResponse>("/api/cart/merge", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
      retry: (count, error) =>
        count < 2 &&
        (!(error instanceof ApiError) || error.status === 0 || error.status >= 500),
  });

  useEffect(() => {
    if (!isClient || !user || guestItems.length === 0) return;
    const activeMergeId = mergeId || ensureMergeId();
    if (attemptedMergeId.current === activeMergeId) return;

    attemptedMergeId.current = activeMergeId;
    mergeCart.mutate(
      {
        merge_id: activeMergeId,
        items: guestItems.map(({ product, quantity }) => ({
          product_id: product.id,
          quantity,
        })),
      },
      {
        onSuccess: (cart) => {
          queryClient.setQueryData(["cart", user.id], cart);
          clearGuestCart();
          toast.success("Your saved guest bag is now synced.");
        },
        onError: (error) => {
          toast.error(
            error instanceof ApiError
              ? error.message
              : "Your guest bag could not be synced. It is still saved on this device.",
          );
        },
      },
    );
  }, [
    clearGuestCart,
    ensureMergeId,
    guestItems,
    isClient,
    mergeCart,
    mergeId,
    queryClient,
    user,
  ]);

  return null;
}

export function Providers({ children, nonce }: { children: ReactNode; nonce?: string }) {
  const [queryClient] = useState(getQueryClient);
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem nonce={nonce}>
      <QueryClientProvider client={queryClient}>
        <CartHydration />
        <CartSync />
        {children}
        <Toaster position="bottom-right" richColors closeButton />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
