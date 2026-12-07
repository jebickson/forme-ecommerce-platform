"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import type { FormEvent, ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

export type AdminPage<T> = {
  items: T[];
  total: number;
  offset: number;
  limit: number;
};

export type AdminColumn<T> = {
  label: string;
  render: (item: T) => ReactNode;
};

export function AdminResourceTable<T extends { id: string }>({
  endpoint,
  title,
  description,
  columns,
  statusOptions = [],
  emptyMessage,
  refreshInterval,
}: {
  endpoint: string;
  title: string;
  description: string;
  columns: AdminColumn<T>[];
  statusOptions?: string[];
  emptyMessage: string;
  refreshInterval?: number;
}) {
  const isClient = useIsClient();
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");
  const [status, setStatus] = useState("");
  const limit = 20;
  const params = new URLSearchParams({
    offset: String(offset),
    limit: String(limit),
  });
  if (submittedSearch) params.set("q", submittedSearch);
  if (status) params.set("status", status);

  const query = useQuery({
    queryKey: ["admin-resource", endpoint, offset, submittedSearch, status],
    queryFn: () => apiFetch<AdminPage<T>>(`${endpoint}?${params.toString()}`),
    enabled: isClient,
    refetchInterval: refreshInterval,
  });

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setSubmittedSearch(search.trim());
  }

  return (
    <div>
      <div className="mb-6">
        <p className="eyebrow mb-2">Operations</p>
        <h1 className="font-heading text-3xl tracking-tight sm:text-4xl">{title}</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">
          {description}
        </p>
      </div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <form className="relative min-w-0 flex-1" onSubmit={submitSearch} role="search">
          <Search
            aria-hidden="true"
            className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <input
            aria-label={`Search ${title.toLowerCase()}`}
            className="h-11 w-full rounded-full border border-border bg-background pl-10 pr-4 text-sm outline-none focus:border-primary/50 focus:ring-4 focus:ring-primary/10"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search by name, ID, or reference"
            value={search}
          />
        </form>
        {statusOptions.length > 0 && (
          <select
            aria-label={`Filter ${title.toLowerCase()} by status`}
            className="h-11 rounded-full border border-border bg-background px-4 text-sm"
            onChange={(event) => {
              setOffset(0);
              setStatus(event.target.value);
            }}
            value={status}
          >
            <option value="">All statuses</option>
            {statusOptions.map((option) => (
              <option key={option} value={option}>
                {option.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        )}
      </div>
      {query.isError ? (
        <div className="rounded-2xl border border-destructive/30 bg-destructive/5 p-6">
          <p className="text-sm text-destructive">
            {query.error instanceof Error
              ? query.error.message
              : "This list is temporarily unavailable."}
          </p>
          <Button className="mt-4 rounded-full" onClick={() => void query.refetch()} variant="outline">
            Retry
          </Button>
        </div>
      ) : query.isPending ? (
        <div className="grid gap-3">
          <Skeleton className="h-12 rounded-xl" />
          <Skeleton className="h-24 rounded-2xl" />
          <Skeleton className="h-24 rounded-2xl" />
        </div>
      ) : (
        <>
          <div className="overflow-x-auto rounded-2xl border border-border">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead className="bg-muted/60 text-xs uppercase tracking-[0.12em] text-muted-foreground">
                <tr>
                  {columns.map((column) => (
                    <th className="px-4 py-3 font-medium" key={column.label}>
                      {column.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {query.data.items.map((item) => (
                  <tr className="align-top" key={item.id}>
                    {columns.map((column) => (
                      <td className="px-4 py-4" key={column.label}>
                        {column.render(item)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            {query.data.items.length === 0 && (
              <p className="px-5 py-12 text-center text-sm text-muted-foreground">
                {emptyMessage}
              </p>
            )}
          </div>
          <div className="mt-4 flex items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              {query.data.total === 0
                ? "No records"
                : `${offset + 1}–${Math.min(offset + limit, query.data.total)} of ${query.data.total}`}
            </p>
            <div className="flex gap-2">
              <Button
                aria-label="Previous page"
                className="rounded-full"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                variant="outline"
              >
                Previous
              </Button>
              <Button
                aria-label="Next page"
                className="rounded-full"
                disabled={offset + limit >= query.data.total}
                onClick={() => setOffset(offset + limit)}
                variant="outline"
              >
                Next
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
