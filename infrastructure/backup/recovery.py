"""Restore only into fresh isolated infrastructure. Consumers are never started."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from urllib.parse import quote
from zipfile import ZipFile

from backup import APPS, BackupError, DATABASES, ROOT, atomic, confirmation, run
from capture import OBS, VOLUMES, PG_VERSION

DATA = ("users", "products", "orders", "payments", "delivery", "notifications", "support")
TABLES = dict(zip(DATA, ("users", "products", "orders", "payment_attempts", "shipments", "notifications", "support_tickets")))
SAFE_TARGET = re.compile(r"shop-dr-[a-z0-9][a-z0-9-]{0,36}")
ARCHIVE_ID = re.compile(r"[0-9a-f]{8,64}")
TAR_RESTORE = '''set -eu
directory=$1
test -d "$directory"
test -z "$(ls -A "$directory")"
exec tar -xf - -C "$directory"
'''


def snapshot(source, identifier):
    if not ARCHIVE_ID.fullmatch(identifier):
        raise BackupError("Use the verified hexadecimal snapshot ID")
    matches = [item for item in source.snapshot_list("--tag", "verified") if item["id"].startswith(identifier)]
    if len(matches) != 1:
        raise BackupError("Snapshot is not uniquely verified")
    return matches[0]["id"]


def restore_command(source, target, state_dir):
    compose = ["docker", "compose", "-p", target, "--env-file", str(state_dir / "fixture.env"),
               "-f", "docker-compose.yml", "-f", "infrastructure/backup/restore.compose.yml"]
    extra = state_dir / "rabbit-node.json"
    if extra.exists():
        compose += ["-f", str(extra)]
    scratch = state_dir / "cloud-scratch.json"
    if scratch.exists():
        compose += ["-f", str(scratch)]
    return compose


def pipe_entry(args, entry, operation):
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            shutil.copyfileobj(entry, proc.stdin, length=1024 * 1024)
            proc.stdin.close()
        except BrokenPipeError as error:
            raise BackupError(operation + " closed its input") from error
        if proc.wait() != 0:
            raise BackupError(operation + " failed")


def pg(compose, name, *args):
    return compose + ["exec", "-T", "postgres-" + name, "sh", "-ec", *args]


def query(compose, name, sql):
    return run(pg(compose, name, 'exec psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"', "sh", sql),
               operation=f"Validate {name} database", stdout=subprocess.PIPE).decode().splitlines()


def inventory_report(compose):
    counts = {name: int(query(compose, name, f"SELECT count(*) FROM public.{table}")[0])
              for name, table in TABLES.items()}
    customers = set(query(compose, "users", "SELECT id::text FROM users"))
    orders = dict(line.split("|") for line in query(compose, "orders", "SELECT id::text, user_id::text FROM orders"))
    orphaned = {"order_customers": sum(owner not in customers for owner in orders.values())}
    for name, table, owner in (("payments", "payment_attempts", "user_id"),
                               ("delivery", "shipments", "user_id"), ("support", "support_tickets", "customer_id")):
        rows = query(compose, name, f"SELECT order_id::text, {owner}::text FROM {table} WHERE order_id IS NOT NULL")
        orphaned[name + "_orders"] = sum(orders.get(order) != customer for order, customer in (row.split("|") for row in rows))
    products = set(query(compose, "products", "SELECT id::text FROM products"))
    sold = set(query(compose, "orders", "SELECT DISTINCT product_id::text FROM order_items"))
    orphaned["historical_products_missing"] = len(sold - products)
    counts["inventory_reservations"] = int(query(compose, "products", "SELECT count(*) FROM inventory_reservations")[0])
    counts["email_delivery_records"] = int(query(compose, "notifications", "SELECT count(*) FROM email_deliveries")[0])
    return counts, orphaned


def restore_db(compose, archive, name, revisions):
    has_schema = query(compose, name, "SELECT count(*) FROM pg_tables WHERE schemaname='public'")[0]
    if has_schema != "0":
        raise BackupError("Recovery target already has application tables")
    # Target postgres is a fresh bootstrap superuser with a distinct credential. Preserve it.
    roles = archive.read(f"postgres/{name}.roles.sql").decode("utf-8")
    roles = "\n".join(line for line in roles.splitlines()
                      if line not in ("CREATE ROLE postgres;", 'CREATE ROLE "postgres";')
                      and not re.match(r'^ALTER ROLE (?:"postgres"|postgres)\s', line))
    run(pg(compose, name, 'exec psql -Xq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'),
        operation=f"Restore {name} roles", input=roles.encode(), stdout=subprocess.DEVNULL)
    with archive.open(f"postgres/{name}.dump") as entry:
        pipe_entry(pg(compose, name, 'exec pg_restore --exit-on-error --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"'),
                   entry, f"Restore {name} database")
    current = run(pg(compose, name, PG_VERSION), operation=f"Read restored {name} revision",
                  stdout=subprocess.PIPE).decode().split()
    if current != revisions:
        raise BackupError(f"Restored {name} Alembic revision differs")


def restore_volume(compose, archive, name, service, path):
    container = run(compose + ["ps", "-a", "-q", service], operation="Find recovery volume",
                    stdout=subprocess.PIPE).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{12,64}", container):
        raise BackupError("Expected one isolated volume owner")
    helper = ["docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--volumes-from",
              container + ":rw", "redis:7-alpine"]
    if name == "redis":
        script = '''set -eu
        test ! -e /data/dump.rdb
        cat > /data/dump.rdb
        redis-check-rdb /data/dump.rdb >/dev/null
        chown redis:redis /data/dump.rdb
        '''
        with archive.open("redis/dump.rdb") as entry:
            pipe_entry(helper + ["sh", "-ec", script], entry, "Restore and validate Redis RDB")
    else:
        with archive.open(f"volumes/{name}.tar") as entry:
            pipe_entry(helper + ["sh", "-ec", TAR_RESTORE, "sh", path], entry, f"Restore {name} volume")


def restore(source, args, *, work=None):
    if args.target == source.project or not SAFE_TARGET.fullmatch(args.target):
        raise BackupError("Restore targets must start with shop-dr- and must differ from the source")
    identifier = snapshot(source, args.identifier)
    confirmation(args.confirm, f"RESTORE {args.identifier} INTO {args.target}")
    existing = run(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={args.target}"],
                   operation="Check recovery containers", stdout=subprocess.PIPE)
    volumes = run(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={args.target}"],
                  operation="Check recovery volumes", stdout=subprocess.PIPE)
    if existing.strip() or volumes.strip():
        raise BackupError("The recovery project already has containers or volumes")
    started = time.time()
    directory = work or source.data / "recovery" / args.target
    directory.mkdir(parents=True, exist_ok=False)
    if work is not None:
        # Private staging uses disposable storage and never creates a database volume.
        (directory / "cloud-scratch.json").write_text(
            "services:\n" + "".join(
                f"  postgres-{name}:\n    volumes: !override []\n"
                "    tmpfs: [/var/lib/postgresql/data:size=512m]\n"
                for name in DATABASES
            ), encoding="utf-8",
        )
    with (directory / "fixture.env").open("x", encoding="utf-8") as file:
        file.write("POSTGRES_USER=postgres\nPOSTGRES_PASSWORD=" + secrets.token_hex(32) + "\n")
        file.write("RAZORPAY_KEY_ID=rzp_test_recovery_fixture\nRAZORPAY_KEY_SECRET=fixture-only\n")
        file.write("BREVO_ENABLED=false\nRESEND_ENABLED=false\nRABBITMQ_APP_PASSWORD=" + secrets.token_hex(32) + "\n")
    compose = restore_command(source, args.target, directory)
    status = {"time": started, "snapshot": args.identifier, "success": False}
    try:
        with tempfile.TemporaryFile(dir=directory) as bundle:
            source.restic("dump", identifier, "/backup.zip", operation="Decrypt recovery snapshot", stdout=bundle)
            bundle.seek(0)
            with ZipFile(bundle) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                if manifest["version"] != 1 or manifest["project"] != source.project:
                    raise BackupError("Snapshot does not match the configured source")
                covered = manifest["coverage"]
                has_db = all(name in covered for name in DATABASES)
                if not has_db and not args.files:
                    raise BackupError("This snapshot is file-only; specify --files")
                if has_db:
                    run(compose + ["up", "-d", "--wait", "--wait-timeout", "180", "--no-build",
                                   *["postgres-" + name for name in DATABASES]], operation="Start isolated databases")
                    for name in DATABASES:
                        restore_db(compose, archive, name, manifest["revisions"][name])
                    status["records"], status["relationship_warnings"] = inventory_report(compose)
                if args.files:
                    restore_files(source, args.target, directory, compose, archive, manifest)
                status.update(success=True, databases=len(DATABASES) if has_db else 0,
                              point_age_seconds=max(0, round(started - manifest["captured"], 3)))
    except BackupError as error:
        status["error"] = str(error)
        raise
    finally:
        status["duration_seconds"] = round(time.time() - started, 3)
        atomic(directory / "result.json", status)
        if work is None:
            state = source.state()
            state["recovery"] = status
            source.save(state)
    print(f"Isolated restore {args.target}: {status['duration_seconds']} seconds; "
          f"snapshot age {status['point_age_seconds']} seconds")


def restore_files(source, target, directory, compose, archive, manifest):
    names = set(archive.namelist())
    if "redis/dump.rdb" in names:
        run(compose + ["create", "--no-build", "redis"], operation="Create isolated Redis")
        restore_volume(compose, archive, "redis", "redis", "/data")
        run(compose + ["up", "-d", "--wait", "redis"], operation="Check restored Redis")
    for name in ("invoices", "support", "grafana"):
        if f"volumes/{name}.tar" not in names:
            continue
        service, path = (VOLUMES | OBS)[name]
        # Dedicated holders have no application process and share only the new recovery volumes.
        holder = "restore-" + name
        run(compose + ["create", "--no-build", holder], operation=f"Create private {service} recovery volume")
        restore_volume(compose, archive, name, holder, path)
    if "rabbitmq/definitions.json" in names:
        node = manifest["rabbit_node"]
        if node:
            if not re.fullmatch(r"rabbit@[a-zA-Z0-9-]{1,63}", node):
                raise BackupError("RabbitMQ node name requires a manual compatible restore")
            atomic(directory / "rabbit-node.json", {"services": {"rabbitmq": {"hostname": node.split("@", 1)[1],
                   "environment": {"RABBITMQ_NODENAME": node}, "command": ["rabbitmq-server"]}}})
            compose = restore_command(source, target, directory)
            run(compose + ["create", "--no-build", "rabbitmq"], operation="Create private RabbitMQ node")
            restore_volume(compose, archive, "rabbitmq-cold", "rabbitmq", "/var/lib/rabbitmq")
            run(compose + ["up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq"],
                operation="Start and verify the cold RabbitMQ restore without consumers")
        else:
            run(compose + ["up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq"],
                operation="Start isolated RabbitMQ for definitions")
            with archive.open("rabbitmq/definitions.json") as entry:
                pipe_entry(compose + ["exec", "-T", "rabbitmq", "sh", "-ec",
                                      'file=$(mktemp); trap \'rm -f "$file"\' EXIT; cat > "$file"; rabbitmqctl -q import_definitions "$file"'],
                           entry, "Restore RabbitMQ definitions")
    host = directory / "host-files"
    for name in names:
        if not name.startswith("host/") or name.endswith("/"):
            continue
        relative = PurePosixPath(name).relative_to("host")
        if ".." in relative.parts or relative.is_absolute() or any("\\" in part or ":" in part for part in relative.parts):
            raise BackupError("Unexpected archive path")
        path = host.joinpath(*relative.parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(name) as entry, path.open("xb") as output:
            shutil.copyfileobj(entry, output)


def migrate(source, args):
    service = args.identifier
    if service == "cart" or service not in APPS:
        raise BackupError("Select the logical name of a PostgreSQL-backed service")
    confirmation(args.confirm, f"MIGRATE {service} IN {source.project}")
    with source.quiet_apps(True, resume_on_error=False, resume_on_success=False):
        # A failed pre-migration backup prevents Alembic from running.
        source.backup("db", consistent=True)
        name = DATABASES[[part for part in APPS if part != "cart"].index(service)]
        config = json.loads(source.compose_run("config", "--format", "json",
                                             operation="Read migration bootstrap configuration", stdout=subprocess.PIPE))
        db = config["services"]["postgres-" + name]["environment"]
        environment = dict(os.environ)
        user, key = quote(db["POSTGRES_USER"], safe=""), quote(db["POSTGRES_PASSWORD"], safe="")
        environment["DATABASE_URL"] = f"postgresql+asyncpg://{user}:{key}@postgres-{name}:5432/{db['POSTGRES_DB']}"
        source.compose_run("run", "--rm", "--no-deps", "-e", "DATABASE_URL", "--entrypoint", "alembic",
                           service + "-service", "upgrade", "head", operation="Apply Alembic migration", env=environment)


