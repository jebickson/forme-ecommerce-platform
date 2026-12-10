"""Encrypted backup orchestration for the local Compose project."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
DATABASES = ("users", "products", "orders", "payments", "delivery", "notifications", "support")
APPS = ("user", "product", "cart", "order", "payment", "delivery", "notification", "support")
WINDOWS = os.name == "nt"
HOUR = 3600
GIB = 1024 ** 3


class BackupError(RuntimeError):
    pass


def run(args, *, operation, timeout=1800, **kwargs):
    try:
        result = subprocess.run(args, stderr=subprocess.DEVNULL, timeout=timeout, check=False, **kwargs)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError(f"{operation}: unavailable or timed out") from error
    if result.returncode:
        raise BackupError(f"{operation}: exit {result.returncode}")
    return result.stdout


def atomic(path, data):
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for attempt in range(12):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 11:
                raise
            time.sleep(0.05)


@contextlib.contextmanager
def lock(directory):
    with (directory / "worker.lock").open("a+b") as handle:
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if WINDOWS:
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise BackupError("A backup or recovery job is already running") from error
        yield


def disk_bytes(path):
    return sum(candidate.stat().st_size for candidate in path.rglob("*") if candidate.is_file())


class Backup:
    def __init__(self, path):
        self.path = path.resolve()
        self.settings = json.loads(self.path.read_text(encoding="utf-8-sig"))
        self.project = self.settings["project"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", self.project):
            raise BackupError("Invalid source Compose project")
        self.data = Path(self.settings["directory"]).resolve()
        self.control = self.data / "control"
        self.control.mkdir(parents=True, exist_ok=True)
        self.repo = self.data / "repository"
        self.key = Path(self.settings["password_file"]).resolve()
        if self.key.is_relative_to(self.data):
            raise BackupError("Keep the key outside the backup data directory")
        self.limit = int(self.settings.get("limit_bytes", 8 * GIB))
        self.reserve = int(self.settings.get("min_free_bytes", GIB))
        self.compose = ["docker", "compose", "-p", self.project]
        for file in self.settings["env_files"]:
            self.compose += ["--env-file", file]
        for file in self.settings["compose_files"]:
            self.compose += ["-f", file]

    def restic(self, *args, operation="Restic", **kwargs):
        cmd = [self.settings["restic"], "-r", str(self.repo), "--password-file", str(self.key)]
        return run(cmd + list(args), operation=operation, **kwargs)

    def compose_run(self, *args, **kwargs):
        return run(self.compose + list(args), **kwargs)

    def exec(self, service, *args):
        return self.compose + ["exec", "-T", service, *args]

    def snapshot_list(self, *args):
        return json.loads(self.restic("snapshots", "--json", *args, stdout=subprocess.PIPE))

    def init(self):
        if not self.key.exists():
            raise BackupError("Provision the repository password separately before initialization")
        if not (self.repo / "config").is_file():
            self.restic("init", operation="Initialize encrypted repository")
        self.save(self.state())

    def state(self):
        path = self.control / "state.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return {"history": [], "recovery": None, "integrity": None, "failures": 0}

    def save(self, state):
        state.update(last_checked=time.time(), used_bytes=disk_bytes(self.repo), limit_bytes=self.limit,
                     free_bytes=shutil.disk_usage(self.data).free, min_free_bytes=self.reserve)
        for kind, interval in (("db", 6 * HOUR), ("files", 24 * HOUR)):
            latest = next((item["started"] for item in state["history"]
                           if item["success"] and item["kind"] in (kind, "full")), None)
            state["last_" + kind] = latest
            state["next_" + kind] = latest + interval if latest else state["last_checked"]
        atomic(self.control / "state.json", state)

    def dump_hash(self, snapshot):
        digest = hashlib.sha256()
        size = 0
        cmd = [self.settings["restic"], "-r", str(self.repo), "--password-file", str(self.key),
               "dump", snapshot, "/backup.zip"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as stream:
            for block in iter(lambda: stream.stdout.read(1024 * 1024), b""):
                digest.update(block)
                size += len(block)
            if stream.wait() != 0:
                raise BackupError("Encrypted snapshot could not be read")
        return digest.hexdigest(), size

    def backup(self, kind, consistent=False):
        started = time.time()
        state = self.state()
        item = {"kind": kind, "started": started, "success": False, "verified": False, "bytes": 0,
                "coverage": [], "consistent": consistent}
        marker = self.control / f"capture-{uuid.uuid4().hex}.json"
        tag = marker.stem
        try:
            if disk_bytes(self.repo) >= self.limit or shutil.disk_usage(self.data).free < self.reserve:
                raise BackupError("Backup storage limit reached")
            state["running"] = kind
            self.save(state)
            with self.quiet_apps(consistent):
                output = self.restic(
                    "backup", "--json", "--tag", kind, "--tag", tag, "--stdin-filename", "backup.zip",
                    "--stdin-from-command", "--", sys.executable, str(Path(__file__).resolve()),
                    "--config", str(self.path), "_capture", kind, str(marker),
                    operation="Capture and encrypt", stdout=subprocess.PIPE,
                )
            snapshots = [row for line in output.splitlines() if (row := json.loads(line)).get("snapshot_id")]
            if len(snapshots) != 1:
                raise BackupError("Restic did not return a snapshot")
            capture = json.loads(marker.read_text(encoding="utf-8"))
            if tuple(self.dump_hash(snapshots[0]["snapshot_id"])) != (capture["sha256"], capture["bytes"]):
                raise BackupError("Backup checksum verification failed")
            self.restic("tag", "--add", "verified", snapshots[0]["snapshot_id"], operation="Mark verified snapshot")
            verified = self.snapshot_list("--tag", tag + ",verified")
            if len(verified) != 1:
                raise BackupError("Could not locate the verified snapshot")
            item.update(success=True, verified=True, snapshot=verified[0]["short_id"],
                        bytes=capture["bytes"], coverage=capture["coverage"])
        except (BackupError, OSError, ValueError) as error:
            reason = json.loads(marker.read_text(encoding="utf-8")).get("error") if marker.exists() else None
            item["error"] = reason or (str(error) if isinstance(error, BackupError) else "Local backup I/O or metadata error")
            state["failures"] += 1
            raise BackupError(item["error"]) from error
        finally:
            marker.unlink(missing_ok=True)
            item["duration_seconds"] = round(time.time() - started, 3)
            state.update(running=None, history=[item, *state["history"]][:60])
            self.save(state)

    @contextlib.contextmanager
    def quiet_apps(self, enabled, *, resume_on_error=True, resume_on_success=True):
        if not enabled:
            yield
            return
        output = self.compose_run("ps", "--status", "running", "--services",
                                  operation="Detect running application services", stdout=subprocess.PIPE)
        active = [name for name in output.decode().split() if name.removesuffix("-service") in APPS
                  and name.endswith("-service")]
        complete = False
        try:
            if active:
                self.compose_run("stop", "-t", "30", *active, operation="Quiesce application services")
            yield
            complete = True
        finally:
            if active and (resume_on_success if complete else resume_on_error):
                self.compose_run("start", *active, operation="Restart previously running services")

    def check(self):
        state = self.state()
        try:
            self.restic("check", "--read-data", operation="Read and authenticate repository")
            state["integrity"] = {"time": time.time(), "success": True}
        except BackupError:
            state["integrity"] = {"time": time.time(), "success": False}
            raise
        finally:
            self.save(state)

    def retention(self):
        for kind in ("db", "files", "full"):
            if len(self.snapshot_list("--tag", kind + ",verified")) < 2:
                continue
            self.restic("forget", "--tag", kind + ",verified", "--group-by", "paths",
                        "--keep-last", "2", "--keep-within", "2d", "--keep-daily", "7", "--keep-weekly", "4",
                        operation="Retain verified snapshots")
        self.restic("prune", operation="Prune unreferenced encrypted data")

    def tick(self):
        state = self.state()
        self.save(state)
        request = self.control / "request.json"
        if request.is_file():
            # Move before execution so a failed manual request does not retry every poll.
            claim = self.control / "claimed.json"
            request.replace(claim)
        else:
            claim = None
        try:
            for kind in ("db", "files"):
                if time.time() >= state[f"next_{kind}"] or (kind == "db" and claim is not None):
                    latest = next((item for item in state["history"] if item["kind"] == kind), None)
                    if claim is None and latest and not latest["success"] and time.time() - latest["started"] < HOUR:
                        continue
                    try:
                        self.backup(kind)
                        if kind == "files":
                            self.check()
                            self.retention()
                    except BackupError as error:
                        print(error, file=sys.stderr, flush=True)
                        state["tick_failed"] = True
            from scheduled_cloud import tick as cloud_tick
            cloud_tick(self)
            if state.get("tick_failed"):
                raise BackupError("One or more scheduled operations failed")
        finally:
            if claim is not None:
                claim.unlink(missing_ok=True)


def confirmation(value, expected):
    if (value if value is not None else input(f"Type {expected} to proceed: ")) != expected:
        raise BackupError("Confirmation did not match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        default=ROOT / ".local-backups" / "disaster-recovery" / "settings.json")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "tick", "check", "retention", "list", "offsite-status", "offsite-list", "offsite-check", "cloud-disable"):
        commands.add_parser(name)
    commands.add_parser("cloud-enable").add_argument("--confirm")
    rehearsal = commands.add_parser("cloud-rehearse")
    rehearsal.add_argument("database")
    rehearsal.add_argument("files")
    fetch = commands.add_parser("offsite-fetch")
    fetch.add_argument("identifier")
    fetch.add_argument("label")
    back = commands.add_parser("backup")
    back.add_argument("kind", choices=("db", "files", "full"))
    back.add_argument("--consistent", action="store_true")
    back.add_argument("--confirm")
    capture = commands.add_parser("_capture")
    capture.add_argument("kind", choices=("db", "files", "full"))
    capture.add_argument("marker", type=Path)
    for name in ("restore", "migrate", "copy"):
        command = commands.add_parser(name)
        command.add_argument("identifier")
        if name == "restore":
            command.add_argument("target")
            command.add_argument("--files", action="store_true")
        command.add_argument("--confirm")
    options = parser.parse_args()
    backup = Backup(options.config)
    if options.command == "_capture":
        from capture import capture_bundle
        try:
            capture_bundle(backup, options.kind, options.marker)
        except (BackupError, OSError, ValueError) as error:
            atomic(options.marker, {"error": str(error) if isinstance(error, BackupError) else "Capture I/O or metadata error"})
            raise
        return
    with lock(backup.control):
        if options.command == "backup":
            consistent = options.consistent or options.kind == "full"
            if consistent:
                confirmation(options.confirm, "PAUSE " + backup.project)
            backup.backup(options.kind, consistent)
        elif options.command == "list":
            for item in backup.snapshot_list("--tag", "verified"):
                print(item["short_id"], item["time"], ",".join(item["tags"]))
        elif options.command in ("restore", "migrate"):
            from recovery import restore, migrate
            (restore if options.command == "restore" else migrate)(backup, options)
        elif options.command in ("cloud-enable", "cloud-disable", "cloud-rehearse"):
            from scheduled_cloud import configure, rehearse
            if options.command == "cloud-rehearse":
                rehearse(backup, options.database, options.files)
            else:
                configure(backup, options.command == "cloud-enable", getattr(options, "confirm", None))
        elif options.command in ("copy", "offsite-status", "offsite-list", "offsite-fetch", "offsite-check"):
            from offsite import Offsite
            remote = Offsite(backup)
            if options.command == "copy":
                with remote.writer_lock():
                    remote.copy(options.identifier, options.confirm)
            elif options.command == "offsite-status":
                remote.status()
            elif options.command == "offsite-check":
                remote.verify()
            elif options.command == "offsite-list":
                for item in remote.records():
                    print(item["short_id"], item["time"])
            else:
                remote.fetch(options.identifier, options.label)
        else:
            getattr(backup, options.command)()
    print("Backup operation completed", flush=True)


if __name__ == "__main__":
    sys.modules.setdefault("backup", sys.modules[__name__])
    try:
        main()
    except (BackupError, OSError, ValueError, KeyError) as exc:
        print(str(exc) if isinstance(exc, BackupError) else "Backup configuration or local I/O failed", file=sys.stderr)
        sys.exit(1)
