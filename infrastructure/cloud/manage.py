"""Operate an isolated cloud/demo project. It never reads the local platform .env."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
STATE = ROOT / ".local-backups" / "cloud-deployment"
PG = dict(user="users", product="products", order="orders", payment="payments", delivery="delivery",
          notification="notifications", support="support")
APPS = {name + "-service" for name in (*PG, "cart")}
DATABASES = {"postgres-" + name for name in PG.values()}
SERVICES = APPS | DATABASES | {"redis", "rabbitmq", "mailpit", "frontend", "caddy"}
FILES = ["docker-compose.yml", "docker-compose.secure.yml", "docker-compose.cloud.yml"]
LITE_FILE = "docker-compose.demo-lite.yml"
LITE_START_ORDER = (
    *sorted(DATABASES), "redis", "rabbitmq", "mailpit", "user-service", "product-service",
    "cart-service", "order-service", "payment-service", "delivery-service",
    "notification-service", "support-service", "frontend", "caddy",
)
PROJECT = re.compile(r"shop-(?:cloud|demo)-[a-z0-9][a-z0-9-]{0,24}\Z")
DNS = re.compile(r"(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z")
ENV = {name: value for name, value in os.environ.items() if name.upper() in {
    "PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "APPDATA", "LOCALAPPDATA", "COMSPEC",
    "TMP", "TEMP", "PATHEXT", "PROGRAMDATA", "XDG_RUNTIME_DIR", "TMPDIR", "PROGRAMFILES",
}}


class CloudError(RuntimeError):
    pass


def invoke(command, label, *, stdin=None, timeout=180, capture=False, env=None):
    result = subprocess.run(command, cwd=ROOT, env=env or ENV, text=True, input=stdin, timeout=timeout,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode != 0:
        raise CloudError(f"{label} failed (exit {result.returncode}). Inspect the selected project locally.")
    return result.stdout if capture else None


def read_env(path):
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()
                if line and not line.lstrip().startswith("#"))


def write_private(path, contents):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
        stream.write(contents)


def limit_bytes(value):
    if isinstance(value, int):
        return value
    match = re.fullmatch(r"(\d+)([bkmg]?)", str(value).lower())
    if not match:
        raise CloudError("Unexpected memory limit representation")
    return int(match[1]) * {"": 1, "b": 1, "k": 2**10, "m": 2**20, "g": 2**30}[match[2]]


def host_memory_mib():
    if os.name == "nt":
        import ctypes

        class Memory(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in
                ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]

        data = Memory()
        data.length = ctypes.sizeof(data)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
            return data.total // 2**20, data.available // 2**20
    else:
        memory = dict((line.split(":", 1)[0], int(line.split()[1]) // 1024)
                      for line in Path("/proc/meminfo").read_text().splitlines()
                      if line.startswith(("MemTotal:", "MemAvailable:")))
        return memory["MemTotal"], memory["MemAvailable"]
    raise CloudError("Host memory headroom is unavailable")


class Stack:
    def __init__(self, project, lightweight=False):
        if not PROJECT.fullmatch(project):
            raise CloudError("Use a dedicated shop-demo-<name> or shop-cloud-<name> project")
        self.project = project
        self.demo = project.startswith("shop-demo-")
        if lightweight != project.startswith("shop-demo-lite-"):
            raise CloudError("Use --lightweight only with a dedicated shop-demo-lite-<name> project")
        self.lightweight = lightweight
        self.files = [*FILES, LITE_FILE] if lightweight else FILES
        self.path = STATE / project
        self.base = self.path / "stack.env"
        self.security = self.path / "security.env"
        self.config = self.path / "backup.json"
        if not self.path.resolve().is_relative_to(STATE.resolve()):
            raise CloudError("Cloud state must stay within its dedicated directory")
        self.compose = ["docker", "compose", "-p", project, "--env-file", str(self.base), "--env-file", str(self.security)]
        for path in self.files:
            self.compose.extend(["-f", path])

    def init(self, hostname):
        if self.demo:
            if hostname and hostname != "localhost":
                raise CloudError("The local demonstration uses localhost")
            hostname = "localhost"
        elif not hostname or not DNS.fullmatch(hostname):
            raise CloudError("Supply a fully qualified lowercase hostname for the cloud configuration")
        self.path.mkdir(parents=True, exist_ok=False, mode=0o700)
        origin = "https://localhost:3444" if self.demo else "https://" + hostname
        values = {
            "SHOP_BROWSER_ORIGIN": origin, "CLOUD_HOST": hostname, "CLOUD_BIND_IP": "127.0.0.1" if self.demo else "0.0.0.0",
            "CLOUD_HTTP_PORT": 3480 if self.demo else 80, "CLOUD_HTTPS_PORT": 3444 if self.demo else 443,
            "CLOUD_TLS_ISSUER": "internal" if self.demo else "acme",
            "POSTGRES_PASSWORD": secrets.token_hex(32), "PASSWORD_RESET_SIGNING_KEY": secrets.token_hex(32),
            "RAZORPAY_KEY_ID": "rzp_test_ci_fixture", "RAZORPAY_KEY_SECRET": "fixture-only", "ADMIN_USER_IDS": "",
        }
        write_private(self.base, "".join(f"{name}={value}\n" for name, value in values.items()))
        invoke(["node", "infrastructure/security/initialize-credentials.mjs", str(self.security)], "Generate isolated credentials")
        write_private(self.path / "restic-password", secrets.token_hex(48) + "\n")
        settings = {
            "project": self.project, "directory": str(self.path / "backup"), "restic": shutil.which("restic") or "restic",
            "password_file": str(self.path / "restic-password"), "env_files": [str(self.base), str(self.security)],
            "compose_files": self.files, "host_files": [str(self.base), str(self.security), *self.files,
                          "infrastructure/cloud/Caddyfile", "infrastructure/cloud/rabbitmq.conf"],
            "limit_bytes": 8 * 2**30, "min_free_bytes": 2 * 2**30,
        }
        write_private(self.config, json.dumps(settings, indent=2) + "\n")
        print(f"Prepared {self.project} locally. Nothing was provisioned or started.")

    def validate(self):
        config = json.loads(invoke(self.compose + ["config", "--format", "json"], "Render isolated stack", capture=True))
        current = config["services"]
        if config["name"] != self.project or set(current) != SERVICES:
            raise CloudError("Unexpected Compose project or services")
        if not config["networks"]["default"].get("internal") or config["networks"]["default"]["name"] != self.project + "_default":
            raise CloudError("The private network must belong to this project")
        for volume in config["volumes"].values():
            if volume.get("external") or not volume["name"].startswith(self.project + "_"):
                raise CloudError("Refusing a volume outside this project")
        for name, service in current.items():
            if service.get("network_mode", "") or service.get("privileged"):
                raise CloudError(f"Unsafe network or privilege on {name}")
            if name != "caddy" and (service.get("ports") or set(service["networks"]) != {"default"}):
                raise CloudError(f"Unexpected public connectivity on {name}")
        caddy = current["caddy"]
        ports = {(port["host_ip"], str(port["published"]), port["target"]) for port in caddy["ports"]}
        expected_ports = {("127.0.0.1", "3480", 80), ("127.0.0.1", "3444", 443)} if self.demo else {("0.0.0.0", "80", 80), ("0.0.0.0", "443", 443)}
        host = caddy["environment"]["CLOUD_HOST"]
        expected_origin = "https://localhost:3444" if self.demo else "https://" + host
        if (ports != expected_ports or (host != "localhost" if self.demo else not DNS.fullmatch(host))
                or caddy["environment"]["CLOUD_TLS_ISSUER"] != ("internal" if self.demo else "acme")
                or current["frontend"]["environment"]["APP_ORIGIN"] != expected_origin or set(caddy["networks"]) != {"default", "ingress"}):
            raise CloudError("Ingress or HTTPS origin does not match the selected mode")
        mail = current["notification-service"]["environment"]
        payment = current["payment-service"]
        if (mail["EMAIL_PROVIDER"] != "smtp" or mail["SMTP_HOST"] != "mailpit"
                or any(mail[key] not in ("", "false") for key in ("BREVO_ENABLED", "BREVO_API_KEY", "RESEND_ENABLED", "RESEND_API_KEY"))
                or payment["environment"]["RAZORPAY_KEY_ID"] != "rzp_test_ci_fixture" or "ci_gateway:app" not in " ".join(payment["command"])):
            raise CloudError("This template requires fixture payments and local email")
        total = sum(limit_bytes(service["mem_limit"]) for service in current.values())
        if self.lightweight and total > 3_350 * 2**20:
            raise CloudError("Lightweight container limits exceed the isolated demonstration budget")
        print(f"Validated {self.project}: {len(current)} services, {total // 2**20} MiB combined container limits.")

    def build(self):
        for service in (*sorted(APPS), "frontend"):
            _, free = host_memory_mib()
            if free < 2500:
                raise CloudError(f"Available RAM fell below 2,500 MiB before building {service}")
            invoke(self.compose + ["build", "--pull", service], f"Build {service}", timeout=1800)
            print(f"Built {service}")

    def bootstrap(self):
        self.runtime_guard()
        progress = self.path / "bootstrap-progress"
        if (self.path / "bootstrapped").exists():
            raise CloudError("This project is already initialized")
        if not self.lightweight or not progress.is_dir():
            for kind, args in (("volumes", ["volume", "ls", "-q"]), ("containers", ["ps", "-aq"])):
                existing = invoke(["docker", *args, "--filter", f"label=com.docker.compose.project={self.project}"],
                                  f"Check existing {kind}", capture=True)
                if existing.strip():
                    raise CloudError("Bootstrap is fresh-project only. Use the backup-aware migration procedure for existing data.")
            if self.lightweight:
                progress.mkdir(mode=0o700)
        if not self.lightweight:
            invoke(self.compose + ["up", "-d", "--no-build", "--wait", *sorted(DATABASES)],
                   "Start fresh PostgreSQL databases", timeout=300)
        base, credentials = read_env(self.base), read_env(self.security)
        for name, database in PG.items():
            if self.lightweight:
                if (progress / name).is_file():
                    continue
                service = "postgres-" + database
                self.start_lightweight_service(service)
                try:
                    self.initialize_database(name, database, base, credentials)
                finally:
                    invoke(self.compose + ["stop", service], f"Stop the isolated {database} bootstrap database")
                write_private(progress / name, "initialized\n")
            else:
                self.initialize_database(name, database, base, credentials)
        write_private(self.path / "bootstrapped", "fresh database initialization completed\n")
        print("Fresh databases initialized. The storefront has not been started.")

    def initialize_database(self, name, database, base, credentials):
        role = "shop_" + name
        password = credentials[f"HARDENED_DB_{name.upper()}_PASSWORD"]
        bootstrap = base["POSTGRES_PASSWORD"]
        if not re.fullmatch(r"[a-f0-9]{64}", password) or not re.fullmatch(r"[a-f0-9]{64}", bootstrap):
            raise CloudError("Expected generated hexadecimal credentials")
        app_env = {**ENV, "DATABASE_URL": f"postgresql+asyncpg://postgres:{bootstrap}@postgres-{database}:5432/{database}_db"}
        invoke(self.compose + ["run", "--rm", "--no-deps", "-T", "-e", "DATABASE_URL", "--entrypoint", "alembic",
                               name + "-service", "upgrade", "head"], f"Initialize {database} migrations", env=app_env)
        sql = f"""
