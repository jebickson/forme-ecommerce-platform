"""Install as a root-owned launcher and run as the existing Ubuntu Docker user."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener


ROOT = Path("/home/ubuntu/forme-ecommerce-platform")
PROJECT = "shop-cloud-jebickson"
ORIGIN = "https://3-26-206-124.sslip.io"
STATE = ROOT / ".local-backups" / "cloud-deployment" / PROJECT
CONFIG = Path("/etc/jebicksonshop/deployment-mode")
REPO = "jebickson/forme-ecommerce-platform"
BACKENDS = ("user", "product", "cart", "order", "payment", "delivery", "notification", "support")
APPS = [name + "-service" for name in BACKENDS] + ["frontend"]
POSTGRES_APPS = [name + "-service" for name in BACKENDS if name != "cart"]
DATABASES = ["postgres-" + name for name in ("users", "products", "orders", "payments", "delivery", "notifications", "support")]
ENV = {"HOME": "/home/ubuntu", "PATH": "/usr/local/bin:/usr/bin:/bin",
       "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes"}


class DeploymentError(RuntimeError):
    pass


def run(args, label, *, capture=False, timeout=180):
    try:
        result = subprocess.run(args, cwd=ROOT, env=ENV, check=False, text=True,
                                stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise DeploymentError(f"{label} could not complete") from None
    if result.returncode:
        raise DeploymentError(f"{label} failed")
    return result.stdout.strip() if capture else None


def git(*args, capture=False):
    return run(["git", *args], "Git operation", capture=capture)


def services_for_paths(paths):
    affected = set()
    for path in paths:
        if path.endswith(".md") or path.startswith((".github/", "docs/", "infrastructure/ci/", "frontend/tests/")):
            continue
        if path.startswith("frontend/"):
            affected.add("frontend")
            continue
        if path.startswith("infrastructure/resilience/") or path == "infrastructure/api-docs/shop_api_docs.py":
            affected.update(APPS[:-1])
            continue
        match = re.fullmatch(r"services/([^/]+)/(.*)", path)
        if match and match[1] in APPS:
            service, change = match.groups()
            if change.startswith("alembic/") or change == "alembic.ini":
                raise DeploymentError("Schema changes require the manual backup-aware migration and rollback procedure")
            if not change.startswith("tests/"):
                affected.add(service)
            continue
        raise DeploymentError("Infrastructure or unclassified files changed. Rehearse and apply them manually.")
    return [service for service in APPS if service in affected]


def provider_mode():
    info = CONFIG.stat()
    if CONFIG.is_symlink() or info.st_uid != 0 or info.st_mode & 0o022 or not CONFIG.is_file():
        raise DeploymentError("Deployment mode must be a root-owned, non-writable regular file")
    mode = CONFIG.read_text(encoding="ascii").strip()
    choices = {"demo": [], "brevo": ["--brevo"], "razorpay-test": ["--razorpay-test"],
               "brevo+razorpay-test": ["--brevo", "--razorpay-test"]}
    if mode not in choices:
        raise DeploymentError("Unsupported host deployment mode")
    return choices[mode]


def compose_for(flags):
    args = ["docker", "compose", "-p", PROJECT, "--env-file", str(STATE / "stack.env"),
            "--env-file", str(STATE / "security.env")]
    files = ["docker-compose.yml", "docker-compose.secure.yml", "docker-compose.cloud.yml"]
    if flags:
        args += ["--env-file", str(STATE / "integrations.env")]
        files.append("docker-compose.cloud-providers.yml")
    if "--brevo" in flags:
        files.append("docker-compose.cloud-brevo.yml")
    if "--razorpay-test" in flags:
        files.append("docker-compose.cloud-razorpay-test.yml")
    return args + [part for file in files for part in ("-f", file)]


def inspect_container(compose, service):
    container = run(compose + ["ps", "-q", service], f"Locate {service}", capture=True)
    if not re.fullmatch(r"[a-f0-9]{12,64}", container):
        raise DeploymentError(f"Expected one running {service}")
    return json.loads(run(["docker", "inspect", container], f"Inspect {service}", capture=True))[0]


def verify_provider_settings(compose):
    expected = json.loads(run(compose + ["config", "--format", "json"], "Read Compose model", capture=True))
    for service, keys in {
        "caddy": ("CLOUD_HOST", "CLOUD_TLS_ISSUER", "CLOUD_RAZORPAY_WEBHOOK_ENABLED"),
        "frontend": ("APP_ORIGIN",),
        "notification-service": ("EMAIL_PROVIDER", "SMTP_HOST", "BREVO_ENABLED", "BREVO_API_KEY",
                                 "BREVO_SENDER_EMAIL", "BREVO_TEST_RECIPIENT", "PUBLIC_FRONTEND_URL", "HTTPS_PROXY"),
        "payment-service": ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "HTTPS_PROXY"),
    }.items():
        actual = dict(pair.split("=", 1) for pair in inspect_container(compose, service)["Config"]["Env"])
        desired = expected["services"][service]["environment"]
        if any(actual.get(key, "") != desired.get(key, "") for key in keys):
            raise DeploymentError(f"Running and configured provider settings differ for {service}")


def health(compose):
    for service in [*APPS, *DATABASES, "redis", "rabbitmq", "caddy"]:
        state = inspect_container(compose, service)["State"]
        if not state.get("Running") or state.get("Health", {}).get("Status") != "healthy":
            raise DeploymentError(f"Health check failed for {service}")
    for service in POSTGRES_APPS:
        run(compose + ["exec", "-T", service, "alembic", "current", "--check-heads"], f"Check migrations for {service}")
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(ORIGIN + "/", timeout=12) as response:
            if response.status != 200:
                raise ValueError
        with opener.open(ORIGIN + "/api/products?limit=1", timeout=12) as response:
            catalog = json.loads(response.read(512 * 1024))
            if response.status != 200 or not isinstance(catalog.get("items"), list):
                raise ValueError
    except (OSError, ValueError, AttributeError):
        raise DeploymentError("Public HTTPS storefront or catalog smoke check failed") from None


def write_receipt(receipt, stage):
    target = STATE / "deployment-receipt.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({**receipt, "stage": stage}, indent=2) + "\n", encoding="ascii")
    temporary.replace(target)


def start_service(compose, service):
    run(compose + ["up", "-d", "--no-deps", "--no-build", "--wait", "--wait-timeout", "100", service],
        f"Start {service}", timeout=120)


def verify_backup_config(config):
    settings = json.loads(config.read_text(encoding="utf-8"))
    expected = STATE / "backup"
    if (settings["project"] != PROJECT or Path(settings["directory"]).resolve() != expected.resolve()
            or settings.get("offsite") or (expected / "control/cloud-policy.json").exists()):
        raise DeploymentError("Deployment backup requires the existing local-only encrypted EC2 repository")


def verified_backup_since(started):
    state = json.loads((STATE / "backup" / "control" / "state.json").read_text(encoding="utf-8"))
    for item in state["history"]:
        if (item["started"] >= started and item["kind"] == "db" and item["consistent"]
                and item["success"] and item["verified"]
                and set(item["coverage"]) == {name.removeprefix("postgres-") for name in DATABASES}
                and re.fullmatch(r"[a-f0-9]{8}", item["snapshot"])):
            return item["snapshot"]
    raise DeploymentError("No new verified consistent backup covering all seven databases was recorded")


@contextmanager
def deployment_lock():
    import fcntl

    with (STATE / "deployment.lock").open("a", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeploymentError("Another EC2 deployment holds the host lock") from None
        yield


def deploy(commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise DeploymentError("Expected a full Git commit SHA")
    if Path.cwd().resolve() != ROOT:
        os.chdir(ROOT)
    if not (STATE / "bootstrapped").is_file():
        raise DeploymentError("Existing cloud deployment state is missing")
    previous_receipt = STATE / "deployment-receipt.json"
    if previous_receipt.exists() and json.loads(previous_receipt.read_text(encoding="ascii"))["stage"] not in {
        "deployed", "rolled-back"
    }:
        raise DeploymentError("Previous deployment did not finish. Review the host rollback receipt before proceeding.")
    if git("remote", "get-url", "origin", capture=True) not in {
        f"https://github.com/{REPO}.git", f"https://github.com/{REPO}",
        f"git@github.com:{REPO}.git", f"git@github.com:{REPO}",
    }:
        raise DeploymentError("Unexpected source repository")
    if git("status", "--porcelain", "--untracked-files=normal", capture=True):
        raise DeploymentError("The EC2 checkout has local changes. Resolve them without discarding host settings.")
    git("fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
    if git("rev-parse", "origin/main", capture=True) != commit:
        raise DeploymentError("The approved commit is no longer the tip of main")
    previous = git("rev-parse", "HEAD", capture=True)
    git("merge-base", "--is-ancestor", previous, commit)
    affected = services_for_paths(git("diff", "--name-only", "--no-renames", "-z", previous, commit, capture=True).split("\0")[:-1])
    flags = provider_mode()
    compose = compose_for(flags)
    manage = [sys.executable, "infrastructure/cloud/manage.py", PROJECT, "--ec2", *flags]
    if not affected:
        print("No application images need deployment.")
        return
    run(manage + ["validate"], "Validate live cloud model")
    verify_provider_settings(compose)
    health(compose)
    run(manage + ["check-memory"], "Check current EC2 memory")
    docker_root = run(["docker", "info", "--format", "{{.DockerRootDir}}"], "Locate Docker storage", capture=True)
    if not Path(docker_root).is_absolute() or min(shutil.disk_usage(path).free for path in (ROOT, docker_root)) < 6 * 1024**3:
        raise DeploymentError("Deployment requires at least 6 GiB free on both the checkout and Docker filesystems")
    config = STATE / "backup.json"
    verify_backup_config(config)
    backups = {}
    label = f"{previous[:12]}-{int(time.time())}"
    for service in affected:
        running = inspect_container(compose, service)
        tag = running["Config"]["Image"]
        if tag not in {f"{PROJECT}-{service}", f"{PROJECT}-{service}:latest"}:
            raise DeploymentError(f"Unexpected deployed image tag for {service}")
        saved = f"shop-rollback/{service}:{label}"
        run(["docker", "image", "tag", running["Image"], saved], f"Retain rollback image for {service}")
        backups[service] = (saved, tag)
    backup = [sys.executable, "infrastructure/backup/backup.py", "--config", str(config)]
    receipt = {"previous": previous, "candidate": commit, "services": affected, "images": backups}
    write_receipt(receipt, "backing-up")
    started = time.time()
    run(backup + ["backup", "db", "--consistent", "--confirm", f"PAUSE {PROJECT}"],
        "Create verified consistent database backup", timeout=600)
    receipt["backup"] = verified_backup_since(started)
    print(f"Verified database snapshot {receipt['backup']}. Rollback tag suffix {label}.", flush=True)
    cutover = False
    write_receipt(receipt, "starting")
    try:
        git("switch", "--detach", commit)
        run(manage + ["validate"], "Validate candidate cloud model")
        run(manage + ["build", *affected], "Build changed application images", timeout=1500)
        for service in affected:
            if service in POSTGRES_APPS:
                run(compose + ["run", "--rm", "--no-deps", "-T", "--entrypoint", "alembic",
                               service, "current", "--check-heads"], f"Check candidate migrations for {service}")
        git("fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
        if git("rev-parse", "origin/main", capture=True) != commit:
            raise DeploymentError("Main advanced during the build")
        run(manage + ["check-memory"], "Check EC2 memory before cutover")
        write_receipt(receipt, "cutover")
        cutover = True
        for service in affected:
            start_service(compose, service)
        verify_provider_settings(compose)
        health(compose)
    except (DeploymentError, OSError, ValueError, KeyError, KeyboardInterrupt):
        write_receipt(receipt, "rolling-back")
        git("switch", "--detach", previous)
        for service, (saved, tag) in backups.items():
            run(["docker", "image", "tag", saved, tag], f"Restore previous image tag for {service}")
        if cutover:
            for service in affected:
                start_service(compose, service)
            health(compose)
            print("Previous release restored and verified.", flush=True)
        write_receipt(receipt, "rolled-back")
        raise
    write_receipt(receipt, "deployed")
    print(f"Deployed {commit[:12]} and verified HTTPS, service health and migrations.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        with deployment_lock():
            deploy(args.commit)
    except DeploymentError as error:
        sys.exit(str(error))
    except (OSError, ValueError, KeyError):
        sys.exit("EC2 deployment stopped. Inspect the host status without exporting configuration.")


if __name__ == "__main__":
    main()
