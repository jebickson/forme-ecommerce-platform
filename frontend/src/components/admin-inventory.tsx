"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownToLine, Boxes, ClipboardList, LoaderCircle, Search, X } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { StockBadge } from "@/components/stock-availability";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

type InventoryProduct = {
  id: string;
  name: string;
  sku: string;
  stock_quantity: number;
  low_stock_threshold: number;
  is_active: boolean;
  is_published: boolean;
  units_sold: number;
  daily_sales_rate: number;
  days_until_depletion: number | null;
  recommended_restock_quantity: number;
};

type InventoryMovement = {
  id: string;
  kind: string;
  delta: number;
  quantity_before: number;
  quantity_after: number;
  reason: string | null;
  actor_id: string | null;
  reservation_id: string | null;
  created_at: string;
};

type Page<T> = { items: T[]; total: number; offset: number; limit: number };
type Adjustment = { delta: number; reason: string; request_id: string; expected_stock_quantity: number };
const endpoint = "/api/admin/inventory";
const pageSize = 25;
const field = "h-10 w-full rounded-xl border border-input bg-background px-3 text-sm focus-visible:outline-2 focus-visible:outline-ring";
const amount = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

async function refreshInventory(client: ReturnType<typeof useQueryClient>, productId: string) {
  await Promise.all([
    client.invalidateQueries({ queryKey: ["admin-inventory"] }),
    client.invalidateQueries({ queryKey: ["admin-products"] }),
    client.invalidateQueries({ queryKey: ["products"] }),
    client.invalidateQueries({ queryKey: ["product", productId] }),
    client.invalidateQueries({ queryKey: ["recommendations"] }),
    client.invalidateQueries({ queryKey: ["search-suggestions"] }),
  ]);
}

function Paging({ offset, total, label, onChange }: {
  offset: number;
  total: number;
  label: string;
  onChange: (page: number) => void;
}) {
  if (total === 0) return null;
  return (
    <nav aria-label={label} className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="text-muted-foreground">{offset + 1}–{Math.min(offset + pageSize, total)} of {total}</span>
      <div className="flex gap-2">
        <Button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - pageSize))} type="button" variant="outline">Previous</Button>
        <Button disabled={offset + pageSize >= total} onClick={() => onChange(offset + pageSize)} type="button" variant="outline">Next</Button>
      </div>
    </nav>
  );
}

