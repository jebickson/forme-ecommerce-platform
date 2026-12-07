"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, CircleCheck, CircleX } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

type Health = {
  services: { name: string; status: "healthy" | "unavailable"; http_status: number }[];
};

export default function AdminHealthPage() {
  const isClient = useIsClient();
  const health = useQuery({
    queryKey: ["admin-health"],
    queryFn: () => apiFetch<Health>("/api/admin/health"),
    enabled: isClient,
    refetchInterval: 30_000,
  });

  return (
    <div>
      <p className="eyebrow mb-2">Platform status</p>
      <h1 className="font-heading text-3xl tracking-tight sm:text-4xl">System health</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        Service health checks refresh every 30 seconds. Credentials are never requested or displayed.
      </p>
      {health.isPending ? (
        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          <Skeleton className="h-20 rounded-2xl" />
          <Skeleton className="h-20 rounded-2xl" />
        </div>
      ) : health.isError ? (
        <p className="mt-6 rounded-xl border border-destructive/30 p-4 text-sm text-destructive">
          Health data is unavailable: {health.error.message}
        </p>
      ) : (
        <div className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {health.data.services.map((service) => {
            const healthy = service.status === "healthy";
            const Icon = healthy ? CircleCheck : CircleX;
            return (
              <article
                className="flex items-center justify-between rounded-2xl border border-border bg-background p-5"
                key={service.name}
              >
                <div>
                  <p className="font-medium">{service.name}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    HTTP {service.http_status}
                  </p>
                </div>
                <span className={`flex items-center gap-2 text-sm ${healthy ? "text-primary" : "text-destructive"}`}>
                  <Icon aria-hidden="true" className="size-4" />
                  {healthy ? "Healthy" : "Unavailable"}
                </span>
              </article>
            );
          })}
        </div>
      )}
      {!health.isPending && !health.isError && (
        <p className="mt-5 flex items-center gap-2 text-xs text-muted-foreground">
          <Activity aria-hidden="true" className="size-4" />
          Status reflects the service&apos;s public health endpoint, not individual customer data.
        </p>
      )}
    </div>
  );
}
