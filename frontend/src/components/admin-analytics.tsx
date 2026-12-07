"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import { apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { Category, ProductPage } from "@/lib/types";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { useIsClient } from "@/lib/use-is-client";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type OrderAnalytics = {
  currency: "INR"; timezone: "Asia/Kolkata"; start_date: string; end_date: string;
  current: { paid_orders: number; captured_order_total: number; gross_items: number; discounts: number; purchasing_customers: number; repeat_customers: number; returning_customers: number };
  previous: { paid_orders: number; captured_order_total: number; gross_items: number; discounts: number; purchasing_customers: number; repeat_customers: number; returning_customers: number };
  total_orders: number; previous_total_orders: number; order_statuses: { status: string; orders: number }[];
  daily_orders: { date: string; orders: number; discounts: number }[];
  top_products: { product_id: string; name: string; quantity: number; sales: number }[];
  underperforming_products: { product_id: string; name: string; quantity: number; sales: number }[];
  coupons: { code: string; redemptions: number; discount: number }[];
};
type PaymentAnalytics = {
  captured_revenue_paise: number; completed_refunds_paise: number; net_revenue_paise: number;
  previous_captured_revenue_paise: number; previous_completed_refunds_paise: number; previous_net_revenue_paise: number;
  captured_payments: number; payment_statuses: { status: string; count: number }[];
  daily: { date: string; captured_paise: number; refund_paise: number; payments: number }[];
};
type CustomerAnalytics = { total_customers: number; previous_total_customers: number; new_customers: number; previous_new_customers: number };
type ProductMetrics = { total_products: number; low_stock_products: number; out_of_stock_products: number; total_categories: number };

const indiaToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
const subtractDays = (value: string, days: number) => {
  const [y, m, d] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d - days));
  return date.toISOString().slice(0, 10);
};
const percentageChange = (current: number, previous: number) =>
  previous <= 0 ? (current > 0 ? null : 0) : ((current - previous) / previous) * 100;

