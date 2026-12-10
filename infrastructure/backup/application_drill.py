"""Restore a local snapshot and exercise the application on an internal Docker network."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time
from types import SimpleNamespace

from backup import APPS, Backup, BackupError, DATABASES, ROOT, atomic, lock, run
from recovery import query, restore, restore_command


def drill(source, args):
    started = time.monotonic()
    restore(source, args)
    directory = source.data / "recovery" / args.target
    compose = restore_command(source, args.target, directory)
    checks = []
    probes = directory / "probe"
    probes.mkdir()
    user_container = args.target + "-auth-probe"
    try:
        network = run(["docker", "network", "inspect", "--format", "{{.Internal}}", args.target + "_default"],
                      operation="Verify internal application drill network", stdout=subprocess.PIPE).strip()
        if network != b"true":
            raise BackupError("Application drill requires an internal Docker network")
        candidates = set(query(compose, "users", "SELECT id::text FROM users WHERE is_active"))
        for database, table, column in (("orders", "orders", "user_id"), ("payments", "payment_attempts", "user_id"),
                                        ("delivery", "shipments", "user_id"), ("notifications", "notifications", "user_id"),
                                        ("support", "support_tickets", "customer_id")):
            candidates.intersection_update(query(compose, database, f"SELECT DISTINCT {column}::text FROM {table}"))
        if not candidates:
            raise BackupError("The drill requires a restored account with orders, payments, shipments, notifications and tickets")
        atomic(probes / "credentials.json", {"owner": sorted(candidates)[0],
               "email": f"recovery-{secrets.token_hex(6)}@example.com", "password": secrets.token_urlsafe(32)})
        run(compose + ["up", "-d", "--wait", "redis"], operation="Start isolated Redis for application probe")
        env = {"PYTHONPATH": "/app", "SECRET_KEY": secrets.token_hex(32), "ALGORITHM": "HS256", "ADMIN_USER_IDS": "",
               "SUPPORT_AGENT_USER_IDS": "", "BREVO_ENABLED": "false", "RESEND_ENABLED": "false"}
        base = compose + ["run", "--no-deps", "--entrypoint", "python", "-T",
                          "-v", f"{Path(__file__).with_name('application_probe.py')}:/application_probe.py:ro",
                          "-v", f"{probes}:/dr-probe:ro"]
        for name, value in env.items():
            base += ["-e", f"{name}={value}"]
        run(base + ["--name", user_container, "--use-aliases", "-d", "-e", "DR_SERVICE=user",
                    "user-service", "/application_probe.py"], operation="Start isolated authentication probe", stdout=subprocess.DEVNULL)
        for service in APPS[1:]:
            # Print only service-level pass lines. Raw container output can contain restored data.
            result = subprocess.run(base + ["--rm", "-e", f"DR_SERVICE={service}", f"{service}-service", "/application_probe.py"],
                                    timeout=120, capture_output=True)
            if result.returncode or f"{service}: application route checks passed".encode() not in result.stdout:
                detail = next((line for line in result.stdout.decode(errors="replace").splitlines()
                               if line.startswith("Recovery probe failed: ")), "No result from the application probe")
                raise BackupError(f"{service}: {detail}")
            checks.append(service)
            print(f"{service}: application route checks passed", flush=True)
    finally:
        credential_file = probes / "credentials.json"
        credential_file.unlink(missing_ok=True)
        if run(["docker", "ps", "-q", "--filter", f"name=^{user_container}$"],
               operation="Find isolated authentication probe", stdout=subprocess.PIPE).strip():
            run(["docker", "stop", "-t", "5", user_container], operation="Stop isolated authentication probe", stdout=subprocess.DEVNULL)
        run(compose + ["stop", "-t", "5", "redis", *["postgres-" + name for name in DATABASES]],
            operation="Stop isolated recovery services", stdout=subprocess.DEVNULL)
        result = {"time": time.time(), "success": len(checks) == len(APPS) - 1, "checks": checks,
                  "seconds": round(time.monotonic() - started, 3)}
        atomic(directory / "application-drill.json", result)
        state = source.state()
        state["application_recovery"] = result
        source.save(state)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("identifier")
    parser.add_argument("target")
    parser.add_argument("--confirm")
    parser.add_argument("--config", type=Path, default=ROOT / ".local-backups/disaster-recovery/settings.json")
    try:
        options = parser.parse_args()
        source = Backup(options.config)
        args = SimpleNamespace(identifier=options.identifier, target=options.target, files=False, confirm=options.confirm)
        with lock(source.control):
            drill(source, args)
    except (BackupError, KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error) if isinstance(error, BackupError) else "Application recovery verification could not finish", file=sys.stderr)
        sys.exit(1)
