"use client";

import { Heart, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import { useWishlist } from "@/lib/use-wishlist";

export function FavoriteButton({ id, name, className = "" }: { id: string; name: string; className?: string }) {
  const { user, ids, query, save } = useWishlist();
  const router = useRouter();
  const pathname = usePathname();
  const [busy, setBusy] = useState(false);
  const selected = ids?.includes(id) ?? false;

  async function toggle() {
    if (!user.data) {
      router.push(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    if (!ids) {
      await query.refetch();
      return;
    }
    setBusy(true);
    try {
      await save(id, !selected);
      toast.success(selected ? "Removed from your wishlist." : "Saved to your wishlist.");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        router.push(`/login?next=${encodeURIComponent(pathname)}`);
      } else {
        toast.error("Could not update your wishlist.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <button type="button" aria-label={`${selected ? "Remove" : "Save"} ${name} ${selected ? "from" : "to"} wishlist`}
      aria-pressed={selected} disabled={busy || user.isPending || (Boolean(user.data) && query.isFetching && !ids)}
      onClick={() => void toggle()}
      className={`inline-flex size-10 items-center justify-center rounded-full bg-background text-primary shadow-sm transition hover:bg-muted active:scale-90 motion-reduce:transition-none disabled:opacity-60 ${className}`}>
      {busy ? <LoaderCircle className="size-[19px] animate-spin" /> : <Heart className={`size-[19px] transition-colors ${selected ? "fill-current" : ""}`} />}
    </button>
  );
}

export function WishlistNavigation() {
  const { ids } = useWishlist();
  const count = ids?.length ?? 0;
  return (
    <Link href="/wishlist" aria-label={`Wishlist, ${count} items`}
      className="relative inline-flex size-8 items-center justify-center rounded-full transition hover:bg-muted sm:size-10">
      <Heart aria-hidden="true" className="size-[19px]" />
      {count > 0 && <span className="absolute -right-0.5 -top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-primary px-0.5 text-[10px] font-semibold text-primary-foreground">{count > 99 ? "99+" : count}</span>}
    </Link>
  );
}
