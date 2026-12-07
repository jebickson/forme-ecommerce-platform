"use client";

import { useQueries } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Boxes,
  CreditCard,
  Package,
  TrendingUp,
  Users,
} from "lucide-react";
import Link from "next/link";

import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { useIsClient } from "@/lib/use-is-client";

type OrderMetrics = {
  total_orders: number;
  pending_orders: number;
  daily_orders: { date: string; orders: number }[];
};

type PaymentMetrics = {
  total_payments: number;
  confirmed_revenue_paise: number;
  daily_revenue: { date: string; revenue_paise: number; payments: number }[];
};

type ProductMetrics = {
  total_products: number;
  low_stock_products: number;
  total_categories: number;
};

type CustomerMetrics = { total_customers: number };

const links = [
  { href: "/admin/orders", label: "Review orders", icon: Package },
  { href: "/admin/products", label: "Manage catalogue", icon: Boxes },
  { href: "/admin/payments", label: "View payments", icon: CreditCard },
  { href: "/admin/customers", label: "Browse customers", icon: Users },
];

export function AdminDashboard() {
  const isClient = useIsClient();
  const options = { enabled: isClient, staleTime: 30_000 };
  const [orders, payments, products, customers] = useQueries({
    queries: [
      { ...options, queryKey: ["admin-overview", "orders"], queryFn: () => apiFetch<OrderMetrics>("/api/admin/order-metrics") },
      { ...options, queryKey: ["admin-overview", "payments"], queryFn: () => apiFetch<PaymentMetrics>("/api/admin/payment-metrics") },
      { ...options, queryKey: ["admin-overview", "products"], queryFn: () => apiFetch<ProductMetrics>("/api/admin/product-metrics") },
      { ...options, queryKey: ["admin-overview", "customers"], queryFn: () => apiFetch<CustomerMetrics>("/api/admin/customer-metrics") },
    ],
  });
  const metrics = [orders, payments, products, customers];
  const failed = metrics.filter((query) => query.isError);

  if (metrics.every((query) => query.isPending)) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-24 rounded-2xl" />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton className="h-32 rounded-2xl" key={index} />
          ))}
        </div>
        <Skeleton className="h-64 rounded-2xl" />
      </div>
    );
  }

  const cards = [
    {
      label: "Confirmed revenue",
      value: payments.data ? formatPrice(payments.data.confirmed_revenue_paise / 100) : "\u2014",
      icon: TrendingUp,
      note: "Captured order payments after discounts, before refunds",
    },
    {
      label: "Total orders",
      value: orders.data?.total_orders.toLocaleString("en-IN") ?? "\u2014",
      icon: Package,
      note: "All orders",
    },
    {
      label: "Customers",
      value: customers.data?.total_customers.toLocaleString("en-IN") ?? "\u2014",
      icon: Users,
      note: "Registered accounts",
    },
    {
      label: "Products",
      value: products.data?.total_products.toLocaleString("en-IN") ?? "\u2014",
      icon: Boxes,
      note: products.data ? `${products.data.total_categories} categories` : "Catalogue",
    },
    {
      label: "Pending orders",
      value: orders.data?.pending_orders.toLocaleString("en-IN") ?? "\u2014",
      icon: CreditCard,
      note: "Awaiting payment",
    },
    {
      label: "Low stock",
      value: products.data?.low_stock_products.toLocaleString("en-IN") ?? "\u2014",
      icon: Boxes,
      note: "5 units or fewer",
    },
  ];

  return (
    <div>
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow mb-2">Store operations</p>
          <h1 className="font-heading text-3xl tracking-tight sm:text-4xl">
            Admin overview
          </h1>
          <p className="mt-2 text-sm text-muted-foreground">
            A live snapshot of JebicksonShop orders, payments, customers and inventory.
          </p>
        </div>
        <Link
          className="inline-flex items-center gap-2 rounded-full border border-border px-4 py-2.5 text-sm font-medium transition hover:bg-muted"
          href="/admin/health"
        >
          System health <ArrowUpRight aria-hidden="true" className="size-4" />
        </Link>
      </div>
      {failed.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-3 text-sm" role="status">
          <p>Some dashboard metrics are unavailable or may be out of date.</p>
          <button
            className="rounded-full border border-border px-3 py-1"
            onClick={() => void Promise.allSettled(failed.map((query) => query.refetch()))}
            type="button"
          >
            Retry unavailable metrics
          </button>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {cards.map(({ label, value, icon: Icon, note }) => (
          <article
            className="rounded-2xl border border-border bg-background p-5"
            key={label}
          >
            <div className="flex items-center justify-between">
              <p className="text-sm text-muted-foreground">{label}</p>
              <Icon aria-hidden="true" className="size-4 text-primary" />
            </div>
            <p className="mt-4 font-heading text-3xl tracking-tight">{value}</p>
            <p className="mt-1 text-xs text-muted-foreground">{note}</p>
          </article>
        ))}
      </div>
      <div className="mt-6 grid gap-5 xl:grid-cols-2">
        <MetricChart
          title="Revenue · last 7 days (UTC)"
          values={payments.data?.daily_revenue.map((item) => ({
            label: item.date,
            value: item.revenue_paise / 100,
          }))}
          formatter={(value) => formatPrice(value)}
        />
        <MetricChart
          title="Orders - last 7 days (UTC)"
          values={orders.data?.daily_orders.map((item) => ({
            label: item.date,
            value: item.orders,
          }))}
          formatter={(value) => value.toLocaleString("en-IN")}
        />
      </div>
      <section className="mt-6">
        <h2 className="mb-3 font-heading text-xl">Quick access</h2>
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {links.map(({ href, label, icon: Icon }) => (
            <Link
              className="flex items-center justify-between rounded-xl border border-border bg-background p-4 text-sm font-medium transition hover:border-primary/40 hover:bg-muted/40"
              href={href}
              key={href}
            >
              <span className="flex items-center gap-3">
                <Icon aria-hidden="true" className="size-4 text-primary" />
                {label}
              </span>
              <ArrowUpRight aria-hidden="true" className="size-4 text-muted-foreground" />
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}

function MetricChart({
  title,
  values,
  formatter,
}: {
  title: string;
  values?: { label: string; value: number }[];
  formatter: (value: number) => string;
}) {
  const today = new Date();
  const bars = Array.from({ length: 7 }, (_, index) => {
    const day = new Date(today);
    day.setUTCDate(day.getUTCDate() - 6 + index);
    const date = day.toISOString().slice(0, 10);
    return {
      label: date.slice(5),
      value: values?.find((entry) => entry.label === date)?.value ?? 0,
    };
  });
  const max = Math.max(1, ...bars.map((entry) => entry.value));
  return (
    <section className="rounded-2xl border border-border bg-background p-5">
      <h2 className="font-heading text-lg">{title}</h2>
      {!values ? (
        <p className="py-12 text-center text-sm text-muted-foreground">
          Metrics unavailable.
        </p>
      ) : (
        <div
          aria-label={title}
          className="mt-5 grid h-48 grid-cols-7 items-end gap-2"
          role="img"
        >
          {bars.map((entry) => (
            <div className="flex h-full flex-col items-center justify-end gap-2" key={entry.label}>
              <span className="max-w-full truncate text-[10px] text-muted-foreground">
                {formatter(entry.value)}
              </span>
              <div
                className="w-full rounded-t-md bg-primary/80 transition-[height]"
                style={{ height: `${Math.max(3, (entry.value / max) * 110)}px` }}
                title={`${entry.label}: ${formatter(entry.value)}`}
              />
              <span className="text-[10px] text-muted-foreground">{entry.label}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
