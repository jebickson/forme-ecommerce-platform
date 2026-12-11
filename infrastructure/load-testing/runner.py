"""Manage a strictly isolated Docker load lab and collect aggregate reports."""
import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from uuid import UUID

from safety import APPS, DATABASES, PROJECT, acceptable

ROOT = Path(__file__).resolve().parents[2]
LABS = ROOT / ".local-backups/load-testing"
FILES = ("docker-compose.yml", "infrastructure/ci/compose.yml", "infrastructure/load-testing/compose.yml")
BASE = [*("postgres-" + db for db in DATABASES), "redis", "rabbitmq", "mailpit", *(app + "-service" for app in APPS)]
MIB = 1024 ** 2
PROFILES = {"baseline": [10], "load": [10, 50, 100], "stress": [10, 50, 100, 250, 500],
            "spike": [10, 100, 10], "endurance": [50], "capacity": [10, 50, 100, 250, 500],
            "recovery": [10, 100, 10]}


def docker_env():
    names = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME",
             "TEMP", "TMP", "TMPDIR", "XDG_RUNTIME_DIR", "PROGRAMFILES", "PROGRAMDATA", "COMSPEC", "PATHEXT"}
    return {key: value for key, value in os.environ.items() if key.upper() in names}


def command(args, *, timeout=90, required=True):
    result = subprocess.run(args, cwd=ROOT, env=docker_env(), capture_output=True, timeout=timeout)
    if result.returncode and required:
        raise RuntimeError(f"Isolated {args[0]} operation failed ({result.returncode})")
    return result.stdout.decode(errors="replace").strip() if result.returncode == 0 else ""


def host_headroom():
    if os.name == "nt":
        class Memory(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "available", "p", "pa", "v", "va", "ve")]
        memory = Memory()
        memory.size = ctypes.sizeof(memory)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            raise RuntimeError("Host memory safety signal unavailable")
        return memory.available // MIB
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise RuntimeError("Host memory safety signal unavailable")


def size_mib(value):
    number, unit = re.fullmatch(r"([\d.]+)([A-Za-z]+)", value.strip()).groups()
    return float(number) * {"B": 1 / MIB, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024,
                            "kB": 1000 / MIB, "MB": 10**6 / MIB, "GB": 10**9 / MIB}[unit]


