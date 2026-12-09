"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

type Review = { id: string; product_id: string; title: string; description: string; rating: number; status: string; response: string | null };
type Audit = { id: string; actor_id: string; details: { status?: { from: string; to: string }; response?: string }; created_at: string };
type Queue = { items: Review[]; counts: Record<string, number>; average: number; more: boolean };
const endpoint = "/api/reviews/moderation";
const field = "rounded-lg border border-border bg-background px-3 py-2";
const statuses = ["pending", "published", "rejected", "hidden"];

function ReviewActions({ review }: { review: Review }) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState(false);
  const [auditOffset, setAuditOffset] = useState(0);
  const url = `${endpoint}/${review.id}`;
  const audit = useQuery({ queryKey: ["reviews", "audit", review.id, auditOffset], enabled: history,
    queryFn: () => apiFetch<Audit[]>(`${url}/audit?offset=${auditOffset}`) });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const response = String(values.get("response") ?? "").trim();
    const status = values.get("status");
    if (status === review.status && (!response || response === review.response)) return;
    setBusy(true);
    try {
      await apiFetch(url, { method: "PATCH", body: JSON.stringify({ status, response: response || undefined }) });
      await Promise.all([
        client.invalidateQueries({ queryKey: ["reviews"] }),
        client.invalidateQueries({ queryKey: ["products"] }),
      ]);
      toast.success("Moderation saved.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save moderation.");
    } finally {
      setBusy(false);
    }
  }

  return <article className="space-y-3 rounded-2xl border border-border bg-card p-4">
    <Link href={`/products/${review.product_id}#reviews`} className="text-sm text-primary underline">View product</Link>
    <h2 className="break-words font-semibold">{review.title} · {review.rating}/5</h2>
    <p className="whitespace-pre-wrap break-words text-sm">{review.description}</p>
    <form className="grid gap-3" onSubmit={submit} key={`${review.status}:${review.response ?? ""}`}>
      <label className="grid gap-1">Status<select name="status" className={field} defaultValue={review.status}>
        <option value="pending">Pending</option><option value="published">Approve and publish</option>
        <option value="rejected">Reject</option><option value="hidden">Hide</option>
      </select></label>
      <label className="grid gap-1">Shop response<textarea name="response" className={field} defaultValue={review.response ?? ""} maxLength={1500} rows={3} /></label>
      <Button className="justify-self-start" disabled={busy} type="submit">{busy ? "Saving…" : "Save moderation"}</Button>
    </form>
    <Button variant="outline" onClick={() => setHistory(!history)}>{history ? "Hide history" : "Moderation history"}</Button>
    {history && <div className="space-y-2">
      {audit.isPending && <p role="status">Loading history…</p>}
      {audit.isError && <Button variant="outline" onClick={() => void audit.refetch()}>Retry history</Button>}
      {audit.data?.length === 0 && <p>No actions recorded.</p>}
      {audit.data?.map((entry) => <div key={entry.id} className="break-words text-sm">
        {new Date(entry.created_at).toLocaleString()} · {entry.actor_id}
        {entry.details.status && <p>{entry.details.status.from} → {entry.details.status.to}</p>}
        {entry.details.response && <p>{entry.details.response}</p>}
      </div>)}
      {(auditOffset > 0 || audit.data?.length === 25) && <div className="flex gap-2">
        <Button variant="outline" disabled={!auditOffset} onClick={() => setAuditOffset(auditOffset - 25)}>Previous actions</Button>
        <Button variant="outline" disabled={audit.data?.length !== 25} onClick={() => setAuditOffset(auditOffset + 25)}>Next actions</Button>
      </div>}
    </div>}
  </article>;
}

export function ReviewModeration() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const filters = new URLSearchParams({ q: search, offset: String(offset) });
  if (status) filters.set("status", status);
  const query = useQuery({ queryKey: ["reviews", "moderation", search, status, offset],
    queryFn: () => apiFetch<Queue>(`${endpoint}?${filters}`) });
  return <div className="space-y-5">
    <h1 className="font-heading text-3xl">Reviews and Ratings</h1>
    {query.data && <div className="flex flex-wrap gap-5 text-sm">
      <span>Pending {query.data.counts.pending ?? 0}</span><span>Published {query.data.counts.published ?? 0}</span>
      <span>Published average {query.data.average.toFixed(1)} / 5</span>
    </div>}
    <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
      event.preventDefault(); setSearch(String(new FormData(event.currentTarget).get("search") ?? "")); setOffset(0);
    }}>
      <label className="grid gap-1">Search reviews<input name="search" className={field} maxLength={120} /></label>
      <Button type="submit" variant="outline">Search</Button>
      <label className="grid gap-1">Filter status<select className={field} value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
        <option value="">All statuses</option>{statuses.map((s) => <option key={s} value={s}>{s}</option>)}
      </select></label>
    </form>
    {query.isPending && <p role="status">Loading reviews…</p>}
    {query.isError && <Button variant="outline" onClick={() => void query.refetch()}>Retry reviews</Button>}
    {query.data?.items.length === 0 && <p>No reviews match these filters.</p>}
    {query.data?.items.map((review) => <ReviewActions key={review.id} review={review} />)}
    <div className="flex gap-2">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - 10)}>Previous</Button>
      <Button variant="outline" disabled={!query.data?.more} onClick={() => setOffset(offset + 10)}>Next</Button>
    </div>
  </div>;
}
