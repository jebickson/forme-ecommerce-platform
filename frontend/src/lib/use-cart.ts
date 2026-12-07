"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError, apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import {
  cartItemCount,
  cartSubtotal,
  multiplyMoney,
  useCartStore,
} from "@/lib/cart-store";
import type { CartResponse, Product } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

const pendingAdds = new Set<string>();

export function useCart() {
  const isClient = useIsClient();
  const queryClient = useQueryClient();
  const currentUser = useQuery(useCurrentUserQueryOptions());
  const userId = currentUser.data?.id;
  const [isAdding, setIsAdding] = useState(false);
  const guestItems = useCartStore((state) => state.items);
  const addGuestItem = useCartStore((state) => state.addItem);
  const removeGuestItem = useCartStore((state) => state.removeItem);
  const setGuestQuantity = useCartStore((state) => state.setQuantity);
  const clearGuestCart = useCartStore((state) => state.clearCart);
  const cartQuery = useQuery({
    queryKey: ["cart", userId],
    queryFn: () => apiFetch<CartResponse>("/api/cart"),
    enabled: isClient && Boolean(userId),
    retry: false,
    staleTime: 15_000,
  });

  const isAuthenticated = Boolean(userId);
  const items = isAuthenticated
    ? cartQuery.data?.items ?? []
    : guestItems.map((item) => ({
        ...item,
        is_available: item.product.stock_quantity > 0,
        line_subtotal: multiplyMoney(item.product.price, item.quantity),
      }));
  const subtotal = isAuthenticated
    ? cartQuery.data?.subtotal ?? "0.00"
    : cartSubtotal(guestItems);

  async function addItem(product: Product, quantity = 1): Promise<boolean> {
    const key = `${userId ?? "guest"}:${product.id}`;
    if (pendingAdds.has(key)) return false;
    pendingAdds.add(key);
    setIsAdding(true);
    try {
      if (currentUser.isPending) throw new ApiError("Your session is loading. Try again in a moment.", 0);
      if (currentUser.error) throw currentUser.error;
      if (!userId) {
        if (!addGuestItem(product, quantity)) {
          throw new ApiError("There is not enough stock to add that quantity.", 409);
        }
        return true;
      }

      const cart = await apiFetch<CartResponse>("/api/cart/items", {
        method: "POST",
        body: JSON.stringify({ product_id: product.id, quantity }),
      });
      await queryClient.cancelQueries({ queryKey: ["cart", userId], exact: true });
      queryClient.setQueryData(["cart", userId], cart);
      void queryClient.invalidateQueries({ queryKey: ["cart", userId], exact: true });
      return true;
    } finally {
      pendingAdds.delete(key);
      setIsAdding(false);
    }
  }

  async function setQuantity(productId: string, quantity: number): Promise<void> {
    if (!userId) {
      setGuestQuantity(productId, quantity);
      return;
    }

    const cart = await apiFetch<CartResponse>(
      `/api/cart/items/${encodeURIComponent(productId)}`,
      {
        method: "PUT",
        body: JSON.stringify({ quantity }),
      },
    );
    queryClient.setQueryData(["cart", userId], cart);
  }

  async function removeItem(productId: string): Promise<void> {
    if (!userId) {
      removeGuestItem(productId);
      return;
    }

    const cart = await apiFetch<CartResponse>(
      `/api/cart/items/${encodeURIComponent(productId)}`,
      { method: "DELETE" },
    );
    queryClient.setQueryData(["cart", userId], cart);
  }

  async function clearCart(): Promise<void> {
    if (!userId) {
      clearGuestCart();
      return;
    }

    const cart = await apiFetch<CartResponse>("/api/cart", {
      method: "DELETE",
    });
    queryClient.setQueryData(["cart", userId], cart);
  }

  async function retry(): Promise<void> {
    if (userId) {
      await queryClient.invalidateQueries({ queryKey: ["cart", userId] });
    } else {
      await queryClient.invalidateQueries({ queryKey: ["current-user"] });
    }
  }

  return {
    items,
    itemCount: cartItemCount(items),
    subtotal,
    isAuthenticated,
    isPending:
      isClient &&
      (currentUser.isPending || (isAuthenticated && cartQuery.isPending)),
    error: currentUser.error ?? (isAuthenticated ? cartQuery.error : null),
    retry,
    isAdding: isAdding || currentUser.isPending,
    addItem,
    setQuantity,
    removeItem,
    clearCart,
  };
}
