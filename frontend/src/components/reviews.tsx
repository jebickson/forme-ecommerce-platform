"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Star } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";

type Review = { id: string; product_id: string; rating: number; title: string; description: string;
  status: string; response: string | null; helpful: number; created_at: string };
type Page = { items: Review[]; more: boolean };
type Summary = { average: number; total: number; distribution: Record<number, number> };
const stars = [1, 2, 3, 4, 5];
const root = "/api/reviews";
const field = "w-full rounded-xl border border-border bg-background px-3 py-2";
const report = (error: unknown) => toast.error(error instanceof Error ? error.message : "Review request failed.");

function useSummary(id: string) {
  return useQuery({ queryKey: ["reviews", "summary", id], queryFn: () => apiFetch<Summary>(`${root}/products/${id}/summary`),
    staleTime: 30_000, refetchOnWindowFocus: "always" });
}

export function RatingLabel({ id }: { id: string }) {
  const { data } = useSummary(id);
  return data ? <p className="mt-2 flex items-center gap-1 text-xs text-muted-foreground">
    <Star aria-hidden="true" className="size-3.5 fill-primary text-primary" />
    {data.total ? `${data.average.toFixed(1)} / 5 (${data.total})` : "No reviews yet"}
  </p> : null;
}

function ReviewForm({ endpoint, method, review, orderId, done }: {
  endpoint: string; method: string; review?: Review; orderId?: string; done: () => void;
}) {
  const client = useQueryClient();
  const [rating, setRating] = useState(review?.rating ?? 0);
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    try {
      await apiFetch(endpoint, { method, body: JSON.stringify({
        rating, title: form.get("title"), description: form.get("description"), order_id: orderId,
      }) });
      await client.invalidateQueries({ queryKey: ["reviews"] });
      toast.success("Review submitted for moderation.");
      done();
    } catch (error) {
      report(error);
    } finally {
      setBusy(false);
    }
  }
  return <form method="post" onSubmit={submit} className="grid gap-3 rounded-2xl border border-border bg-card p-4">
    <fieldset disabled={busy} className="flex flex-wrap gap-1">
      <legend className="mb-1 text-sm font-medium">Your rating</legend>
      {stars.map((value) => <label key={value} className="cursor-pointer rounded p-1 focus-within:ring-2 focus-within:ring-primary">
        <input className="sr-only" type="radio" name="rating" value={value} checked={rating === value}
          onChange={() => setRating(value)} aria-label={`${value} out of 5 stars`} />
        <Star className={`size-6 text-primary transition-transform hover:scale-110 ${value <= rating ? "fill-primary" : ""}`} />
      </label>)}
    </fieldset>
    <label>Title<input name="title" required minLength={3} maxLength={120} defaultValue={review?.title} className={field} /></label>
    <label>Review<textarea name="description" required minLength={10} maxLength={2500} defaultValue={review?.description} className={field} rows={4} /></label>
    <Button type="submit" disabled={!rating || busy}>{busy ? "Saving…" : "Submit for review"}</Button>
  </form>;
}

export function OrderReviewButton({ productId, orderId }: { productId: string; orderId: string }) {
  const [open, setOpen] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  return <div className="mt-3 space-y-2">
    <Button variant="outline" disabled={submitted} onClick={() => setOpen(!open)}>
      {submitted ? "Review submitted" : open ? "Close review form" : "Write Review"}
    </Button>
    {open && <ReviewForm endpoint={`${root}/products/${productId}`} method="POST" orderId={orderId}
      done={() => { setSubmitted(true); setOpen(false); }} />}
  </div>;
}

function ReviewText({ review }: { review: Review }) {
  return <>
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <span className="font-semibold text-primary">★ {review.rating} / 5</span>
      <span className="rounded-full bg-accent px-2 py-1 text-accent-foreground">Verified Purchase</span>
      <time className="text-muted-foreground" dateTime={review.created_at}>{review.created_at.slice(0, 10)}</time>
    </div>
    <h3 className="mt-3 break-words font-semibold">{review.title}</h3>
    <p className="whitespace-pre-wrap break-words text-sm">{review.description}</p>
    {review.response && <div className="mt-3 rounded-xl bg-muted p-3 text-sm">
      <p className="font-medium">JebicksonShop response</p><p className="whitespace-pre-wrap break-words">{review.response}</p>
    </div>}
  </>;
}

function Pager({ offset, more, set }: { offset: number; more?: boolean; set: (value: number) => void }) {
  return <div className="flex gap-2">
    <Button variant="outline" disabled={offset === 0} onClick={() => set(offset - 10)}>Previous</Button>
    <Button variant="outline" disabled={!more} onClick={() => set(offset + 10)}>Next</Button>
  </div>;
}