export function AdminAnalytics() {
  const isClient = useIsClient();
  const today = indiaToday();
  const [preset, setPreset] = useState("7");
  const [startDate, setStartDate] = useState(subtractDays(today, 6));
  const [endDate, setEndDate] = useState(today);
  const [grouping, setGrouping] = useState("daily");
  const query = new URLSearchParams({ start_date: startDate, end_date: endDate }).toString();
  const opts = { enabled: isClient && startDate <= endDate, staleTime: 60_000, refetchInterval: 300_000 };
  const orders = useQuery({ ...opts, queryKey: ["admin-analytics-orders", startDate, endDate], queryFn: () => apiFetch<OrderAnalytics>(`/api/admin/analytics?${query}`) });
  const payments = useQuery({ ...opts, queryKey: ["admin-analytics-payments", startDate, endDate], queryFn: () => apiFetch<PaymentAnalytics>(`/api/admin/payment-analytics?${query}`) });
  const products = useQuery({ ...opts, queryKey: ["admin-analytics-products"], queryFn: () => apiFetch<ProductMetrics>("/api/admin/product-metrics") });
  const customerAnalytics = useQuery({ ...opts, queryKey: ["admin-analytics-new-customers", startDate, endDate], queryFn: () => apiFetch<CustomerAnalytics>(`/api/admin/customer-analytics?${query}`) });
  const series = useMemo(() => {
    const daily = payments.data?.daily ?? [];
    const grouped = new Map<string, { revenue: number; payments: number; orders: number }>();
    const groupLabel = (value: string) => {
      if (grouping === "weekly") {
        const [y, m, d] = value.split("-").map(Number);
        const date = new Date(Date.UTC(y, m - 1, d));
        date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
        return date.toISOString().slice(0, 10);
      }
      if (grouping === "monthly") return value.slice(0, 7);
      if (grouping === "yearly") return value.slice(0, 4);
      return value;
    };
    for (const row of daily) {
      const label = groupLabel(row.date);
      const value = grouped.get(label) ?? { revenue: 0, payments: 0, orders: 0 };
      value.revenue += row.captured_paise - row.refund_paise;
      value.payments += row.payments;
      grouped.set(label, value);
    }
    for (const row of orders.data?.daily_orders ?? []) {
      const label = groupLabel(row.date);
      const value = grouped.get(label) ?? { revenue: 0, payments: 0, orders: 0 };
      value.orders += row.orders;
      grouped.set(label, value);
    }
    return [...grouped].map(([label, value]) => ({ label, ...value }));
  }, [grouping, orders.data, payments.data]);
  const catalog = useQuery({ ...opts, queryKey: ["analytics-catalog"], queryFn: () => apiFetch<ProductPage>("/api/products?limit=100") });
  const categoryQuery = useQuery({ ...opts, queryKey: ["analytics-categories"], queryFn: () => apiFetch<Category[]>("/api/categories") });
  const categorySales = useMemo(() => {
    const productsById = new Map((catalog.data?.items ?? []).map((product) => [product.id, product.category_id]));
    const names = new Map((categoryQuery.data ?? []).map((category) => [category.id, category.name]));
    const totals = new Map<string, number>();
    for (const product of orders.data?.top_products ?? []) {
      const categoryId = productsById.get(product.product_id);
      const label = categoryId ? (names.get(categoryId) ?? "Uncategorized") : "Unavailable / discontinued";
      totals.set(label, (totals.get(label) ?? 0) + product.sales);
    }
    return [...totals].sort((a, b) => b[1] - a[1]).map(([label, amount]) => ({ label, amount }));
  }, [catalog.data, categoryQuery.data, orders.data]);

  function selectPreset(value: string) {
    setPreset(value);
    const current = indiaToday();
    setEndDate(current);
    if (value === "today") setStartDate(current);
    else if (value === "7") setStartDate(subtractDays(current, 6));
    else if (value === "30") setStartDate(subtractDays(current, 29));
    else if (value === "month") setStartDate(`${current.slice(0, 7)}-01`);
    else if (value === "year") setStartDate(`${current.slice(0, 4)}-01-01`);
  }
  async function exportReport(format: "csv" | "xlsx" | "pdf") {
    if (!orders.data || !payments.data) return;
    try {
      const response = await fetch("/api/admin/analytics-export?format=" + format, {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ start_date: startDate, end_date: endDate }),
      });
      if (!response.ok) throw new Error("Report export is unavailable.");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = `sales-analytics-${startDate}-${endDate}.${format}`; link.click(); URL.revokeObjectURL(url);
    } catch { toast.error("Could not export this analytics report. Please retry."); }
  }

  if (orders.isPending && payments.isPending) return <div className="space-y-4"><Skeleton className="h-20 rounded-2xl" /><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }, (_, i) => <Skeleton className="h-28 rounded-2xl" key={i} />)}</div><Skeleton className="h-72 rounded-2xl" /></div>;
  const previous = orders.data?.previous;
  const current = orders.data?.current;
  const paymentTotal = payments.data?.payment_statuses.reduce((total, row) => total + row.count, 0) ?? 0;
  const successfulPayments = payments.data?.payment_statuses.filter((row) => ["captured", "refund_pending", "refunded"].includes(row.status)).reduce((total, row) => total + row.count, 0) ?? 0;
  const failedPayments = payments.data?.payment_statuses.find((row) => row.status === "failed")?.count ?? 0;
  const failed = [orders, payments, customerAnalytics, products, catalog, categoryQuery].filter((item) => item.isError);
  const metricCards = [
    { label: "Gross item sales", value: current ? formatPrice(current.gross_items) : "Unavailable", growth: percentageChange(current?.gross_items ?? 0, previous?.gross_items ?? 0) },
    { label: "Net revenue", value: payments.data ? formatPrice(payments.data.net_revenue_paise / 100) : "Unavailable", growth: payments.data ? percentageChange(payments.data.net_revenue_paise, payments.data.previous_net_revenue_paise) : null },
    { label: "Captured payments", value: payments.data?.captured_payments.toLocaleString("en-IN") ?? "Unavailable", growth: percentageChange(current?.paid_orders ?? 0, previous?.paid_orders ?? 0) },
    { label: "Average order value", value: current?.paid_orders ? formatPrice((payments.data?.captured_revenue_paise ?? 0) / 100 / current.paid_orders) : current ? formatPrice(0) : "Unavailable", growth: current?.paid_orders && previous?.paid_orders && payments.data ? percentageChange(payments.data.captured_revenue_paise / current.paid_orders, payments.data.previous_captured_revenue_paise / previous.paid_orders) : null },
    { label: "Refunds completed", value: payments.data ? formatPrice(payments.data.completed_refunds_paise / 100) : "Unavailable", growth: payments.data ? percentageChange(payments.data.completed_refunds_paise, payments.data.previous_completed_refunds_paise) : null },
    { label: "Discounts redeemed", value: current ? formatPrice(current.discounts) : "Unavailable", growth: percentageChange(current?.discounts ?? 0, previous?.discounts ?? 0) },
    { label: "Registered customers", value: customerAnalytics.data?.total_customers.toLocaleString("en-IN") ?? "Unavailable", growth: customerAnalytics.data ? percentageChange(customerAnalytics.data.total_customers, customerAnalytics.data.previous_total_customers) : null },
    { label: "New customers", value: customerAnalytics.data?.new_customers.toLocaleString("en-IN") ?? "Unavailable", growth: customerAnalytics.data ? percentageChange(customerAnalytics.data.new_customers, customerAnalytics.data.previous_new_customers) : null },
    { label: "Returning customers", value: current?.returning_customers.toLocaleString("en-IN") ?? "Unavailable", growth: percentageChange(current?.returning_customers ?? 0, previous?.returning_customers ?? 0) },
    { label: "Repeat purchase rate", value: current && current.purchasing_customers ? `${((current.repeat_customers / current.purchasing_customers) * 100).toFixed(1)}%` : current ? "No buyers" : "Unavailable", growth: current?.purchasing_customers && previous?.purchasing_customers ? percentageChange(current.repeat_customers / current.purchasing_customers, previous.repeat_customers / previous.purchasing_customers) : null },
    { label: "Payment success rate", value: payments.data && paymentTotal ? `${((successfulPayments / paymentTotal) * 100).toFixed(1)}%` : payments.data ? "No attempts" : "Unavailable", growth: null },
    { label: "Payment failure rate", value: payments.data && paymentTotal ? `${((failedPayments / paymentTotal) * 100).toFixed(1)}%` : payments.data ? "No attempts" : "Unavailable", growth: null },
    { label: "Total orders", value: orders.data?.total_orders.toLocaleString("en-IN") ?? "Unavailable", growth: orders.data ? percentageChange(orders.data.total_orders, orders.data.previous_total_orders) : null },
  ];

  return <div className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="eyebrow mb-2">Business intelligence · Asia/Kolkata</p><h1 className="font-heading text-3xl tracking-tight sm:text-4xl">Sales analytics</h1><p className="mt-2 text-sm text-muted-foreground">Verified captured payments, completed refunds and order snapshots.</p></div>
      <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => { void orders.refetch(); void payments.refetch(); void products.refetch(); void customerAnalytics.refetch(); void catalog.refetch(); void categoryQuery.refetch(); }}><RefreshCw className="size-4" /> Refresh</Button>{(["csv", "xlsx", "pdf"] as const).map((format) => <Button key={format} variant="outline" disabled={!orders.data || !payments.data} onClick={() => void exportReport(format)}><Download className="size-4" /> {format.toUpperCase()}</Button>)}</div>
    </header>
    <section className="flex flex-wrap items-end gap-3 rounded-2xl border border-border bg-background p-4" aria-label="Analytics filters">
      <label className="grid gap-1 text-xs text-muted-foreground">Period<select className="h-10 rounded-lg border border-input bg-background px-3 text-sm text-foreground" value={preset} onChange={(event) => selectPreset(event.target.value)}><option value="today">Today</option><option value="7">Last 7 Days</option><option value="30">Last 30 Days</option><option value="month">This Month</option><option value="year">This Year</option><option value="custom">Custom Date Range</option></select></label>
      {preset === "custom" && <><label className="grid gap-1 text-xs text-muted-foreground">From<input className="h-10 rounded-lg border border-input bg-background px-3 text-sm text-foreground" type="date" value={startDate} max={endDate} onChange={(event) => setStartDate(event.target.value)} /></label><label className="grid gap-1 text-xs text-muted-foreground">To<input className="h-10 rounded-lg border border-input bg-background px-3 text-sm text-foreground" type="date" value={endDate} min={startDate} max={today} onChange={(event) => setEndDate(event.target.value)} /></label></>}
      <label className="grid gap-1 text-xs text-muted-foreground">Chart grouping<select className="h-10 rounded-lg border border-input bg-background px-3 text-sm text-foreground" value={grouping} onChange={(event) => setGrouping(event.target.value)}><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label>
      <p className="pb-2 text-xs text-muted-foreground">{startDate} – {endDate} · INR</p>
    </section>
    {failed.length > 0 && <div role="alert" className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4 text-sm">Some analytics sources are unavailable. Their values are marked unavailable and are not treated as zero. <button className="ml-2 underline" onClick={() => failed.forEach((item) => void item.refetch())}>Retry</button></div>}
    {orders.isError && payments.isError && <p role="alert" className="rounded-xl border border-destructive/30 p-5 text-sm">Order and payment analytics could not be loaded. Check service health and retry.</p>}
    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{metricCards.map((card) => <article key={card.label} className="rounded-2xl border border-border bg-background p-4 sm:p-5"><p className="text-sm text-muted-foreground">{card.label}</p><p className="mt-3 break-words font-heading text-2xl tracking-tight sm:text-3xl">{card.value}</p><p className="mt-1 text-xs text-muted-foreground">{card.growth === null ? "No comparable period" : `${card.growth >= 0 ? "+" : ""}${card.growth.toFixed(1)}% vs previous period`}</p></article>)}</section>
    <div className="grid gap-4 xl:grid-cols-2"><AnalyticsChart title="Net sales by period" values={series.map((row) => ({ label: row.label, value: row.revenue / 100 }))} format={formatPrice} /><AnalyticsChart title="Orders by period" values={series.map((row) => ({ label: row.label, value: row.orders }))} format={(v) => v.toLocaleString("en-IN")} /></div>
    <div className="grid gap-4 xl:grid-cols-2"><DataList title="Order status distribution" rows={orders.data?.order_statuses.map((row) => ({ label: row.status.replaceAll("_", " "), value: row.orders.toLocaleString("en-IN") }))} /><DataList title="Payment outcomes" rows={payments.data?.payment_statuses.map((row) => ({ label: row.status.replaceAll("_", " "), value: row.count.toLocaleString("en-IN") }))} /></div>
    <div className="grid gap-4 xl:grid-cols-2"><DataList title="Category mix · top 100 sold products" rows={!orders.data || !catalog.data || !categoryQuery.data ? undefined : categorySales.map((row) => ({ label: row.label, value: formatPrice(row.amount) }))} /><DataList title="Best-selling products" rows={orders.data?.top_products.slice(0, 10).map((row) => ({ label: row.name, value: `${row.quantity} units · ${formatPrice(row.sales)}` }))} /></div>
    <div className="grid gap-4 xl:grid-cols-2"><DataList title="Underperforming products · sold in period" rows={orders.data?.underperforming_products.slice(0, 10).map((row) => ({ label: row.name, value: `${row.quantity} units · ${formatPrice(row.sales)}` }))} /><DataList title="Coupon performance" rows={orders.data?.coupons.map((row) => ({ label: row.code, value: `${row.redemptions} uses · ${formatPrice(row.discount)}` }))} /></div>
    {products.data && <section className="rounded-2xl border border-border bg-background p-5"><h2 className="font-heading text-lg">Inventory watch</h2><p className="mt-3 text-sm text-muted-foreground">{products.data.low_stock_products} low-stock products · {products.data.out_of_stock_products} out of stock · {products.data.total_products} total products</p></section>}
    <p className="text-xs text-muted-foreground">Revenue is reported from verified captures and provider-confirmed completed refunds. Product sales and discounts use immutable paid-order line snapshots. No profit estimate is shown.</p>
  </div>;
}