BEGIN;
DO $role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
        CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '{password}';
    END IF;
END;
$role$;
REVOKE CONNECT, TEMP ON DATABASE {database}_db FROM PUBLIC;
GRANT CONNECT ON DATABASE {database}_db TO {role};
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO {role};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role};
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role};
REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM {role};
COMMIT;
"""
        invoke(self.compose + ["exec", "-T", "postgres-" + database, "sh", "-ec",
                               'psql -Xq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
               f"Create restricted role for {name}", stdin=sql)

    def runtime_guard(self):
        total, available = host_memory_mib()
        engine = json.loads(invoke(["docker", "info", "--format", "{{json .MemTotal}}"], "Verify Docker memory", capture=True)) // 2**20
        min_total, min_available, min_engine = (7000, 2000, 3500) if self.lightweight else (7800, 2400, 7000)
        if total < min_total or available < min_available or engine < min_engine:
            raise CloudError(f"Runtime memory gate refused startup (host {total} MiB, available {available} MiB, Docker {engine} MiB)")

    def start_lightweight_service(self, service):
        self.runtime_guard()
        invoke(self.compose + ["up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "300", service],
               f"Start lightweight {service}", timeout=330)
        print(f"Ready: {service}", flush=True)

    def start(self, approval):
        if not self.demo and approval != f"PUBLISH {self.project}":
            raise CloudError("Public startup requires explicit confirmation for this project")
        if not (self.path / "bootstrapped").is_file():
            raise CloudError("Initialize the isolated PostgreSQL databases first")
        if self.lightweight:
            for service in LITE_START_ORDER:
                self.start_lightweight_service(service)
        else:
            self.runtime_guard()
            invoke(self.compose + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "240", *sorted(SERVICES - {"caddy"})],
                   "Start and check private dependencies", timeout=360)
            invoke(self.compose + ["up", "-d", "--no-build", "--wait", "caddy"], "Start approved ingress")
        print(f"Validated services and started ingress for {self.project}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--lightweight", action="store_true")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init").add_argument("--host")
    for action in ("validate", "check-memory", "build", "bootstrap", "stop", "backup-init", "backup-tick"):
        actions.add_parser(action)
    actions.add_parser("start").add_argument("--confirm")
    args = parser.parse_args()
    stack = Stack(args.project, lightweight=args.lightweight)
    if args.action == "init":
        stack.init(args.host)
        return
    if args.action == "check-memory":
        stack.runtime_guard()
        print(f"Startup memory gate passed for {stack.project}.")
        return
    if args.action in {"backup-init", "backup-tick"}:
        settings = json.loads(stack.config.read_text(encoding="utf-8"))
        expected = stack.path / "backup"
        if (settings["project"] != stack.project or Path(settings["directory"]).resolve() != expected.resolve()
                or settings.get("offsite") or (expected / "control/cloud-policy.json").exists()):
            raise CloudError("The cloud backup worker requires its isolated local-only repository")
        import sys
        command = "init" if args.action == "backup-init" else "tick"
        invoke([sys.executable, "infrastructure/backup/backup.py", "--config", str(stack.config), command],
               "Cloud host encrypted backup worker", timeout=3600)
        print("Cloud host backup operation completed.")
        return
    stack.validate()
    if args.action == "build":
        stack.build()
    elif args.action == "bootstrap":
        stack.bootstrap()
    elif args.action == "start":
        stack.start(args.confirm)
    elif args.action == "stop":
        invoke(stack.compose + ["stop", "-t", "30"], "Stop only the selected project", timeout=120)


if __name__ == "__main__":
    try:
        main()
    except (CloudError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise SystemExit(str(error) if isinstance(error, CloudError) else type(error).__name__) from None
