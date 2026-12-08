"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoaderCircle, SearchCheck, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { SectionHeading } from "@/components/section-heading";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { Product, ProductPage } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

type SearchReport = {
  period_days: number; impressions: number; clicks: number; conversions: number;
  conversion_attribution_available: boolean;
  popular: { query: string; impressions: number; clicks: number; conversions: number; conversion_rate: number }[];
  no_results: { query: string; searches: number }[];
};
type Synonym = { term: string; synonyms: string[] };
type Promoted = { id: string; name: string; price: string; created_at: string };

export function AdminSearch() {
  const isClient = useIsClient();
  const client = useQueryClient();
  const [term, setTerm] = useState("");
  const [words, setWords] = useState("");
  const [productQuery, setProductQuery] = useState("");
  const report = useQuery({ queryKey: ["admin-search-analytics"], queryFn: () => apiFetch<SearchReport>("/api/admin/search/analytics"), enabled: isClient });
  const synonyms = useQuery({ queryKey: ["admin-search-synonyms"], queryFn: () => apiFetch<Synonym[]>("/api/admin/search/synonyms"), enabled: isClient });
  const products = useQuery({ queryKey: ["admin-search-products", productQuery], queryFn: () => apiFetch<ProductPage>(`/api/products?q=${encodeURIComponent(productQuery)}&limit=8`), enabled: isClient && productQuery.trim().length >= 2 });
  const promoted = useQuery({ queryKey: ["admin-search-promotions"], queryFn: () => apiFetch<Promoted[]>("/api/admin/search/promotions"), enabled: isClient });
  const saveSynonym = useMutation({
    mutationFn: () => apiFetch<Synonym>("/api/admin/search/synonyms", { method: "PUT", body: JSON.stringify({ term, synonyms: words.split(",").map((word) => word.trim()).filter(Boolean) }) }),
    onSuccess: async () => { toast.success("Search synonyms saved."); setTerm(""); setWords(""); await client.invalidateQueries({ queryKey: ["admin-search-synonyms"] }); },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Synonyms could not be saved."),
  });
  const removeSynonym = useMutation({
    mutationFn: (value: string) => apiFetch<void>(`/api/admin/search/synonyms/${encodeURIComponent(value)}`, { method: "DELETE" }),
    onSuccess: async () => { toast.success("Synonym removed."); await client.invalidateQueries({ queryKey: ["admin-search-synonyms"] }); },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Synonym could not be removed."),
  });
  const promotion = useMutation({
    mutationFn: (product: Product) => apiFetch<void>(`/api/admin/search/promotions/${product.id}`, { method: "PUT" }),
    onSuccess: async () => { toast.success("Product promoted in relevant search results."); await client.invalidateQueries({ queryKey: ["admin-search-promotions"] }); },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Promotion could not be saved."),
  });
  const unpromote = useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/api/admin/search/promotions/${id}`, { method: "DELETE" }),
    onSuccess: async () => { toast.success("Promotion removed."); await client.invalidateQueries({ queryKey: ["admin-search-promotions"] }); },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Promotion could not be removed."),
  });

  return <div>
    <SectionHeading description="Recorded search activity from the last 30 days. No customer profile data is shown here." eyebrow="Store intelligence" title="Search analytics" />
    {report.isPending ? <div className="mt-6 grid gap-3 sm:grid-cols-3">{[1, 2, 3].map((key) => <Skeleton className="h-24 rounded-2xl" key={key} />)}</div> : report.isError ? <div className="mt-6 rounded-2xl border border-destructive/30 p-5 text-sm">Search analytics are temporarily unavailable. {report.error.message}<Button className="ml-3" onClick={() => void report.refetch()} variant="outline">Retry</Button></div> : <>
      <div className="mt-6 grid gap-3 sm:grid-cols-3">
        <Metric icon={<SearchCheck />} label="Search impressions" value={report.data.impressions} />
        <Metric icon={<Sparkles />} label="Product clicks" value={report.data.clicks} />
        <Metric icon={<SearchCheck />} label="Attributed conversions" value={report.data.conversions} />
      </div>
      {!report.data.conversion_attribution_available && <p className="mt-3 text-xs text-muted-foreground">Conversion attribution is not yet connected to verified order payment events; the conversion metric stays unreported until those events are recorded.</p>}
      <div className="mt-7 grid gap-5 xl:grid-cols-2">
        <section className="rounded-2xl border border-border p-5"><h2 className="font-heading text-xl">Popular searches</h2>{report.data.popular.length ? <div className="mt-3 divide-y divide-border">{report.data.popular.map((item) => <div className="flex items-center justify-between gap-4 py-3" key={item.query}><div className="min-w-0"><p className="truncate text-sm font-medium">{item.query}</p><p className="mt-1 text-xs text-muted-foreground">{item.impressions} searches · {item.clicks} clicks</p></div><Badge variant="secondary">{item.conversion_rate ? `${(item.conversion_rate * 100).toFixed(1)}%` : "—"}</Badge></div>)}</div> : <p className="mt-3 text-sm text-muted-foreground">No search activity has been recorded yet.</p>}</section>
        <section className="rounded-2xl border border-border p-5"><h2 className="font-heading text-xl">Searches with no results</h2>{report.data.no_results.length ? <div className="mt-3 divide-y divide-border">{report.data.no_results.map((item) => <div className="flex justify-between gap-4 py-3 text-sm" key={item.query}><span className="truncate">{item.query}</span><span className="shrink-0 text-muted-foreground">{item.searches} searches</span></div>)}</div> : <p className="mt-3 text-sm text-muted-foreground">No zero-result searches were recorded in this period.</p>}</section>
      </div>
    </>}
    <div className="mt-7 grid gap-5 xl:grid-cols-2">
      <section className="rounded-2xl border border-border p-5"><h2 className="font-heading text-xl">Search synonyms</h2><p className="mt-1 text-xs text-muted-foreground">Match related customer terms to the same catalog search.</p><form className="mt-4 grid gap-2 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); saveSynonym.mutate(); }}><Input aria-label="Search term" onChange={(event) => setTerm(event.target.value)} placeholder="Search term" value={term} /><Input aria-label="Comma-separated synonyms" onChange={(event) => setWords(event.target.value)} placeholder="Synonyms, comma separated" value={words} /><Button className="rounded-full sm:col-span-2" disabled={saveSynonym.isPending || !term.trim() || !words.trim()}>{saveSynonym.isPending ? <LoaderCircle className="size-4 animate-spin" /> : null}Save synonyms</Button></form>{synonyms.isPending ? <Skeleton className="mt-4 h-20" /> : synonyms.isError ? <div className="mt-4 flex items-center justify-between gap-3 text-sm text-destructive"><span>Synonyms could not be loaded: {synonyms.error.message}</span><Button onClick={() => void synonyms.refetch()} size="sm" variant="outline">Retry</Button></div> : synonyms.data.length === 0 ? <p className="mt-4 text-sm text-muted-foreground">No synonyms have been configured.</p> : <div className="mt-4 divide-y divide-border">{synonyms.data.map((item) => <div className="flex items-center justify-between gap-3 py-3" key={item.term}><p className="min-w-0 text-sm"><strong>{item.term}</strong><span className="text-muted-foreground"> · {item.synonyms.join(", ")}</span></p><Button aria-label={`Remove ${item.term} synonym`} className="size-8 shrink-0 rounded-full" disabled={removeSynonym.isPending} onClick={() => removeSynonym.mutate(item.term)} size="icon" variant="ghost"><Trash2 className="size-4" /></Button></div>)}</div>}</section>
      <section className="rounded-2xl border border-border p-5"><h2 className="font-heading text-xl">Promoted products</h2><p className="mt-1 text-xs text-muted-foreground">Select a catalog product to feature for relevant searches.</p><Input className="mt-4" onChange={(event) => setProductQuery(event.target.value)} placeholder="Find a product by name" value={productQuery} />{products.isFetching && <Skeleton className="mt-3 h-20" />}{products.data?.items.map((product) => <div className="flex items-center justify-between gap-4 border-b border-border py-3" key={product.id}><div className="min-w-0"><p className="truncate text-sm font-medium">{product.name}</p><p className="text-xs text-muted-foreground">{formatPrice(product.price)}</p></div><Button className="rounded-full" disabled={promotion.isPending || promoted.data?.some((item) => item.id === product.id)} onClick={() => promotion.mutate(product)} size="sm" variant="outline">{promoted.data?.some((item) => item.id === product.id) ? "Promoted" : "Promote"}</Button></div>)}{promoted.isPending ? <Skeleton className="mt-3 h-16" /> : promoted.isError ? <div className="mt-3 flex items-center justify-between gap-3 text-sm text-destructive"><span>Promotions could not be loaded: {promoted.error.message}</span><Button onClick={() => void promoted.refetch()} size="sm" variant="outline">Retry</Button></div> : (promoted.data?.length ?? 0) === 0 ? <p className="mt-4 text-sm text-muted-foreground">No products are promoted in search.</p> : <div className="mt-4 border-t border-border pt-3">{promoted.data?.map((item) => <div className="flex items-center justify-between gap-3 py-2" key={item.id}><span className="truncate text-sm">{item.name}</span><Button className="size-8 shrink-0 rounded-full" disabled={unpromote.isPending} onClick={() => unpromote.mutate(item.id)} size="icon" variant="ghost"><Trash2 className="size-4" /></Button></div>)}</div>}</section>
    </div>
  </div>;
}

function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: number }) {
  return <div className="rounded-2xl border border-border bg-background p-4"><div className="flex items-center gap-2 text-primary">{icon}<span className="text-xs text-muted-foreground">{label}</span></div><p className="mt-3 text-2xl font-semibold tabular-nums">{value.toLocaleString()}</p></div>;
}
