"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DatabaseBackup } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

type Check = { time: number; success: boolean };
type Backup = {
  last_db: number | null; last_files: number | null; next_db: number; next_files: number;
  used_bytes: number; limit_bytes: number; free_bytes: number; min_free_bytes: number;
  pending: boolean; running?: string | null; worker_recent: boolean; cloud_overdue: boolean;
  integrity: Check | null;
  cloud?: {
    enabled: boolean; running?: boolean; success?: boolean; last_attempt?: number;
    failure_code?: "source_unavailable" | "offsite_failed" | "interrupted";
    last_verified?: number; next_due?: number; used_bytes?: number; free_bytes?: number;
  };
  recovery: (Check & { duration_seconds: number; databases?: number }) | null;
  application_recovery?: Check & { seconds: number };
  history: {
    kind: "db" | "files" | "full"; started: number; bytes: number;
    duration_seconds: number; coverage: string[]; success: boolean; verified: boolean;
  }[];
};

const label = { db: "Databases", files: "Files and infrastructure", full: "Full recovery point" };
const cloudFailure = {
  source_unavailable: "The cloud backup needs a recent verified database snapshot and a verified file snapshot. Check the local backup sources.",
  offsite_failed: "The scheduled cloud backup failed during the off-site job. Check the local backup task.",
  interrupted: "The scheduled cloud backup was interrupted. The worker will retry when due.",
};
const date = (value: number | null | undefined) => value
  ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(value * 1000)
  : "No record yet";
const size = (value: number) => {
  const mib = value / 1024 ** 2;
  return mib >= 1024 ? (mib / 1024).toFixed(2) + " GiB" : mib.toFixed(2) + " MiB";
};

export default function BackupScreen() {
  const isClient = useIsClient();
  const client = useQueryClient();
  const backup = useQuery({
    queryKey: ["admin-backup"], enabled: isClient, refetchInterval: 30_000,
    queryFn: () => apiFetch<Backup>("/api/admin/backup"),
  });
  const request = useMutation({
    mutationFn: () => apiFetch("/api/admin/backup", { method: "POST" }),
    onSuccess: () => { toast.success("Database backup requested."); void client.invalidateQueries({ queryKey: ["admin-backup"] }); },
    onError: (error: Error) => toast.error(error.message),
  });
  const data = backup.data;
  const lowStorage = data && (data.used_bytes >= data.limit_bytes || data.free_bytes < data.min_free_bytes);
  const cloud = data?.cloud;
  const failedLocal = (["db", "files"] as const).filter((kind) =>
    data?.history.find((item) => item.kind === kind || item.kind === "full")?.success === false);
  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl tracking-tight sm:text-4xl">Backup and recovery</h1>
          <p className="mt-2 text-sm text-muted-foreground">Encrypted snapshots and recovery checks.</p>
        </div>
        <Button disabled={!data?.worker_recent || data.pending || Boolean(data.running) || request.isPending}
          onClick={() => request.mutate()}>
          <DatabaseBackup aria-hidden="true" />
          {data?.running ? "Backup running" : data?.pending ? "Backup queued" : "Request database backup"}
        </Button>
      </div>
      {backup.isPending && <Skeleton className="mt-6 h-44 rounded-2xl" />}
      {backup.isError && <p role="alert" className="mt-6 text-sm text-destructive">{backup.error.message}</p>}
      {data && <>
        {(!data.worker_recent || lowStorage || failedLocal.length > 0 || data.integrity?.success === false ||
          (cloud?.enabled && cloud.success === false) || data.cloud_overdue) ?
          <div role="alert" className="mt-6 rounded-xl border border-destructive/30 p-4 text-sm text-destructive">
            {!data.worker_recent && <p>The local worker has not checked in recently.</p>}
            {lowStorage && <p>The backup repository or free space is at its configured limit.</p>}
            {failedLocal.map((kind) => <p key={kind}>Latest backup failed for {label[kind].toLowerCase()}.</p>)}
            {data.integrity?.success === false && <p>The latest repository integrity check failed.</p>}
            {cloud?.enabled && cloud.success === false &&
              <p>{cloud.failure_code ? cloudFailure[cloud.failure_code] : "The last scheduled cloud backup failed. Check the local backup task."}</p>}
            {data.cloud_overdue && <p>The next encrypted cloud recovery point is overdue.</p>}
          </div> : null}
        <dl className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {[
            ["Last verified database backup", date(data.last_db)],
            ["Next database backup", date(data.next_db)],
            ["Last verified file backup", date(data.last_files)],
            ["Next file backup", date(data.next_files)],
            ["Cloud schedule", cloud?.enabled ? (cloud.running ? "Running" : cloud.next_due ? date(cloud.next_due) : "First backup pending") : "Manual uploads only"],
            ["Last verified scheduled cloud backup", date(cloud?.last_verified)],
            ...(cloud?.used_bytes !== undefined && cloud.free_bytes !== undefined ? [
              ["Cloud storage", `${size(cloud.used_bytes)} used, ${size(cloud.free_bytes)} free`],
            ] : []),
            ["Encrypted repository", size(data.used_bytes) + " / " + size(data.limit_bytes)],
            ["Repository verification", data.integrity ? (data.integrity.success ? "Passed · " : "Failed · ") + date(data.integrity.time) : "Pending"],
            ["Last recovery test", data.recovery ? (data.recovery.success ? "Passed · " : "Failed · ") + date(data.recovery.time) + " · " + data.recovery.duration_seconds + " s" : "Pending"],
            ["Last application recovery test", data.application_recovery
              ? `${data.application_recovery.success ? "Passed" : "Failed"} · ${date(data.application_recovery.time)} · ${data.application_recovery.seconds} s`
              : "Pending"],
          ].map(([heading, value]) => (
            <div className="rounded-2xl border border-border bg-background p-4" key={heading}>
              <dt className="text-sm text-muted-foreground">{heading}</dt>
              <dd className="mt-1 font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        <h2 className="mt-8 font-heading text-xl">Backup history</h2>
        {!data.history.length && <p className="mt-2 text-sm text-muted-foreground">No backup attempts recorded.</p>}
        <ul className="mt-3 space-y-3">
          {data.history.map((item) => (
            <li key={item.started} className="flex flex-wrap justify-between gap-3 rounded-xl border border-border bg-background p-4">
              <div>
                <p className="font-medium">{label[item.kind]} · {date(item.started)}</p>
                <p className="mt-1 text-sm text-muted-foreground">{item.coverage.join(", ") || "Coverage unavailable"}</p>
              </div>
              <p className="text-sm">
                {item.verified ? "Verified" : item.success ? "Awaiting verification" : "Failed"} · {size(item.bytes)} · {item.duration_seconds} s
              </p>
            </li>
          ))}
        </ul>
      </>}
    </div>
  );
}