export function ProductReviews({ id }: { id: string }) {
  const [rating, setRating] = useState("");
  const [sort, setSort] = useState("newest");
  const [offset, setOffset] = useState(0);
  const [voting, setVoting] = useState<string | null>(null);
  const user = useQuery(useCurrentUserQueryOptions());
  const client = useQueryClient();
  const summary = useSummary(id);
  const endpoint = `${root}/products/${id}`;
  const reviews = useQuery({ queryKey: ["reviews", id, rating, sort, offset],
    queryFn: () => apiFetch<Page>(`${endpoint}?sort=${sort}&offset=${offset}${rating ? `&rating=${rating}` : ""}`) });

  async function vote(review: Review) {
    setVoting(review.id);
    try {
      await apiFetch(`${root}/${review.id}/helpful`, { method: "PUT" });
      await client.invalidateQueries({ queryKey: ["reviews", id] });
      toast.success("Helpful vote recorded.");
    } catch (error) {
      report(error);
    } finally {
      setVoting(null);
    }
  }

  return <section id="reviews" className="page-container grid scroll-mt-28 gap-5 py-12">
    <h2 className="font-heading text-3xl">Customer reviews</h2>
    {summary.isPending && <p role="status">Loading ratings…</p>}
    {summary.isError && <p role="alert">Ratings could not be loaded.</p>}
    {summary.data && <div className="grid max-w-sm gap-2">
      <p className="font-semibold">★ {summary.data.average.toFixed(1)} / 5 · {summary.data.total} {summary.data.total === 1 ? "review" : "reviews"}</p>
      {[...stars].reverse().map((star) => {
        const count = summary.data.distribution[star];
        return <label key={star} className="grid grid-cols-[3rem_1fr_2rem] items-center gap-2 text-sm">
          {star} stars <progress className="w-full accent-primary" value={count} max={summary.data.total || 1} /> {count}
        </label>;
      })}
    </div>}
    <Link href="/orders" className="w-fit text-sm text-primary underline">Write a review from a delivered order</Link>
    <div className="flex flex-wrap gap-3">
      <label>Rating <select className="rounded border bg-background p-2" value={rating} onChange={(e) => { setRating(e.target.value); setOffset(0); }}>
        <option value="">All ratings</option>{stars.map((star) => <option key={star} value={star}>{star} stars</option>)}
      </select></label>
      <label>Sort <select className="rounded border bg-background p-2" value={sort} onChange={(e) => { setSort(e.target.value); setOffset(0); }}>
        <option value="newest">Newest</option><option value="highest">Highest</option>
        <option value="lowest">Lowest</option><option value="helpful">Most helpful</option>
      </select></label>
    </div>
    {reviews.isPending && <p role="status">Loading reviews…</p>}
    {reviews.isError && <Button variant="outline" onClick={() => void reviews.refetch()}>Retry reviews</Button>}
    {reviews.data?.items.length === 0 && <p>No reviews match this selection.</p>}
    {reviews.data?.items.map((review) => <article key={review.id} className="rounded-2xl border border-border bg-card p-4">
      <ReviewText review={review} />
      {user.data ? <Button className="mt-3" variant="outline" disabled={voting !== null} onClick={() => void vote(review)}>Helpful ({review.helpful})</Button> :
        <Link className="mt-3 inline-block text-sm text-primary underline" href={`/login?next=/products/${id}`}>Sign in to vote · {review.helpful} helpful</Link>}
    </article>)}
    {(offset > 0 || reviews.data?.more) && <Pager offset={offset} more={reviews.data?.more} set={setOffset} />}
  </section>;
}

export function MyReviews({ userId }: { userId: string }) {
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const client = useQueryClient();
  const reviews = useQuery({ queryKey: ["reviews", "mine", userId, offset], queryFn: () => apiFetch<Page>(`${root}/mine?offset=${offset}`) });
  async function remove(id: string) {
    setDeleting(id);
    try {
      await apiFetch(`${root}/${id}`, { method: "DELETE" });
      if (reviews.data?.items.length === 1 && offset) setOffset(offset - 10);
      await client.invalidateQueries({ queryKey: ["reviews"] });
      toast.success("Review deleted.");
    } catch (error) {
      report(error);
    } finally {
      setDeleting(null);
    }
  }
  return <section className="mt-6 grid gap-4 rounded-3xl border border-border bg-card p-5">
    <h2 className="font-heading text-2xl">My Reviews</h2>
    {reviews.isPending && <p role="status">Loading your reviews…</p>}
    {reviews.isError && <Button variant="outline" onClick={() => void reviews.refetch()}>Retry reviews</Button>}
    {reviews.data?.items.length === 0 && <p>You have no reviews yet.</p>}
    {reviews.data?.items.map((review) => <article key={review.id} className="grid gap-2 border-t border-border pt-4">
      <p className="capitalize text-sm text-muted-foreground">{review.status}</p>
      <Link href={`/products/${review.product_id}#reviews`} className="text-sm text-primary underline">View product</Link>
      <div><ReviewText review={review} /></div>
      <div className="flex gap-2">
        <Button variant="outline" onClick={() => setEditing(editing === review.id ? null : review.id)}>{editing === review.id ? "Cancel edit" : "Edit"}</Button>
        <Button variant="ghost" disabled={deleting !== null} onClick={() => {
          if (window.confirm("Delete this review?")) void remove(review.id);
        }}>Delete</Button>
      </div>
      {editing === review.id && <ReviewForm endpoint={`${root}/${review.id}`} method="PUT" review={review} done={() => setEditing(null)} />}
    </article>)}
    {(offset > 0 || reviews.data?.more) && <Pager offset={offset} more={reviews.data?.more} set={setOffset} />}
  </section>;
}
