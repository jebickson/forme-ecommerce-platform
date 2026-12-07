"use client";

import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import type { Product } from "@/lib/types";

export type CartItem = {
  product: Product;
  quantity: number;
};

type CartState = {
  items: CartItem[];
  mergeId: string;
  addItem: (product: Product, quantity?: number) => boolean;
  removeItem: (productId: string) => void;
  setQuantity: (productId: string, quantity: number) => void;
  clearCart: () => void;
  ensureMergeId: () => string;
};

function createMergeId(): string {
  return crypto.randomUUID();
}

export const useCartStore = create<CartState>()(
  persist(
    (set, get) => ({
      items: [],
      mergeId: "",
      addItem: (product, quantity = 1) => {
        const addition = Math.floor(quantity);
        if (!Number.isInteger(quantity) || addition < 1 || addition > 100) return false;
        const current = get().items.find((item) => item.product.id === product.id);
        if (
          (current?.quantity ?? 0) + addition > Math.min(product.stock_quantity, 100)
        ) {
          return false;
        }
        const mergeId = get().mergeId || createMergeId();
        set((state) => ({
          mergeId,
          items: current
            ? state.items.map((item) =>
                item.product.id === product.id
                  ? { product, quantity: item.quantity + addition }
                  : item,
              )
            : [...state.items, { product, quantity: addition }],
        }));
        return true;
      },
      removeItem: (productId) =>
        set((state) => {
          const items = state.items.filter(
            (item) => item.product.id !== productId,
          );
          return {
            items,
            mergeId: items.length ? state.mergeId : createMergeId(),
          };
        }),
      setQuantity: (productId, quantity) =>
        set((state) => {
          const items = state.items
            .map((item) =>
              item.product.id === productId
                ? {
                    ...item,
                    quantity: Math.min(
                      item.product.stock_quantity,
                      100,
                      Math.max(1, Math.floor(quantity)),
                    ),
                  }
                : item,
            )
            .filter((item) => item.product.stock_quantity > 0);
          return {
            items,
            mergeId: items.length ? state.mergeId : createMergeId(),
          };
        }),
      clearCart: () => set({ items: [], mergeId: createMergeId() }),
      ensureMergeId: () => {
        const current = get().mergeId;
        if (current) return current;
        const mergeId = createMergeId();
        set({ mergeId });
        return mergeId;
      },
    }),
    {
      name: "forme-cart",
      storage: createJSONStorage(() => localStorage),
      skipHydration: true,
    },
  ),
);

export function cartItemCount(items: { quantity: number }[]): number {
  return items.reduce((total, item) => total + item.quantity, 0);
}

function toMinorUnits(amount: string): number {
  const [whole, fraction = ""] = amount.split(".");
  return Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
}

function fromMinorUnits(amount: number): string {
  const cents = Math.round(amount);
  return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
}

export function multiplyMoney(amount: string, quantity: number): string {
  return fromMinorUnits(toMinorUnits(amount) * quantity);
}

export function cartSubtotal(items: CartItem[]): string {
  const subtotal = items.reduce(
    (total, item) =>
      total + toMinorUnits(item.product.price) * item.quantity,
    0,
  );
  return fromMinorUnits(subtotal);
}