export function AdminInventory() {
  const isClient = useIsClient();
  const [search, setSearch] = useState("");
  const [q, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("name");
  const [days, setDays] = useState(30);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<InventoryProduct | null>(null);
  const filters = new URLSearchParams({ sort, days: String(days) });
  if (q) filters.set("q", q);
  if (status) filters.set("status", status);
  const list = useQuery({
    queryKey: ["admin-inventory", "list", filters.toString(), offset],
    queryFn: ({ signal }) => apiFetch<Page<InventoryProduct>>(`${endpoint}?${filters}&offset=${offset}&limit=${pageSize}`, { signal, cache: "no-store" }),
    enabled: isClient,
    retry: false,
  });
  const exportCsv = useMutation({
    mutationFn: async () => {
      const response = await fetch(`${endpoint}/export?${filters}`, { credentials: "same-origin", cache: "no-store" });
      if (!response.ok || !response.headers.get("content-type")?.includes("text/csv")) {
        const detail = await response.json().catch(() => null);
        throw new Error(typeof detail?.detail === "string" ? detail.detail : "The inventory report couldn’t be exported.");
      }
      const link = document.createElement("a");
      const url = URL.createObjectURL(await response.blob());
      link.href = url;
      link.download = "jebicksonshop-inventory.csv";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
    onError: (error) => toast.error(error.message),
  });
  const currentProduct = selected && (list.data?.items.find(({ id }) => id === selected.id) ?? selected);

  return (
    <div className="min-w-0 py-3">
      <SectionHeading
        action={
          <Button className="rounded-full" disabled={exportCsv.isPending || list.isPending} onClick={() => exportCsv.mutate()} type="button" variant="outline">
            {exportCsv.isPending ? <LoaderCircle aria-hidden="true" className="animate-spin" /> : <ArrowDownToLine aria-hidden="true" />} Export CSV
          </Button>
        }
        description="Review available stock, change alert thresholds, and plan replenishment using recent sales."
        eyebrow="Store administration"
        title="Inventory"
      />
      <div className="mb-5 grid gap-3 rounded-3xl border border-border bg-card p-4 sm:grid-cols-3 xl:grid-cols-[minmax(15rem,2fr)_1fr_1fr_1fr]">
        <form className="sm:col-span-3 xl:col-span-1" onSubmit={(event) => {
          event.preventDefault();
          setQuery(search.trim());
          setOffset(0);
        }}>
          <label className="form-label" htmlFor="inventory-search">Search inventory</label>
          <div className="flex gap-2">
            <Input className="h-10 rounded-xl" id="inventory-search" maxLength={100} onChange={(event) => setSearch(event.target.value)} placeholder="Product or SKU" value={search} />
            <Button aria-label="Search inventory" className="h-10 rounded-xl" size="icon" type="submit" variant="outline"><Search aria-hidden="true" /></Button>
          </div>
        </form>
        <div>
          <label className="form-label" htmlFor="inventory-status">Availability</label>
          <select className={field} id="inventory-status" onChange={(event) => { setStatus(event.target.value); setOffset(0); }} value={status}>
            <option value="">All stock levels</option>
            <option value="in_stock">In stock</option>
            <option value="low_stock">Low stock</option>
            <option value="out_of_stock">Out of stock</option>
          </select>
        </div>
        <div>
          <label className="form-label" htmlFor="inventory-sort">Sort by</label>
          <select className={field} id="inventory-sort" onChange={(event) => { setSort(event.target.value); setOffset(0); }} value={sort}>
            <option value="name">Product name</option>
            <option value="stock_asc">Least stock</option>
            <option value="stock_desc">Most stock</option>
            <option value="fast_selling">Fastest selling</option>
            <option value="slow_selling">Slowest selling</option>
          </select>
        </div>
        <div>
          <label className="form-label" htmlFor="inventory-period">Sales period</label>
          <select className={field} id="inventory-period" onChange={(event) => { setDays(Number(event.target.value)); setOffset(0); }} value={days}>
            <option value="7">7 days</option>
            <option value="30">30 days</option>
            <option value="60">60 days</option>
            <option value="90">90 days</option>
          </select>
        </div>
      </div>
      {list.isPending ? (
        <div aria-busy="true" aria-label="Loading inventory" className="grid gap-3">
          <Skeleton className="h-12 rounded-xl" /><Skeleton className="h-28 rounded-xl" /><Skeleton className="h-28 rounded-xl" />
        </div>
      ) : list.isError ? (
        <EmptyState action={<Button onClick={() => void list.refetch()} type="button" variant="outline">Retry</Button>} description={list.error.message} error title="Inventory unavailable" />
      ) : !list.data.items.length ? (
        <EmptyState
          action={offset > 0 ? <Button onClick={() => setOffset(Math.max(0, offset - pageSize))} type="button" variant="outline">Previous page</Button> : undefined}
          description="Try a different product name, SKU, or stock filter."
          title="No inventory matches"
        />
      ) : (
        <div className="space-y-4 rounded-3xl border border-border bg-card p-4 sm:p-5">
          <div className="grid gap-2">
            {list.data.items.map((product) => (
              <div key={product.id}>
                <div className="grid min-w-0 items-center gap-3 rounded-2xl border border-border p-3 md:grid-cols-[minmax(10rem,1.2fr)_minmax(8rem,.65fr)_minmax(10rem,1fr)_auto]">
                <div className="min-w-0">
                  <h2 className="break-words text-sm font-semibold">{product.name}</h2>
                  <p className="break-words text-xs text-muted-foreground">{product.sku}{!product.is_active ? " · Inactive" : !product.is_published ? " · Unpublished" : ""}</p>
                </div>
                <div>
                  <StockBadge product={product} />
                  <p className="mt-1 text-xs tabular-nums text-muted-foreground">{product.stock_quantity} available · threshold {product.low_stock_threshold}</p>
                </div>
                <div className="text-xs leading-5 tabular-nums text-muted-foreground">
                  <p>{product.units_sold} sold · {amount.format(product.daily_sales_rate)}/day</p>
                  <p>{product.days_until_depletion == null ? "No depletion estimate" : `Estimated ${amount.format(product.days_until_depletion)} days left`}</p>
                  <p>{product.recommended_restock_quantity > 0 ? `Suggested restock: ${product.recommended_restock_quantity}` : "No restock suggested"}</p>
                </div>
                <Button
                  aria-expanded={selected?.id === product.id}
                  aria-label={`Manage stock for ${product.name}`}
                  className="w-fit rounded-full"
                  onClick={() => setSelected(selected?.id === product.id ? null : product)}
                  type="button"
                  variant="outline"
                ><Boxes aria-hidden="true" /> Manage stock</Button>
                </div>
                {selected?.id === product.id && <InventoryDetails onClose={() => setSelected(null)} onUpdate={(patch) => setSelected((old) => old?.id === product.id ? { ...old, ...patch } : old)} product={product} />}
              </div>
            ))}
          </div>
          <Paging label="Inventory pages" offset={offset} onChange={setOffset} total={list.data.total} />
        </div>
      )}
      {currentProduct && !list.data?.items.some(({ id }) => id === currentProduct.id) && (
        <InventoryDetails key={currentProduct.id} onClose={() => setSelected(null)} onUpdate={(patch) => setSelected((old) => old?.id === currentProduct.id ? { ...old, ...patch } : old)} product={currentProduct} />
      )}
    </div>
  );
}

function InventoryDetails({ product, onClose, onUpdate }: {
  product: InventoryProduct;
  onClose: () => void;
  onUpdate: (patch: Partial<Pick<InventoryProduct, "stock_quantity" | "low_stock_threshold">>) => void;
}) {
  const client = useQueryClient();
  const [stock, setStock] = useState(String(product.stock_quantity));
  const [reason, setReason] = useState("");
  const [threshold, setThreshold] = useState(String(product.low_stock_threshold));
  const [movementOffset, setMovementOffset] = useState(0);
  const [formError, setFormError] = useState("");
  const pendingAdjustment = useRef<Adjustment | null>(null);
  const path = `${endpoint}/${encodeURIComponent(product.id)}`;
  const history = useQuery({
    queryKey: ["admin-inventory", "movements", product.id, movementOffset],
    queryFn: ({ signal }) => apiFetch<Page<InventoryMovement>>(`${path}/movements?offset=${movementOffset}&limit=${pageSize}`, { signal, cache: "no-store" }),
    retry: false,
  });
  const adjust = useMutation({
    mutationFn: (payload: Adjustment) => apiFetch<Pick<InventoryProduct, "stock_quantity">>(`${path}/adjust`, { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: async (result) => {
      pendingAdjustment.current = null;
      setStock(String(result.stock_quantity));
      onUpdate({ stock_quantity: result.stock_quantity });
      setReason("");
      setMovementOffset(0);
      setFormError("");
      toast.success("Stock adjusted.");
      await refreshInventory(client, product.id);
    },
    onError: async (error) => {
      setFormError(error.message);
      if (error instanceof ApiError && [400, 409, 422].includes(error.status)) {
        pendingAdjustment.current = null;
        await refreshInventory(client, product.id);
      }
    },
  });
  const saveThreshold = useMutation({
    mutationFn: (value: number) => apiFetch(`${path}/threshold`, { method: "PATCH", body: JSON.stringify({ low_stock_threshold: value }) }),
    onSuccess: async (_, value) => {
      onUpdate({ low_stock_threshold: value });
      toast.success("Low-stock threshold updated.");
      await refreshInventory(client, product.id);
    },
  });
  const stockInput = stock.trim();
  const thresholdInput = threshold.trim();
  const target = Number(stockInput);
  const thresholdValue = Number(thresholdInput);
  const stockValid = Boolean(stockInput) && Number.isSafeInteger(target) && target >= 0;
  const thresholdValid = Boolean(thresholdInput) && Number.isSafeInteger(thresholdValue) && thresholdValue >= 0;

  return (
    <section aria-label={`Inventory details for ${product.name}`} className="mt-6 rounded-3xl border border-border bg-card p-4 sm:p-6">
      <div className="mb-5 flex items-start justify-between gap-3">
        <div><p className="eyebrow mb-2">Stock management</p><h2 className="font-heading text-2xl tracking-tight">{product.name}</h2></div>
        <Button aria-label="Close stock management" onClick={onClose} size="icon" type="button" variant="ghost"><X aria-hidden="true" /></Button>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <form className="space-y-3 rounded-2xl border border-border p-4" onSubmit={(event) => {
          event.preventDefault();
          if (adjust.isPending || !stockValid || !reason.trim()) return;
          if (!pendingAdjustment.current && target === product.stock_quantity) return;
          pendingAdjustment.current ??= { delta: target - product.stock_quantity, reason: reason.trim(), request_id: crypto.randomUUID(), expected_stock_quantity: product.stock_quantity };
          setFormError("");
          adjust.mutate(pendingAdjustment.current);
        }}>
          <div>
            <h3 className="text-sm font-semibold">Adjust stock</h3>
            <p className="mt-1 text-xs text-muted-foreground">Current availability: {product.stock_quantity}</p>
          </div>
          <div>
            <label className="form-label" htmlFor="inventory-stock">New available quantity</label>
            <Input className="h-10 rounded-xl" disabled={adjust.isPending} id="inventory-stock" min="0" onChange={(event) => { setStock(event.target.value); pendingAdjustment.current = null; }} required step="1" type="number" value={stock} />
          </div>
          <div>
            <label className="form-label" htmlFor="inventory-reason">Adjustment reason</label>
            <Textarea className="rounded-xl" disabled={adjust.isPending} id="inventory-reason" maxLength={500} onChange={(event) => { setReason(event.target.value); pendingAdjustment.current = null; }} placeholder="e.g. supplier delivery or damaged stock" required value={reason} />
          </div>
          {formError && <p className="field-error" role="alert">{formError}</p>}
          <Button className="rounded-full" disabled={adjust.isPending || !stockValid || (!formError && target === product.stock_quantity) || !reason.trim()} type="submit">
            {adjust.isPending ? "Saving…" : "Save adjustment"}
          </Button>
        </form>
        <form className="space-y-3 rounded-2xl border border-border p-4" onSubmit={(event) => {
          event.preventDefault();
          if (thresholdValid && !saveThreshold.isPending) saveThreshold.mutate(thresholdValue);
        }}>
          <div>
            <h3 className="text-sm font-semibold">Stock alerts</h3>
            <p className="mt-1 text-xs text-muted-foreground">Receive a low-stock alert when availability reaches this level.</p>
          </div>
          <div>
            <label className="form-label" htmlFor="inventory-threshold">Low-stock threshold</label>
            <Input className="h-10 rounded-xl" disabled={saveThreshold.isPending} id="inventory-threshold" min="0" onChange={(event) => setThreshold(event.target.value)} required step="1" type="number" value={threshold} />
          </div>
          {saveThreshold.isError && <p className="field-error" role="alert">{saveThreshold.error.message}</p>}
          <Button className="rounded-full" disabled={saveThreshold.isPending || !thresholdValid || thresholdValue === product.low_stock_threshold} type="submit" variant="outline">
            {saveThreshold.isPending ? "Saving…" : "Save threshold"}
          </Button>
        </form>
      </div>
      <div className="mt-6">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold"><ClipboardList aria-hidden="true" className="size-4" /> Movement history</h3>
        {history.isPending ? (
          <Skeleton aria-label="Loading stock movements" className="h-24 rounded-xl" />
        ) : history.isError ? (
          <div className="flex flex-wrap items-center gap-2 text-sm"><p role="alert">{history.error.message}</p><Button onClick={() => void history.refetch()} type="button" variant="outline">Retry</Button></div>
        ) : !history.data.items.length ? (
          <p className="rounded-xl border border-dashed border-border p-4 text-sm text-muted-foreground">No stock movements recorded.</p>
        ) : (
          <div className="space-y-3">
            <ul className="divide-y divide-border rounded-xl border border-border">
              {history.data.items.map((movement) => (
                <li className="flex flex-wrap items-start justify-between gap-2 p-3 text-xs" key={movement.id}>
                  <div className="min-w-0">
                    <p className="font-medium capitalize">{movement.kind.replaceAll("_", " ")}</p>
                    {movement.reason && <p className="mt-1 break-words text-muted-foreground">{movement.reason}</p>}
                    {movement.actor_id && <p className="break-all text-muted-foreground">Actor: {movement.actor_id}</p>}
                    {movement.reservation_id && <p className="break-all text-muted-foreground">Reservation: {movement.reservation_id}</p>}
                  </div>
                  <div className="tabular-nums sm:text-right">
                    <p className="font-medium">{movement.delta > 0 ? "+" : ""}{movement.delta} · {movement.quantity_before} → {movement.quantity_after}</p>
                    <time className="text-muted-foreground" dateTime={movement.created_at}>{new Date(movement.created_at).toLocaleString()}</time>
                  </div>
                </li>
              ))}
            </ul>
            <Paging label="Movement history pages" offset={movementOffset} onChange={setMovementOffset} total={history.data.total} />
          </div>
        )}
      </div>
    </section>
  );
}
