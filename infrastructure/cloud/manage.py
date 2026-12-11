"""Operate an isolated cloud/demo project. It never reads the local platform .env."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys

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
PROVIDERS_FILE = "docker-compose.cloud-providers.yml"
PROVIDER_PROXY = "http://provider-proxy:3128"
PROVIDER_KEYS = {"CLOUD_BREVO_API_KEY", "CLOUD_BREVO_SENDER_EMAIL", "CLOUD_BREVO_TEST_RECIPIENT",
                 "CLOUD_RAZORPAY_TEST_KEY_ID", "CLOUD_RAZORPAY_TEST_KEY_SECRET", "CLOUD_RAZORPAY_TEST_WEBHOOK_SECRET"}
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
    def __init__(self, project, lightweight=False, *, ec2=False, brevo=False, razorpay_test=False):
        if not PROJECT.fullmatch(project):
            raise CloudError("Use a dedicated shop-demo-<name> or shop-cloud-<name> project")
        self.project = project
        self.demo = project.startswith("shop-demo-")
        if lightweight != project.startswith("shop-demo-lite-"):
            raise CloudError("Use --lightweight only with a dedicated shop-demo-lite-<name> project")
        self.lightweight = lightweight
        self.ec2, self.brevo, self.razorpay_test = ec2, brevo, razorpay_test
        self.providers = brevo or razorpay_test
        if self.demo and (ec2 or self.providers):
            raise CloudError("EC2 and provider integrations require a shop-cloud project")
        if ec2 and not sys.platform.startswith("linux"):
            raise CloudError("The EC2 memory profile is restricted to a Linux cloud host")
        self.files = [*FILES]
        if lightweight:
            self.files.append(LITE_FILE)
        if self.providers:
            self.files.append(PROVIDERS_FILE)
        if brevo:
            self.files.append("docker-compose.cloud-brevo.yml")
        if razorpay_test:
            self.files.append("docker-compose.cloud-razorpay-test.yml")
        self.path = STATE / project
        self.base = self.path / "stack.env"
        self.security = self.path / "security.env"
        self.config = self.path / "backup.json"
        if not self.path.resolve().is_relative_to(STATE.resolve()):
            raise CloudError("Cloud state must stay within its dedicated directory")
        self.compose = ["docker", "compose", "-p", project, "--env-file", str(self.base), "--env-file", str(self.security)]
        if self.providers:
            provider_file = self.path / "integrations.env"
            if not provider_file.is_file() or provider_file.is_symlink() or (os.name != "nt" and provider_file.stat().st_mode & 0o077):
                raise CloudError("Create a private regular integrations.env file with mode 600 in the project state directory")
            entries = set()
            for line in provider_file.read_text(encoding="utf-8").splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                key, _, value = line.partition("=")
                if key not in PROVIDER_KEYS or key in entries or not re.fullmatch(r"[A-Za-z0-9@._+%-]*", value):
                    raise CloudError("integrations.env accepts only unique cloud provider settings written as NAME=value")
                entries.add(key)
            self.compose.extend(["--env-file", str(provider_file)])
        for path in self.files:
            self.compose.extend(["-f", path])

    def init(self, hostname):
        if self.providers:
            raise CloudError("Prepare the base cloud project before enabling provider integrations")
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
        expected_services = SERVICES | ({"provider-proxy"} if self.providers else set())
        if config["name"] != self.project or set(current) != expected_services:
            raise CloudError("Unexpected Compose project or services")
        if not config["networks"]["default"].get("internal") or config["networks"]["default"]["name"] != self.project + "_default":
            raise CloudError("The private network must belong to this project")
        for volume in config["volumes"].values():
            if volume.get("external") or not volume["name"].startswith(self.project + "_"):
                raise CloudError("Refusing a volume outside this project")
        for name, service in current.items():
            if service.get("network_mode", "") or service.get("privileged"):
                raise CloudError(f"Unsafe network or privilege on {name}")
            expected_networks = {"default"}
            if (name == "notification-service" and self.brevo) or (name == "payment-service" and self.razorpay_test):
                expected_networks.add("provider_clients")
            if name == "provider-proxy":
                expected_networks = {"provider_clients", "provider_outbound"}
            if name != "caddy" and (service.get("ports") or set(service["networks"]) != expected_networks):
                raise CloudError(f"Unexpected public connectivity on {name}")
        networks = config["networks"]
        expected_networks = {"default", "ingress"} | ({"provider_clients", "provider_outbound"} if self.providers else set())
        if set(networks) != expected_networks or any(network.get("external") or network["name"] != self.project + "_" + name
                                                     for name, network in networks.items()):
            raise CloudError("Refusing external or unexpected networks")
        if self.providers and (not networks["provider_clients"].get("internal") or networks["provider_outbound"].get("internal")):
            raise CloudError("Providers may reach the Internet only through the CONNECT proxy")
        if self.providers:
            proxy = current["provider-proxy"]
            if (Path(proxy["build"]["context"]).resolve() != ROOT / "infrastructure/cloud/proxy"
                    or proxy.get("volumes") or set(proxy.get("cap_drop", [])) != {"ALL"}
                    or "no-new-privileges:true" not in proxy.get("security_opt", [])):
                raise CloudError("Provider proxy must use the restricted repository configuration")
        caddy = current["caddy"]
        ports = {(port["host_ip"], str(port["published"]), port["target"]) for port in caddy["ports"]}
        expected_ports = {("127.0.0.1", "3480", 80), ("127.0.0.1", "3444", 443)} if self.demo else {("0.0.0.0", "80", 80), ("0.0.0.0", "443", 443)}
        host = caddy["environment"]["CLOUD_HOST"]
        expected_origin = "https://localhost:3444" if self.demo else "https://" + host
        if (ports != expected_ports or (host != "localhost" if self.demo else not DNS.fullmatch(host))
                or caddy["environment"]["CLOUD_TLS_ISSUER"] != ("internal" if self.demo else "acme")
                or current["frontend"]["environment"]["APP_ORIGIN"] != expected_origin or set(caddy["networks"]) != {"default", "ingress"}):
            raise CloudError("Ingress or HTTPS origin does not match the selected mode")
        self.validate_providers(current, expected_origin)
        total = sum(limit_bytes(service["mem_limit"]) for service in current.values())
        if self.lightweight and total > 3_350 * 2**20:
            raise CloudError("Lightweight container limits exceed the isolated demonstration budget")
        print(f"Validated {self.project}: {len(current)} services, {total // 2**20} MiB combined container limits.")

    def validate_providers(self, current, origin):
        mail = current["notification-service"]["environment"]
        payment = current["payment-service"]
        keys = payment["environment"]
        webhook = current["caddy"]["environment"].get("CLOUD_RAZORPAY_WEBHOOK_ENABLED", "false")
        if (mail["PUBLIC_FRONTEND_URL"] != origin
                or any(mail[key] not in ("", "false") for key in ("RESEND_ENABLED", "RESEND_API_KEY"))):
            raise CloudError("Invalid cloud mail origin or unexpected provider")
        if self.brevo:
            sender = mail.get("BREVO_SENDER_EMAIL", "")
            if (mail["EMAIL_PROVIDER"] != "brevo" or mail["BREVO_ENABLED"] != "true" or mail["SMTP_HOST"]
                    or len(mail["BREVO_API_KEY"]) < 24 or mail.get("HTTPS_PROXY") != PROVIDER_PROXY
                    or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", sender)):
                raise CloudError("Invalid Brevo integration settings")
        elif (mail["EMAIL_PROVIDER"] != "smtp" or mail["SMTP_HOST"] != "mailpit"
              or any(mail[key] not in ("", "false") for key in ("BREVO_ENABLED", "BREVO_API_KEY"))
              or mail.get("HTTPS_PROXY")):
            raise CloudError("Default mode requires Mailpit")
        if self.razorpay_test:
            if (not re.fullmatch(r"rzp_test_[A-Za-z0-9]{8,64}", keys["RAZORPAY_KEY_ID"])
                    or len(keys["RAZORPAY_KEY_SECRET"]) < 12 or len(keys["RAZORPAY_WEBHOOK_SECRET"]) < 24
                    or keys["RAZORPAY_WEBHOOK_SECRET"] == keys["RAZORPAY_KEY_SECRET"]
                    or keys.get("HTTPS_PROXY") != PROVIDER_PROXY or webhook != "true" or payment.get("volumes")
                    or "ci_gateway:app" in " ".join(payment["command"])):
                raise CloudError("Razorpay requires Test Mode and a separate webhook secret")
        elif (keys["RAZORPAY_KEY_ID"] != "rzp_test_ci_fixture" or "ci_gateway:app" not in " ".join(payment["command"])
              or keys.get("HTTPS_PROXY") or webhook != "false"):
            raise CloudError("Default mode requires simulated payments and disabled ingress webhooks")

    def build(self, targets=None):
        allowed = APPS | {"frontend"} | ({"provider-proxy"} if self.providers else set())
        if targets and not set(targets) <= allowed:
            raise CloudError("Select only buildable services in this mode")
        default_targets = [*sorted(APPS), "frontend"]
        if self.providers:
            default_targets.append("provider-proxy")
        for service in targets or default_targets:
            _, free = host_memory_mib()
            if free < 2500:
                raise CloudError(f"Available RAM fell below 2,500 MiB before building {service}")
            invoke(self.compose + ["build", "--pull", service], f"Build {service}", timeout=1800)
            print(f"Built {service}")

    def bootstrap(self):
        if self.providers:
            raise CloudError("Provider modes require an existing initialized cloud stack")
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
        min_total, min_available, min_engine = (7000, 2000, 3500) if self.lightweight else (7600 if self.ec2 else 7800, 2400, 7000)
        if total < min_total or available < min_available or engine < min_engine:
            raise CloudError(f"Runtime memory gate refused startup (host {total} MiB, available {available} MiB, Docker {engine} MiB)")

    def start_lightweight_service(self, service):
        self.runtime_guard()
        invoke(self.compose + ["up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "300", service],
               f"Start lightweight {service}", timeout=330)
        print(f"Ready: {service}", flush=True)

    def start(self, approval):
        if self.providers:
            raise CloudError("Use apply-integrations on the already running cloud project")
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

    def apply_integrations(self, approval):
        if self.demo or approval != f"INTEGRATE {self.project}":
            raise CloudError("Integration changes require explicit approval for the existing cloud project")
        if not (self.path / "bootstrapped").is_file():
            raise CloudError("The existing cloud project must already be initialized")
        self.runtime_guard()
        running = set(invoke(self.compose + ["ps", "--status", "running", "--services"],
                             "Check existing cloud containers", capture=True).split())
        if not (DATABASES | {"redis", "rabbitmq", "user-service"}) <= running:
            raise CloudError("Start the existing cloud infrastructure before changing integrations")
        if self.providers:
            invoke(self.compose + ["up", "-d", "--no-deps", "--no-build", "--wait", "provider-proxy"],
                   "Start provider proxy")
        for service in ("notification-service", "payment-service", "caddy"):
            invoke(self.compose + ["up", "-d", "--no-deps", "--no-build", "--wait", service],
                   f"Apply cloud settings to {service}", timeout=180)
        if not self.providers:
            invoke(self.compose + ["-f", PROVIDERS_FILE, "stop", "provider-proxy"], "Stop the unused provider proxy")
        print(f"Applied approved integration settings to {self.project}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--lightweight", action="store_true")
    parser.add_argument("--ec2", action="store_true")
    parser.add_argument("--brevo", action="store_true")
    parser.add_argument("--razorpay-test", action="store_true")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init").add_argument("--host")
    for action in ("validate", "check-memory", "bootstrap", "stop", "backup-init", "backup-tick"):
        actions.add_parser(action)
    actions.add_parser("start").add_argument("--confirm")
    actions.add_parser("build").add_argument("services", nargs="*")
    actions.add_parser("apply-integrations").add_argument("--confirm")
    args = parser.parse_args()
    stack = Stack(args.project, lightweight=args.lightweight, ec2=args.ec2, brevo=args.brevo, razorpay_test=args.razorpay_test)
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
        stack.build(args.services)
    elif args.action == "bootstrap":
        stack.bootstrap()
    elif args.action == "start":
        stack.start(args.confirm)
    elif args.action == "apply-integrations":
        stack.apply_integrations(args.confirm)
    elif args.action == "stop":
        invoke(stack.compose + ["stop", "-t", "30"], "Stop only the selected project", timeout=120)


if __name__ == "__main__":
    try:
        main()
    except (CloudError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise SystemExit(str(error) if isinstance(error, CloudError) else type(error).__name__) from None
