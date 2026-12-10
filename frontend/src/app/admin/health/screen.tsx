"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, CircleCheck, CircleX } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

type Health = {
  services: { name: string; status: "healthy" | "unavailable"; http_status: number; uptime_seconds: number | null; p95_ms: number | null }[];
  infrastructure: { name: string; status: "healthy" | "unavailable" | "unknown" }[];
  incidents: { name: string; status: "firing" | "resolved"; target: string | null; started_at: string; ended_at: string | null }[] | null;
};

function uptime(seconds: number) {
  if (seconds < 60) return `${Math.floor(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
  return `${Math.floor(minutes / 1440)}d ${Math.floor(minutes / 60) % 24}h`;
}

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
        Service checks and monitoring summaries refresh every 30 seconds.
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
        <>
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
                  <p className="mt-1 text-xs text-muted-foreground">
                    Uptime {service.uptime_seconds === null ? "unavailable" : uptime(service.uptime_seconds)}
                    {" · "}
                    p95 {service.p95_ms === null ? "unavailable" : `${Math.round(service.p95_ms)} ms`}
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
        <section className="mt-8" aria-labelledby="infrastructure-heading">
          <h2 id="infrastructure-heading" className="font-heading text-xl">Infrastructure</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {health.data.infrastructure.map(({ name, status }) => (
              <div className="rounded-2xl border border-border bg-background p-4" key={name}>
                <p className="font-medium">{name}</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  {status === "healthy" ? "Healthy" : status === "unavailable" ? "Unavailable" : "Metrics unavailable"}
                </p>
              </div>
            ))}
          </div>
        </section>
        <section className="mt-8" aria-labelledby="incidents-heading">
          <h2 id="incidents-heading" className="font-heading text-xl">Recent incidents</h2>
          {health.data.incidents === null ? (
            <p className="mt-3 text-sm text-muted-foreground">The incident feed is unavailable.</p>
          ) : health.data.incidents.length === 0 ? (
            <p className="mt-3 text-sm text-muted-foreground">No incidents have been recorded.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {health.data.incidents.map((item) => (
                <li className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-background p-4"
                  key={`${item.name}-${item.target}-${item.started_at}-${item.status}`}>
                  <div>
                    <p className="font-medium">{item.name.replace(/([a-z])([A-Z])/g, "$1 $2")}</p>
                    <p className="text-xs text-muted-foreground">{item.target ?? "Platform"}
                      {item.started_at && <> · {new Date(item.ended_at ?? item.started_at).toLocaleString()}</>}
                    </p>
                  </div>
                  <span className={`text-sm ${item.status === "firing" ? "text-destructive" : "text-primary"}`}>
                    {item.status === "firing" ? "Active" : "Resolved"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
        </>
      )}
      {!health.isPending && !health.isError && (
        <p className="mt-5 flex items-center gap-2 text-xs text-muted-foreground">
          <Activity aria-hidden="true" className="size-4" />
          p95 uses the last five minutes of observed requests.
        </p>
      )}
    </div>
  );
}
