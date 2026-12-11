import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { promisify } from "node:util";

const project = process.argv[2] ?? "ecommerce-platform";
if (!/^[a-z0-9][a-z0-9_-]{0,60}$/.test(project)) throw new Error("Invalid Compose project name");
const run = promisify(execFile);
const docker = async (...args) => (await run("docker", args, { timeout: 8000, windowsHide: true })).stdout.trim();
const units = { B: 1, KiB: 1024, MiB: 1024 ** 2, GiB: 1024 ** 3, TiB: 1024 ** 4 };
const percent = (value) => Number(value?.replace(/[%\s]/g, ""));
const byteCount = (value) => {
  const parts = value?.trim().match(/^([\d.]+)\s*(B|KiB|MiB|GiB|TiB)$/);
  return parts ? Number(parts[1]) * units[parts[2]] : NaN;
};

let snapshot = "shop_docker_collect_success 0\n";
async function collect() {
  try {
    const ids = (await docker("ps", "--all", "--filter", `label=com.docker.compose.project=${project}`, "--format", "{{.ID}}"))
      .split(/\r?\n/).filter((id) => /^[a-f0-9]{12,64}$/.test(id));
    const lines = ["shop_docker_collect_success 1"];
    if (ids.length) {
      const [metadata, utilization] = await Promise.all([
        docker("inspect", "--format", '{{.Name}} {{index .Config.Labels "com.docker.compose.service"}} {{.RestartCount}} {{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{else}}unknown{{end}}', ...ids),
        docker("stats", "--no-stream", "--format", "{{json .}}", ...ids),
      ]);
      const stats = new Map(utilization ? utilization.split(/\r?\n/).map((line) => {
        const row = JSON.parse(line);
        return [row.Name, row];
      }) : []);
      for (const line of metadata.split(/\r?\n/)) {
        const [name, service, restarts, running, health] = line.split(" ");
        if (!/^\/[a-z0-9_-]+$/.test(name) || !/^[a-z0-9_-]+$/.test(service)) continue;
        const labels = `service="${service}",container="${name.slice(1)}"`;
        const data = stats.get(name.slice(1));
        lines.push(`shop_docker_running{${labels}} ${Number(running === "true")}`);
        if (/^\d+$/.test(restarts)) lines.push(`shop_docker_restarts_total{${labels}} ${restarts}`);
        if (health !== "unknown") lines.push(`shop_docker_healthy{${labels}} ${Number(health === "healthy")}`);
        if (!data || running !== "true") continue;
        for (const [metric, value] of [
          ["cpu_cores", percent(data.CPUPerc) / 100], ["memory_ratio", percent(data.MemPerc) / 100],
          ["memory_bytes", byteCount(data.MemUsage?.split("/")[0])],
        ]) {
          if (Number.isFinite(value)) lines.push(`shop_docker_${metric}{${labels}} ${value}`);
        }
      }
    }
    snapshot = lines.join("\n") + "\n";
  } catch {
    snapshot = "shop_docker_collect_success 0\n";
  } finally {
    setTimeout(collect, 30_000);
  }
}

async function backupMetrics() {
  if (project !== "ecommerce-platform" && !process.env.SHOP_BACKUP_CONTROL_DIR) return "";
  const directory = process.env.SHOP_BACKUP_CONTROL_DIR ?? path.resolve(".local-backups", "disaster-recovery", "control");
  try {
    const state = JSON.parse(await readFile(path.join(directory, "state.json"), "utf8"));
    const lines = [];
    const add = (name, value) => { if (Number.isFinite(value)) lines.push("shop_backup_" + name + " " + value); };
    add("worker_timestamp_seconds", state.last_checked);
    add("repository_bytes", state.used_bytes);
    add("repository_limit_bytes", state.limit_bytes);
    add("free_disk_bytes", state.free_bytes);
    add("min_disk_bytes", state.min_free_bytes);
    add("failures_total", state.failures);
    add("last_database_timestamp_seconds", state.last_db ?? 0);
    add("last_file_timestamp_seconds", state.last_files ?? 0);
    if (state.integrity) add("integrity_success", Number(state.integrity.success === true));
    if (state.recovery) {
      add("recovery_success", Number(state.recovery.success === true));
      add("recovery_duration_seconds", state.recovery.duration_seconds);
    }
    if (state.cloud?.enabled === true) {
      if (typeof state.cloud.success === "boolean") add("cloud_attempt_success", Number(state.cloud.success));
      add("cloud_next_due_timestamp_seconds", state.cloud.next_due ?? state.cloud.last_attempt);
    }
    for (const kind of ["db", "files", "full"]) {
      const latest = state.history.find((item) => item.kind === kind);
      if (!latest) continue;
      add(`last_attempt_success{kind="${kind}"}`, Number(latest.success === true));
      add(`duration_seconds{kind="${kind}"}`, latest.duration_seconds);
    }
    return lines.join("\n") + "\n";
  } catch {
    return "";
  }
}

createServer(async (request, response) => {
  if (request.url !== "/metrics" || request.method !== "GET") {
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, { "Content-Type": "text/plain; version=0.0.4; charset=utf-8" }).end(snapshot + await backupMetrics());
}).listen(9187, "127.0.0.1", collect);
