"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";

type Coupon = { id: string; code: string; kind: "fixed" | "percent"; value: string; minimum: string;
  maximum_discount: string | null; expires_at: string | null; customer_limit: number; usage_limit: number | null;
  first_order: boolean; active: boolean; usage: number; redeemed: number; status: string };
const endpoint = "/api/admin/coupons";
const field = "w-full rounded-xl border border-border bg-background px-3 py-2";

function localDate(value: string | null | undefined) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function CouponForm({ coupon, close }: { coupon?: Coupon; close: () => void }) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const expires = data.get("expires_at");
    setBusy(true);
    try {
      await apiFetch(coupon ? `${endpoint}/${coupon.id}` : endpoint, {
        method: coupon ? "PUT" : "POST",
        body: JSON.stringify({
          code: data.get("code"), kind: data.get("kind"), value: data.get("value"),
          minimum: data.get("minimum") || "0", maximum_discount: data.get("maximum_discount") || null,
          expires_at: expires ? new Date(String(expires)).toISOString() : null,
          customer_limit: Number(data.get("customer_limit")),
          usage_limit: data.get("usage_limit") ? Number(data.get("usage_limit")) : null,
          first_order: data.has("first_order"), active: data.has("active"),
        }),
      });
      await client.invalidateQueries({ queryKey: ["admin-coupons"] });
      toast.success("Coupon saved.");
      close();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save coupon.");
    } finally {
      setBusy(false);
    }
  }
  return <form method="post" onSubmit={save} className="grid gap-4 rounded-2xl border border-border bg-card p-4 sm:grid-cols-2">
    <h2 className="text-xl font-semibold sm:col-span-2">{coupon ? "Edit coupon" : "Create coupon"}</h2>
    <label>Code<input className={field} name="code" required minLength={3} maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9_\-]{2,31}" defaultValue={coupon?.code} /></label>
    <label>Discount type<select className={field} name="kind" defaultValue={coupon?.kind ?? "percent"}>
      <option value="percent">Percentage</option><option value="fixed">Fixed amount (₹)</option>
    </select></label>
    <label>Discount value<input className={field} name="value" type="number" required min="0.01" step="0.01" defaultValue={coupon?.value} /></label>
    <label>Minimum purchase (₹)<input className={field} name="minimum" type="number" min="0" step="0.01" defaultValue={coupon?.minimum ?? "0"} /></label>
    <label>Maximum discount (₹)<input className={field} name="maximum_discount" type="number" min="0.01" step="0.01" defaultValue={coupon?.maximum_discount ?? ""} /></label>
    <label>Expires at (local time)<input className={field} name="expires_at" type="datetime-local" defaultValue={localDate(coupon?.expires_at)} /></label>
    <label>Uses per customer<input className={field} name="customer_limit" type="number" required min="1" max="1000000" defaultValue={coupon?.customer_limit ?? 1} /></label>
    <label>Total usage limit<input className={field} name="usage_limit" type="number" min="1" max="1000000" defaultValue={coupon?.usage_limit ?? ""} /></label>
    <label><input name="first_order" type="checkbox" defaultChecked={coupon?.first_order} /> First order only</label>
    <label><input name="active" type="checkbox" defaultChecked={coupon?.active ?? true} /> Active</label>
    <div className="flex gap-2 sm:col-span-2"><Button disabled={busy} type="submit">{busy ? "Saving…" : "Save coupon"}</Button>
      <Button type="button" variant="outline" onClick={close}>Cancel</Button></div>
  </form>;
}

export function CouponAdmin() {
  const [editing, setEditing] = useState<Coupon | "new" | null>(null);
  const [q, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams({ q, offset: String(offset) });
  if (status) params.set("status", status);
  const query = useQuery({ queryKey: ["admin-coupons", q, status, offset],
    queryFn: () => apiFetch<{ items: Coupon[]; more: boolean }>(`${endpoint}?${params}`) });

  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="font-heading text-3xl">Coupons &amp; Offers</h1>
      <Button onClick={() => setEditing("new")}>Create coupon</Button>
    </div>
    {editing && <CouponForm key={editing === "new" ? "new" : editing.id}
      coupon={editing === "new" ? undefined : editing} close={() => setEditing(null)} />}
    <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
      event.preventDefault();
      setSearch(String(new FormData(event.currentTarget).get("search") ?? "")); setOffset(0);
    }}>
      <label>Search by code<input className={field} name="search" maxLength={32} /></label>
      <Button variant="outline" type="submit">Search</Button>
      <label>Status<select className={field} value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }}>
        <option value="">All statuses</option><option value="active">Active</option><option value="disabled">Disabled</option>
        <option value="expired">Expired</option><option value="exhausted">Exhausted</option>
      </select></label>
    </form>
    {query.isPending && <p role="status">Loading coupons…</p>}
    {query.error && <p role="alert">{query.error.message}</p>}
    {query.data?.items.length === 0 && <p>No coupons match these filters.</p>}
    {query.data?.items.map((coupon) => <article key={coupon.id} className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-border bg-card p-4">
      <div className="space-y-1"><h2 className="font-semibold">{coupon.code}</h2>
        <p className="capitalize">{coupon.kind === "percent" ? `${coupon.value}%` : formatPrice(coupon.value)} · {coupon.status}</p>
        <p className="text-sm text-muted-foreground">{coupon.redeemed} redeemed · {coupon.usage - coupon.redeemed} reserved
          {coupon.usage_limit !== null ? ` · ${coupon.usage_limit} total limit` : ""}</p>
        <p className="text-sm text-muted-foreground">{coupon.expires_at ? `Expires ${new Date(coupon.expires_at).toLocaleString()}` : "No expiry"}</p>
      </div>
      <Button variant="outline" onClick={() => setEditing(coupon)}>Edit</Button>
    </article>)}
    <div className="flex gap-2">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</Button>
      <Button variant="outline" disabled={!query.data?.more} onClick={() => setOffset(offset + 20)}>Next</Button>
    </div>
  </div>;
}
