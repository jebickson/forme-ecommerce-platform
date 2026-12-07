"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Eye, MousePointerClick, ShoppingBag, Sparkles } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { Product } from "@/lib/types";

type Config = { sections: Record<string, boolean>; limits: Record<string, number>; weights: Record<string, number> };
type Report = {
  period_days: number;
  impressions: number;
  clicks: number;
  conversions: number;
  partial?: boolean;
  trending_products: { product: Product; activity: number }[];
  config: Config;
};

const sectionNames: Record<string, string> = {
  home: "Homepage recommendations",
  similar: "Similar products",
  frequently_bought: "Frequently bought together",
  recently_viewed: "Recently viewed products",
};

export function AdminRecommendations() {
  const client = useQueryClient();
  const [config, setConfig] = useState<Config | null>(null);
  const [saving, setSaving] = useState(false);
  const report = useQuery({
    queryKey: ["admin-recommendations"],
    queryFn: () => apiFetch<Report>("/api/admin/recommendations"),
    staleTime: 30_000,
  });

  const activeConfig = config ?? report.data?.config ?? null;

  async function save() {
    if (!activeConfig) return;
    setSaving(true);
    try {
      await apiFetch<Config>("/api/admin/recommendations/config", { method: "PATCH", body: JSON.stringify(activeConfig) });
      await client.invalidateQueries({ queryKey: ["admin-recommendations"] });
      toast.success("Recommendation settings saved.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Recommendation settings could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (report.isPending) return <div className="grid gap-4 md:grid-cols-3">{Array.from({ length: 3 }, (_, i) => <Skeleton className="h-28 rounded-[22px]" key={i} />)}</div>;
  if (report.isError) return <EmptyState error title="Recommendation data unavailable" description={report.error.message} action={<Button variant="outline" onClick={() => void report.refetch()}>Try again</Button>} />;

  const ctr = report.data.impressions ? (report.data.clicks / report.data.impressions) * 100 : 0;
  return (
    <div className="space-y-7">
      <header>
        <p className="eyebrow">Product discovery</p>
        <h1 className="mt-2 font-heading text-3xl tracking-tight sm:text-4xl">Recommendations</h1>
        <p className="mt-2 text-sm text-muted-foreground">Recorded storefront activity over the last {report.data.period_days} days. Metrics are based on saved impressions, clicks and confirmed purchases.</p>
      </header>

      {report.data.partial && <p role="status" className="rounded-xl bg-muted p-3 text-sm text-muted-foreground">Some purchase statistics are temporarily unavailable. The activity counts below remain from recorded events.</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {[
        ["Impressions", report.data.impressions, Eye] as const,
          ["Clicks", report.data.clicks, MousePointerClick] as const,
          ["Click-through rate", `${ctr.toFixed(1)}%`, Sparkles] as const,
          ["Purchase rate", `${report.data.clicks ? ((report.data.conversions / report.data.clicks) * 100).toFixed(1) : "0.0"}%`, ShoppingBag] as const,
          ["Confirmed conversions", report.data.conversions, ShoppingBag] as const,
        ].map(([label, value, Icon]) => {
          const Symbol: LucideIcon = Icon;
          return <div className="rounded-[22px] border border-border bg-card p-5" key={String(label)}><Symbol aria-hidden="true" className="size-5 text-primary" /><p className="mt-4 text-xs text-muted-foreground">{label}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p></div>;
        })}
      </div>

      <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
        <h2 className="font-heading text-2xl tracking-tight">Trending products</h2>
        {report.data.trending_products.length ? <div className="mt-4 divide-y divide-border">{report.data.trending_products.map(({ product, activity }) => <div className="flex items-center justify-between gap-4 py-3" key={product.id}><div className="min-w-0"><p className="truncate text-sm font-medium">{product.name}</p><p className="mt-1 text-xs text-muted-foreground">{activity} recorded activity · {formatPrice(product.price)}</p></div><span className="shrink-0 text-xs text-muted-foreground">{product.stock_quantity > 0 ? "In stock" : "Out of stock"}</span></div>)}</div> : <p className="mt-3 text-sm text-muted-foreground">No recommendation interactions or completed sales have been recorded in this period.</p>}
      </section>

      {activeConfig && <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4"><div><h2 className="font-heading text-2xl tracking-tight">Section controls</h2><p className="mt-1 text-xs text-muted-foreground">Changes apply to future recommendation requests.</p></div><Button className="rounded-full" disabled={saving} onClick={() => void save()}>{saving ? "Saving…" : "Save settings"}</Button></div>
        <div className="mt-5 grid gap-x-6 gap-y-4 sm:grid-cols-2">{Object.entries(activeConfig.sections).map(([key, enabled]) => <label className="flex items-center gap-3 text-sm" key={key}><input checked={enabled} className="size-4 accent-primary" onChange={(event) => setConfig({ ...activeConfig, sections: { ...activeConfig.sections, [key]: event.target.checked } })} type="checkbox" />{sectionNames[key] ?? key}</label>)}</div>
        <div className="mt-6 grid gap-4 border-t border-border pt-5 sm:grid-cols-2 lg:grid-cols-4">{Object.entries(activeConfig.limits).map(([key, value]) => <label className="text-xs font-medium" key={key}>{sectionNames[key] ?? key} · item limit<Input className="mt-2 h-10 rounded-xl" max={24} min={1} onChange={(event) => setConfig({ ...activeConfig, limits: { ...activeConfig.limits, [key]: Number(event.target.value) } })} type="number" value={value} /></label>)}</div>
        <div className="mt-6 grid gap-4 border-t border-border pt-5 sm:grid-cols-3">{Object.entries(activeConfig.weights).map(([key, value]) => <label className="text-xs font-medium capitalize" key={key}>{key} score weight<Input className="mt-2 h-10 rounded-xl" max={1} min={0} onChange={(event) => setConfig({ ...activeConfig, weights: { ...activeConfig.weights, [key]: Number(event.target.value) } })} step={0.05} type="number" value={value} /></label>)}</div>
        <p className="mt-3 text-xs text-muted-foreground">Weights must add up to 1. Content similarity uses CPU-based TF-IDF; behavioral and popularity scores use recorded activity and completed orders.</p>
      </section>}
    </div>
  );
}
