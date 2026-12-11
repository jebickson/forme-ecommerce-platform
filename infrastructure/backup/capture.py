"""Stream a ZIP of logical dumps and persistent files into Restic without a plaintext staging archive."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zipfile import ZIP_DEFLATED, ZipFile

from backup import BackupError, DATABASES, ROOT, atomic, run

PG_DUMP = 'exec pg_dump --format=custom -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
PG_ROLES = 'exec pg_dumpall --roles-only -U "$POSTGRES_USER"'
PG_VERSION = '''exec psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c 'SELECT version_num FROM alembic_version ORDER BY version_num' '''
REDIS = '''
set -eu
file=$(mktemp)
trap 'rm -f "$file"' EXIT
if test -n "${REDIS_PASSWORD:-}"; then export REDISCLI_AUTH="$REDIS_PASSWORD"; else unset REDISCLI_AUTH; fi
redis-cli --rdb "$file" >/dev/null 2>&1
test -s "$file"
cat "$file"
'''
RABBIT = '''
set -eu
file=$(mktemp)
trap 'rm -f "$file"' EXIT
rabbitmqctl -q export_definitions "$file" >/dev/null
test -s "$file"
cat "$file"
'''
VOLUMES = {"invoices": ("order-service", "/var/lib/jebicksonshop/invoices"),
           "support": ("support-service", "/var/lib/jebicksonshop/support")}
OBS = {"grafana": ("grafana", "/var/lib/grafana")}
GRAFANA_TAR = '''
import os
from pathlib import Path
import sqlite3
import sys
import tarfile
import tempfile

root = Path("/var/lib/grafana")
database = root / "grafana.db"
skip = {"grafana.db", "grafana.db-shm", "grafana.db-wal", "grafana.db-journal"}
with tempfile.TemporaryDirectory() as directory, tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    for entry in root.iterdir():
        if entry.name not in skip:
            archive.add(entry, arcname=entry.name)
    if database.is_file():
        backup = Path(directory) / "grafana.db"
        with sqlite3.connect(database.as_uri() + "?mode=ro") as current, sqlite3.connect(backup) as copy:
            current.backup(copy)
        metadata = database.stat()
        os.chown(backup, metadata.st_uid, metadata.st_gid)
        os.chmod(backup, metadata.st_mode & 0o777)
        archive.add(backup, arcname="grafana.db")
'''


class HashWriter:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.size = 0

    def write(self, block):
        result = self.stream.write(block)
        self.digest.update(block)
        self.size += result
        return result

    def flush(self):
        self.stream.flush()


def archive_command(archive, name, args):
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as command:
            with archive.open(name, "w", force_zip64=True) as entry:
                shutil.copyfileobj(command.stdout, entry, length=1024 * 1024)
            if command.wait() != 0:
                raise BackupError("Could not capture " + name)
    except OSError as error:
        raise BackupError("Could not start capture for " + name) from error


def container_id(source, service, optional=False):
    # A supplied project can omit the monitoring profile. Compose labels still locate its container.
    command = ["docker", "ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={source.project}",
               "--filter", f"label=com.docker.compose.service={service}"]
    found = run(command, operation="Find source volume container", stdout=subprocess.PIPE).decode().split()
    if not found and optional:
        return None
    if len(found) != 1:
        raise BackupError(f"Expected one {service} volume container")
    return found[0]


def volume_archive(archive, name, container, path):
    image_command = (["python:3.12-slim", "python", "-c", GRAFANA_TAR] if name == "grafana" else
                     ["redis:7-alpine", "tar", "-cf", "-", "-C", path, "."])
    archive_command(archive, "volumes/" + name + ".tar", [
        "docker", "run", "--rm", "--pull", "never", "--network", "none",
        "--volumes-from", container + ":ro", *image_command,
    ])


def config_files(source):
    fixed = [ROOT / name for name in ("docker-compose.yml", "docker-compose.secure.yml",
                                      "docker-compose.monitoring.yml", "README.md", "BACKUP.md", "DISASTER_RECOVERY.md")]
    for name in source.settings.get("host_files", []):
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or path.is_relative_to(source.data) or path == source.key:
            raise BackupError("Host backup input escapes the configured project")
        fixed.append(path)
    directories = ["infrastructure/security", "infrastructure/performance", "infrastructure/observability",
                   "infrastructure/backup", "frontend/public", "infrastructure/nginx"]
    if source.project == "ecommerce-platform":
        directories.append(".local-backups/security-tools/caddy/pki")
    for relative in directories:
        folder = ROOT / relative
        if folder.exists():
            fixed.extend(path for path in folder.rglob("*") if path.is_file()
                         and not path.is_symlink() and "__pycache__" not in path.parts
                         and path.suffix != ".pyc")
    return sorted({path for path in fixed if path.is_file() and not path.is_symlink()})


def require_running_sources(source, kind):
    required = set()
    if kind in ("db", "full"):
        required.update("postgres-" + name for name in DATABASES)
    if kind in ("files", "full"):
        required.update(("redis", "rabbitmq"))
    running = source.compose_run("ps", "--status", "running", "--services",
                                 operation="Check running backup services",
                                 stdout=subprocess.PIPE, timeout=30).decode().split()
    missing = sorted(required.difference(running))
    if missing:
        raise BackupError("Backup source services are stopped: " + ", ".join(missing))


def capture_bundle(source, kind, marker):
    require_running_sources(source, kind)
    writer = HashWriter(sys.stdout.buffer)
    manifest = {"version": 1, "kind": kind, "project": source.project, "captured": time.time(),
                "coverage": [], "revisions": {}, "rabbit_node": None}
    with ZipFile(writer, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        if kind in ("db", "full"):
            for name in DATABASES:
                service = "postgres-" + name
                revision = run(source.exec(service, "sh", "-ec", PG_VERSION),
                               operation=f"Read {name} Alembic revision", stdout=subprocess.PIPE).decode().split()
                if not revision:
                    raise BackupError("No Alembic revision for " + name)
                manifest["revisions"][name] = revision
                archive_command(archive, f"postgres/{name}.dump", source.exec(service, "sh", "-ec", PG_DUMP))
                archive_command(archive, f"postgres/{name}.roles.sql", source.exec(service, "sh", "-ec", PG_ROLES))
                manifest["coverage"].append(name)
        if kind in ("files", "full"):
            archive_command(archive, "redis/dump.rdb", source.exec("redis", "sh", "-ec", REDIS))
            archive_command(archive, "rabbitmq/definitions.json", source.exec("rabbitmq", "sh", "-ec", RABBIT))
            for name, (service, path) in (VOLUMES | OBS).items():
                container = container_id(source, service, optional=name in OBS)
                if container:
                    volume_archive(archive, name, container, path)
                    manifest["coverage"].append(name)
            manifest["coverage"].extend(["redis", "rabbitmq-definitions", "configuration"])
            for path in config_files(source):
                archive.write(path, arcname="host/" + path.relative_to(ROOT).as_posix())
            if kind == "full":
                node = run(source.exec("rabbitmq", "sh", "-ec",
                                       'rabbitmqctl -q eval "node()."'),
                           operation="Find RabbitMQ node name", stdout=subprocess.PIPE).decode().strip().strip("'")
                if not node or "@" not in node:
                    raise BackupError("Could not determine RabbitMQ node identity")
                manifest["rabbit_node"] = node
                container = container_id(source, "rabbitmq")
                try:
                    source.compose_run("stop", "-t", "45", "rabbitmq", operation="Stop RabbitMQ for cold snapshot",
                                       stdout=subprocess.DEVNULL)
                    volume_archive(archive, "rabbitmq-cold", container, "/var/lib/rabbitmq")
                finally:
                    source.compose_run("start", "rabbitmq", operation="Restart RabbitMQ", stdout=subprocess.DEVNULL)
                manifest["coverage"].append("rabbitmq-cold")
        archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    atomic(marker, {"coverage": manifest["coverage"], "bytes": writer.size, "sha256": writer.digest.hexdigest()})
