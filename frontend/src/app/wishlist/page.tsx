import type { Metadata } from "next";
import { WishlistScreen } from "@/components/wishlist-screen";

export const metadata: Metadata = { title: "Wishlist" };

export default function WishlistPage() {
  return <WishlistScreen />;
}