function AnalyticsChart({ title, values, format }: { title: string; values?: { label: string; value: number }[]; format: (value: number) => string }) {
  const seriesLabel = title.startsWith("Net") ? "Net revenue" : title.startsWith("Orders") ? "Orders" : "Captured payments";
  return <section className="min-w-0 rounded-2xl border border-border bg-background p-4 sm:p-5"><div className="mb-2 flex items-center justify-between gap-3"><h2 className="font-heading text-lg">{title}</h2><span className="text-xs text-muted-foreground">Asia/Kolkata</span></div>{!values ? <p className="py-12 text-center text-sm text-muted-foreground">Data unavailable.</p> : values.length === 0 ? <p className="py-12 text-center text-sm text-muted-foreground">No activity in this period.</p> : <div className="h-64 w-full" role="img" aria-label={title}><ResponsiveContainer width="100%" height="100%"><BarChart data={values} margin={{ top: 8, right: 8, bottom: 4, left: 4 }}><CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} /><XAxis dataKey="label" interval="preserveStartEnd" minTickGap={18} tick={{ fontSize: 10, fill: "var(--muted-foreground)" }} tickFormatter={(label: string) => label.length === 10 ? label.slice(5) : label} /><YAxis width={58} tick={{ fontSize: 10, fill: "var(--muted-foreground)" }} tickFormatter={(value: number) => title.startsWith("Net") ? `${Math.round(value / 1000)}k` : String(value)} /><Tooltip formatter={(value) => [format(Number(value ?? 0)), seriesLabel]} labelStyle={{ color: "var(--foreground)" }} contentStyle={{ background: "var(--card)", borderColor: "var(--border)", borderRadius: 12, color: "var(--foreground)" }} /><Legend formatter={() => seriesLabel} /><Bar dataKey="value" name={seriesLabel} fill="var(--chart-1)" radius={[5, 5, 0, 0]} maxBarSize={34} /></BarChart></ResponsiveContainer></div>}</section>;
}

function DataList({ title, rows }: { title: string; rows?: { label: string; value: string }[] }) {
  return <section className="rounded-2xl border border-border bg-background p-4 sm:p-5"><h2 className="mb-3 font-heading text-lg">{title}</h2>{!rows ? <p className="py-6 text-center text-sm text-muted-foreground">Data unavailable.</p> : rows.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">No activity in this period.</p> : <ul className="divide-y divide-border">{rows.map((row) => <li key={row.label} className="flex items-center justify-between gap-3 py-2.5 text-sm"><span className="truncate capitalize">{row.label}</span><span className="shrink-0 text-muted-foreground">{row.value}</span></li>)}</ul>}</section>;
}