class Lab:
    def __init__(self, project):
        if not PROJECT.fullmatch(project):
            raise RuntimeError("The Compose project must be named shop-load-<unique-suffix>")
        self.project = project
        self.state = LABS / project
        self.config = self.state / "isolated.env"
        self.output = self.state / "reports"
        self.compose = ["docker", "compose", "-p", project, "--env-file", str(self.config)]
        for path in FILES:
            self.compose += ["-f", path]

    def validate(self):
        context = json.loads(command(["docker", "context", "inspect"]))[0]["Endpoints"]["docker"]["Host"]
        if not context.startswith(("npipe://", "unix://")):
            raise RuntimeError("Only a local Docker engine is supported")
        model = json.loads(command(self.compose + ["--profile", "*", "config", "--format", "json"]))
        if (model["name"] != self.project or not model["networks"]["default"].get("internal")
                or model["networks"]["default"]["name"] != self.project + "_default"):
            raise RuntimeError("An internal, project-owned network is required")
        for entry in model["volumes"].values():
            if entry.get("external") or not entry["name"].startswith(self.project + "_"):
                raise RuntimeError("Refusing a volume outside the test project")
        for name, value in model["services"].items():
            if name in BASE or name == "locust":
                if (value.get("ports") or value.get("network_mode") or set(value.get("networks", {})) != {"default"}
                        or value.get("env_file")):
                    raise RuntimeError(f"Unexpected connectivity configuration for {name}")
            elif name not in ("locust-web", "load-prometheus", "load-grafana") or any(
                    port.get("host_ip") != "127.0.0.1" for port in value.get("ports", [])):
                raise RuntimeError("Unexpected service or published network port")
        payment = model["services"]["payment-service"]
        mail = model["services"]["notification-service"]["environment"]
        if (payment["environment"]["RAZORPAY_KEY_ID"] != "rzp_test_ci_fixture"
                or "ci_gateway:app" not in " ".join(payment["command"])
                or mail["EMAIL_PROVIDER"] != "smtp" or mail["SMTP_HOST"] != "mailpit"
                or any(mail[key] not in ("", "false") for key in ("BREVO_ENABLED", "BREVO_API_KEY", "RESEND_ENABLED", "RESEND_API_KEY"))):
            raise RuntimeError("The isolated payment and mail fixtures must be active")

    def start(self):
        if host_headroom() < 1500 or shutil.disk_usage(ROOT).free < 1024 * MIB:
            raise RuntimeError("At least 1,500 MiB host memory headroom and 1 GiB disk are required for the full lab")
        existing = command(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={self.project}"])
        volumes = command(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={self.project}"])
        if existing or volumes:
            raise RuntimeError("Choose a fresh project name")
        self.state.mkdir(parents=True, exist_ok=False)
        (self.state / "fixture").mkdir()
        self.output.mkdir()
        self.write_config(self.config, self.state)
        self.validate()
        command(self.compose + ["build", "locust"], timeout=480)
        self.up(BASE[:-len(APPS)])
        self.up(BASE[-len(APPS):])
        self.fixture("accounts")
        admin = UUID((self.state / "fixture/admin-id").read_text(encoding="ascii"))
        with self.config.open("a", encoding="utf-8") as stream:
            stream.write(f"ADMIN_USER_IDS={admin}\n")
        self.up([app + "-service" for app in APPS])
        self.fixture("catalog")
        print(f"Isolated lab is ready. Aggregate reports will be written to {self.output}", flush=True)

    @staticmethod
    def write_config(config, state):
        values = {"SHOP_LOAD_STATE": state.as_posix(), "POSTGRES_PASSWORD": secrets.token_hex(24),
                  "SECRET_KEY": secrets.token_hex(32), "RABBITMQ_APP_PASSWORD": secrets.token_hex(24),
                  "SHOP_LOAD_GRAFANA_PASSWORD": secrets.token_hex(24),
                  "SHOP_LOAD_PASSWORD": "Load3!" + secrets.token_hex(22), "RAZORPAY_KEY_ID": "rzp_test_ci_fixture",
                  "RAZORPAY_KEY_SECRET": "fixture-only", "RAZORPAY_WEBHOOK_SECRET": "fixture-only"}
        for name in ("USER_SERVICE_TOKEN", "INTERNAL_SERVICE_TOKEN", "PRODUCT_SERVICE_TOKEN", "PAYMENT_SERVICE_TOKEN"):
            values[name] = secrets.token_hex(32)
        config.write_text("".join(f"{key}='{value}'\n" for key, value in values.items()), encoding="utf-8")

    def up(self, services):
        args = self.compose + ["up", "-d", "--wait", "--wait-timeout", "240", "--no-build", *services]
        process = subprocess.Popen(args, env=docker_env(), cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started = time.monotonic()
        while process.poll() is None:
            if host_headroom() < 650 or time.monotonic() - started > 270:
                process.terminate()
                process.wait(timeout=15)
                command(self.compose + ["stop", "-t", "5"], timeout=90, required=False)
                raise RuntimeError("Isolated startup stopped at the RAM or timeout safety limit")
            time.sleep(2)
        if process.returncode:
            raise RuntimeError("Isolated service startup failed; inspect health for this project")

    def fixture(self, step):
        command(self.compose + ["run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "locust", "fixture.py", step], timeout=120)

    def containers(self):
        data = command(self.compose + ["ps", "-a", "--format", "json"])
        return json.loads(data) if data.startswith("[") else [json.loads(line) for line in data.splitlines() if line]

    def sql(self, name, sql):
        return command(self.compose + ["exec", "-T", "postgres-" + name, "sh", "-ec",
            'exec psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"', "probe", sql], timeout=10)

    def collect(self, runner_name=None):
        containers = self.containers()
        by_name = {item["Name"]: item for item in containers if item["Service"] in BASE}
        unhealthy = [item["Service"] for item in by_name.values()
                     if item["Health"] in ("unhealthy", "starting") or item["State"] != "running"]
        missing = set(BASE) - {item["Service"] for item in by_name.values()}
        names = list(by_name) + ([runner_name] if runner_name else [])
        lines = command(["docker", "stats", "--no-stream", "--format", "{{json .}}", *names], timeout=15)
        stats = [json.loads(line) for line in lines.splitlines() if line]
        services = {by_name[item["Name"]]["Service"] if item["Name"] in by_name else "locust":
                    {"cpu_percent": float(item["CPUPerc"].rstrip("%")), "memory_mib": size_mib(item["MemUsage"].split("/")[0])}
                    for item in stats if item["MemUsage"] != "--"}
        restarts = command(["docker", "inspect", "--format", "{{.RestartCount}}", *by_name], timeout=8)
        return {"time": time.time(), "available_host_mib": host_headroom(),
                "cpu_percent": round(sum(item["cpu_percent"] for item in services.values()), 2),
                "memory_mib": round(sum(item["memory_mib"] for item in services.values()), 2),
                "unhealthy": sorted(set(unhealthy) | missing), "restarts": sum(map(int, restarts.splitlines())),
                "services": services}

    def dependencies(self):
        utilization = {}
        for name in DATABASES:
            row = self.sql(name, "SELECT count(*) || '|' || current_setting('max_connections') FROM pg_stat_activity WHERE backend_type='client backend' AND pid != pg_backend_pid()")
            used, limit = map(int, row.split("|"))
            utilization[name] = {"used": used, "limit": limit, "ratio": round(used / limit, 4)}
        info = command(self.compose + ["exec", "-T", "redis", "redis-cli", "INFO", "stats"], timeout=10)
        redis = {key: int(value) for key, value in re.findall(r"(keyspace_hits|keyspace_misses):(\d+)", info)}
        queues = command(self.compose + ["exec", "-T", "rabbitmq", "rabbitmqctl", "-q", "list_queues", "messages_ready", "messages_unacknowledged"], timeout=20)
        depths = [tuple(map(int, row.split())) for row in queues.splitlines() if re.fullmatch(r"\d+\s+\d+", row)]
        return {"postgres": utilization, "redis": redis, "rabbitmq_ready": sum(row[0] for row in depths),
                "rabbitmq_unacknowledged": sum(row[1] for row in depths)}

    def invariants(self, checks):
        result = {"duplicate_order_keys": int(self.sql("orders", "SELECT count(*) FROM (SELECT user_id, idempotency_key FROM orders GROUP BY 1,2 HAVING count(*)>1) duplicates")),
                  "negative_stock": int(self.sql("products", "SELECT count(*) FROM products WHERE stock_quantity < 0")),
                  "duplicate_gateway_payment_ids": int(self.sql("payments", "SELECT count(*) FROM (SELECT gateway_payment_id FROM payment_attempts WHERE gateway_payment_id IS NOT NULL GROUP BY 1 HAVING count(*)>1) duplicates")),
                  "orders_with_multiple_captured_payments": int(self.sql("payments", "SELECT count(*) FROM (SELECT order_id FROM payment_attempts WHERE gateway_payment_id IS NOT NULL AND status IN ('captured','paid') GROUP BY 1 HAVING count(*)>1) duplicates")),
                  "journey_assertion_failures": sum(value for key, value in checks.items() if key.endswith("_failed"))}
        return result


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)


def sample_metrics(lab):
    # Persist only named numeric Prometheus counters. No raw events or email payloads leave the lab.
    script = ('import urllib.request,re,json; page=urllib.request.urlopen("http://notification-service:8007/metrics",timeout=5).read().decode(); '
              'print(json.dumps({k:float(v) for k,v in re.findall(r"(?m)^(shop_notification_(?:processing|event_age)_seconds_(?:sum|count)) ([0-9.eE+-]+)$",page)}))')
    return json.loads(command(lab.compose + ["run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "locust", "-c", script], timeout=25))


def phase(lab, users, seconds, label, profile):
    report_path = lab.output / (label + "-summary.json")
    if report_path.exists():
        raise RuntimeError("Choose a new report label")
    runner_name = f"{lab.project}-{label}"
    memory_floor = 700 if users <= 100 else 1400
    if host_headroom() < memory_floor or shutil.disk_usage(ROOT).free < 768 * MIB:
        raise RuntimeError("Resource admission check refused this phase")
    initial = lab.collect()
    baseline, notification_start = lab.dependencies(), sample_metrics(lab)
    save(lab.output / "dependency-sample.json", baseline)
    ramp = min(10 if profile == "spike" else max(1, users // 5), users)
    if profile == "spike":
        ramp = users
    if initial["unhealthy"] or max(item["ratio"] for item in baseline["postgres"].values()) >= .75:
        raise RuntimeError("Health or PostgreSQL connection admission check failed")
    args = lab.compose + ["run", "--rm", "--no-deps", "--use-aliases", "-T", "--name", runner_name,
        "-e", f"SHOP_LOAD_USERS={users}", "-e", f"SHOP_LOAD_LABEL={label}", "locust", "--headless", "-u", str(users),
        "-r", str(ramp), "-t", f"{seconds}s", "--stop-timeout", "8", "--exit-code-on-error", "0", "--only-summary",
        "--csv", f"/reports/{label}", "--csv-full-history", "--html", f"/reports/{label}.html"]
    process = subprocess.Popen(args, env=docker_env(), cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    samples, dependency_samples, reason = [], [], None
    began = time.monotonic()
    try:
        time.sleep(4)
        while process.poll() is None:
            sample = lab.collect(runner_name)
            samples.append(sample)
            save(lab.output / "runtime-sample.json", sample)
            if sample["unhealthy"] or sample["restarts"] > initial["restarts"]:
                reason = "Service unhealthy or restarted"
            elif sample["available_host_mib"] < memory_floor or shutil.disk_usage(ROOT).free < 512 * MIB:
                reason = "Insufficient host memory or disk headroom"
            elif sample["cpu_percent"] > 85 * (os.cpu_count() or 1):
                reason = "Isolated CPU use exceeded the safety threshold"
            if len(samples) % 3 == 0 and process.poll() is None:
                dependency = lab.dependencies()
                dependency_samples.append(dependency)
                save(lab.output / "dependency-sample.json", dependency)
                if max(item["ratio"] for item in dependency["postgres"].values()) >= .85:
                    reason = "PostgreSQL connection utilization exceeded 85%"
                if dependency["rabbitmq_ready"] + dependency["rabbitmq_unacknowledged"] > 500:
                    reason = "RabbitMQ backlog exceeded 500 deliveries"
            if reason or time.monotonic() - began > seconds + 70:
                reason = reason or "Load runner exceeded its time limit"
                break
            time.sleep(2)
    except (RuntimeError, ValueError, subprocess.TimeoutExpired):
        if process.poll() is None:
            reason = "Resource or health monitoring unavailable"
    finally:
        if process.poll() is None:
            command(["docker", "stop", "-t", "12", runner_name], timeout=18, required=False)
            process.wait(timeout=25)
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    end = lab.dependencies()
    save(lab.output / "dependency-sample.json", end)
    notification_end = sample_metrics(lab)
    latency = {}
    for name in ("processing", "event_age"):
        prefix = f"shop_notification_{name}_seconds_"
        count = notification_end.get(prefix + "count", 0) - notification_start.get(prefix + "count", 0)
        latency[name + "_mean_ms"] = round((notification_end[prefix + "sum"] - notification_start.get(prefix + "sum", 0)) * 1000 / count, 2) if count > 0 else None
        latency[name + "_samples"] = count
    redis = {key: end["redis"].get(key, 0) - baseline["redis"].get(key, 0) for key in ("keyspace_hits", "keyspace_misses")}
    accesses = sum(redis.values())
    invariants = lab.invariants(report.get("checks", {}))
    report.update(planned_users=users, profile=profile, exit_code=process.returncode, stop_reason=reason,
                  full_plateau=report.get("plateau_seconds", 0) >= max(10, seconds - users / ramp - 8),
                  invariants=invariants, invariants_passed=not any(invariants.values()),
                  first_sample=initial, resource_samples=samples, dependency_samples=[baseline, *dependency_samples, end],
                  notification_latency=latency, redis_hit_ratio=redis["keyspace_hits"] / accesses if accesses else None)
    report["sustainable"] = acceptable(report)
    save(lab.output / (label + "-result.json"), report)
    print(json.dumps({key: report.get(key) for key in ("planned_users", "requests", "requests_per_second", "failure_rate",
          "p95_ms", "http_statuses", "checks", "groups", "sustainable", "stop_reason")}), flush=True)
    return report


def run_profile(lab, options):
    lab.validate()
    lease = lab.state / "active.lock"
    try:
        lease.mkdir()
    except FileExistsError as error:
        raise RuntimeError("A load job already holds the lab lock") from error
    try:
        levels = [options.users] if options.users else PROFILES[options.profile]
        seconds = options.seconds or (3600 if options.profile == "endurance" else 60)
        results = []
        recovering = False
        for index, users in enumerate(levels, 1):
            if users > 100 and (not options.allow_high or not results or not results[-1]["sustainable"]):
                break
            if users > 100 and (host_headroom() < 1800 or max(
                    sample["cpu_percent"] for sample in results[-1]["resource_samples"]) > 60 * (os.cpu_count() or 1)):
                break
            recovery_started = time.monotonic()
            if recovering:
                for _ in range(12):
                    if not lab.collect()["unhealthy"]:
                        break
                    time.sleep(3)
            report = phase(lab, users, seconds, f"{options.label}-{index}-{users}", options.profile)
            results.append(report)
            if recovering:
                report["recovery_probe_elapsed_seconds"] = round(time.monotonic() - recovery_started, 3)
            if not report["invariants_passed"] or (report["stop_reason"] and not (options.profile == "recovery" and index == 2)):
                break
            if options.profile in ("recovery", "spike") and index == 2:
                recovering = True
        save(lab.output / (options.label + "-capacity.json"), {"profile": options.profile, "generated": datetime.now(timezone.utc).isoformat(),
             "maximum_sustainable_tested_users": max((item["planned_users"] for item in results if item["sustainable"]), default=None),
             "phases": [{key: item.get(key) for key in ("planned_users", "sustainable", "stop_reason", "recovery_probe_elapsed_seconds")}
                        for item in results]})
    finally:
        lease.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("start", "stop", "web", "monitoring", "validate"):
        sub.add_parser(action)
    run = sub.add_parser("run")
    run.add_argument("--profile", choices=PROFILES, default="load")
    run.add_argument("--users", type=int, choices=(10, 50, 100, 250, 500))
    run.add_argument("--seconds", type=int, choices=range(30, 14401), metavar="30..14400")
    run.add_argument("--allow-high", action="store_true")
    run.add_argument("--label", default="benchmark")
    options = parser.parse_args()
    lab = Lab(options.project)
    if options.action == "start":
        lab.start()
    elif options.action == "validate":
        LABS.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=LABS) as directory:
            config = Path(directory) / "validation.env"
            lab.write_config(config, Path(directory))
            lab.compose[5] = str(config)
            lab.validate()
        print("The isolated Compose model passed validation.")
    else:
        lab.validate()
        if options.action == "run":
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,22}", options.label):
                parser.error("Use a short lowercase label")
            if options.users and options.users > 100:
                parser.error("Use a stress or capacity profile with --allow-high so the lower steps can qualify first")
            run_profile(lab, options)
        elif options.action == "stop":
            command(lab.compose + ["--profile", "*", "stop", "-t", "10"], timeout=60)
        else:
            if host_headroom() < 850:
                raise RuntimeError("Insufficient RAM to launch the optional dashboard")
            profile, service = ("load-ui", "locust-web") if options.action == "web" else ("load-monitoring", "load-grafana")
            command(lab.compose + ["--profile", profile, "up", "-d", "--no-build", service])


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        message = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        raise SystemExit(message)
