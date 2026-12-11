import { readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import { authorizeAdmin } from "@/lib/server/auth";

const control = process.env.SHOP_BACKUP_CONTROL_DIR
  ?? path.resolve(process.cwd(), "..", ".local-backups", "disaster-recovery", "control");
const stateFile = path.join(control, "state.json");
const requestFile = path.join(control, "request.json");
const numeric = z.number().finite().nonnegative();
const kind = z.enum(["db", "files", "full"]);
const stateSchema = z.object({
  last_checked: numeric,
  last_db: numeric.nullable(),
  last_files: numeric.nullable(),
  next_db: numeric,
  next_files: numeric,
  used_bytes: numeric,
  limit_bytes: numeric,
  free_bytes: numeric,
  min_free_bytes: numeric,
  failures: numeric,
  running: kind.nullish(),
  cloud: z.object({
    enabled: z.boolean(), running: z.boolean().optional(), success: z.boolean().optional(),
    failure_code: z.enum(["source_unavailable", "offsite_failed", "interrupted"]).optional(),
    last_attempt: numeric.optional(), last_verified: numeric.optional(), next_due: numeric.optional(),
    used_bytes: numeric.optional(), free_bytes: numeric.optional(),
  }).optional(),
  history: z.array(z.object({
    kind, started: numeric, success: z.boolean(), verified: z.boolean(),
    bytes: numeric, duration_seconds: numeric,
    coverage: z.array(z.string().regex(/^[a-z-]{1,40}$/)).max(20),
  })).max(60),
  integrity: z.object({ time: numeric, success: z.boolean() }).nullable(),
  recovery: z.object({
    time: numeric, success: z.boolean(), duration_seconds: numeric,
    databases: numeric.optional(), point_age_seconds: numeric.optional(),
  }).nullable(),
  application_recovery: z.object({ time: numeric, success: z.boolean(), seconds: numeric }).optional(),
});

const headers = { "Cache-Control": "private, no-store" };
const body = (payload: unknown, status = 200) => Response.json(payload, { status, headers });
const exists = async (filename: string) => stat(filename).then((file) => file.isFile(), () => false);

async function state() {
  return stateSchema.parse(JSON.parse(await readFile(stateFile, "utf-8")));
}

export async function GET() {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;
  try {
    const [summary, requested, claimed] = await Promise.all([
      state(), exists(requestFile), exists(path.join(control, "claimed.json")),
    ]);
    const now = Date.now() / 1000;
    const cloudDue = summary.cloud?.next_due ?? summary.cloud?.last_attempt;
    return body({
      ...summary, pending: requested || claimed,
      worker_recent: now - summary.last_checked < 15 * 60,
      cloud_overdue: Boolean(summary.cloud?.enabled && cloudDue && now > cloudDue + 3600),
    });
  } catch {
    return body({ detail: "Local backup status is unavailable." }, 503);
  }
}

export async function POST() {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;
  try {
    const summary = await state();
    if (Date.now() / 1000 - summary.last_checked >= 15 * 60) {
      return body({ detail: "The local backup worker has not checked in recently." }, 503);
    }
    if (summary.running || await exists(path.join(control, "claimed.json"))) {
      return body({ detail: "A backup is already running." }, 409);
    }
    await writeFile(requestFile, JSON.stringify({ requested_at: Date.now(), actor: authorization.user.id }),
      { flag: "wx", mode: 0o600 });
    return body({ detail: "Database backup requested." }, 202);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "EEXIST") {
      return body({ detail: "A backup request is already queued." }, 409);
    }
    return body({ detail: "The local backup request could not be saved." }, 503);
  }
}
