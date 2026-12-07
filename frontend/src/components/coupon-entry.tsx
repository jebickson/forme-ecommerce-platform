"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, useSyncExternalStore, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { formatPrice } from "@/lib/format";

type Quote = { code: string; subtotal: string; discount: string; payable: string };

function subscribe(callback: () => void) {
  window.addEventListener("shop-coupon", callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener("shop-coupon", callback);
    window.removeEventListener("storage", callback);
  };
}

function quote(code: string) {
  return apiFetch<Quote>("/api/coupons/quote", { method: "POST", body: JSON.stringify({ code }) });
}

export function useCoupon(subtotal: string) {
  const { data: user } = useQuery(useCurrentUserQueryOptions());
  const key = user ? `jebicksonshop:coupon:${user.id}` : null;
  const code = useSyncExternalStore(subscribe, () => key ? localStorage.getItem(key) : null, () => null);
  const queryKey = (value: string | null) => ["coupon", user?.id, value, subtotal];
  const validated = useQuery({
    queryKey: queryKey(code), enabled: Boolean(code), queryFn: () => quote(code!),
    retry: false, staleTime: 0, refetchOnWindowFocus: "always",
  });
  function store(value: string | null) {
    if (!key) return;
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
    window.dispatchEvent(new Event("shop-coupon"));
  }
  return { user, code, validated, store, queryKey };
}

export function CouponEntry({ subtotal, coupon }: { subtotal: string; coupon: ReturnType<typeof useCoupon> }) {
  const { user, code, validated, store, queryKey } = coupon;
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user || busy) return;
    const value = draft.trim().toUpperCase();
    if (!/^[A-Z0-9][A-Z0-9_-]{2,31}$/.test(value)) {
      setError("Enter a valid coupon code.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await quote(value);
      client.setQueryData(queryKey(result.code), result);
      store(result.code);
      setDraft("");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not validate the coupon.");
    } finally {
      setBusy(false);
    }
  }

  const result = code && !validated.isError ? validated.data : null;
  return <div className="mt-4 space-y-3 text-sm">
    {user ? <form onSubmit={apply} method="post" className="flex flex-wrap items-end gap-2">
      <label className="min-w-32 flex-1">Coupon code
        <input className="mt-1 w-full rounded-xl border border-border bg-background px-3 py-2" value={draft}
          maxLength={32} onChange={(event) => setDraft(event.target.value)} autoComplete="off" />
      </label>
      <Button type="submit" variant="outline" disabled={busy || !draft.trim()}>{busy ? "Checking…" : "Apply"}</Button>
    </form> : <Link className="text-primary underline" href="/login?next=%2Fcart">Sign in to apply a coupon</Link>}
    {code && <div className="flex items-center justify-between gap-2">
      <span>{code}{validated.isFetching ? " · Checking…" : ""}</span>
      <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => { store(null); setError(""); }}>Remove</Button>
    </div>}
    {(error || (code && validated.isError)) && <p role="alert" className="text-destructive">{error || validated.error?.message}</p>}
    {result && <div className="flex justify-between text-primary"><span>Discount</span><span>−{formatPrice(result.discount)}</span></div>}
    <div className="flex justify-between border-t border-border pt-3 font-semibold">
      <span>Payable</span><span>{formatPrice(result?.payable ?? subtotal)}</span>
    </div>
  </div>;
}
