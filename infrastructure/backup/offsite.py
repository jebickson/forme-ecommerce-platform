"""Explicit, quota-limited Restic transfers via a private Rclone configuration."""
import json
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from backup import Backup, BackupError, GIB, atomic, confirmation, disk_bytes, lock, run

DESTINATION = re.compile(r"rclone:([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+)")
IDENTIFIER = re.compile(r"[a-f0-9]{8,64}")
HEADROOM = 128 * 1024**2


class Offsite:
    def __init__(self, source):
        self.source = source
        self.destination = source.settings.get("offsite", "")
        match = DESTINATION.fullmatch(self.destination)
        if not match:
            raise BackupError("Configure a dedicated Rclone repository folder")
        self.folder = match[1]
        self.remote = self.folder.split(":")[0] + ":"
        self.password = Path(source.settings["offsite_password_file"]).resolve()
        self.config = Path(source.settings["rclone_config"]).resolve()
        self.program = Path(source.settings["rclone"]).resolve()
        if any(not file.is_file() or file.is_relative_to(source.data) for file in (self.password, self.config)):
            raise BackupError("Authorize the private Rclone remote and keep its configuration and key outside the repository")
        if self.password == source.key or not self.program.is_file():
            raise BackupError("A distinct off-device password file and an explicit Rclone executable are required")
        self.env = {**os.environ, "RCLONE_CONFIG": str(self.config), "RCLONE_ASK_PASSWORD": "false"}
        self.options = ["-o", "rclone.program=" + shlex.quote(self.program.as_posix())]

    def rclone(self, *args):
        return run([str(self.program), "--config", str(self.config), *args], operation="Read Rclone remote information",
                   stdout=subprocess.PIPE, env=self.env, timeout=60)

    def restic(self, *args, repo=None, password=None, operation, **kwargs):
        return run([self.source.settings["restic"], *self.options, "--password-file",
                    str(password or self.password), "-r", str(repo or self.destination), *args],
                   operation=operation, env=self.env, **kwargs)

    def capacity(self):
        quota = json.loads(self.rclone("about", self.remote, "--json"))
        if type(quota.get("free")) is not int or quota["free"] < 0:
            raise BackupError("The remote did not provide verifiable free storage")
        return quota["free"]

    def folder_size(self):
        # Rclone returns 3 for a missing directory or 4 for a missing file.
        try:
            result = subprocess.run([str(self.program), "--config", str(self.config), "size", self.folder,
                                     "--json", "--fast-list"], capture_output=True, env=self.env, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise BackupError("Cannot read off-device repository size") from error
        if result.returncode in (3, 4):
            return 0, 0
        if result.returncode:
            raise BackupError("Cannot read off-device repository size")
        size = json.loads(result.stdout)
        return size["count"], size["bytes"]

    def records(self):
        def read():
            return json.loads(self.restic("--no-lock", "snapshots", "--json", "--tag", "verified",
                                          operation="Read encrypted snapshot index", stdout=subprocess.PIPE))
        try:
            return read()
        except BackupError:
            print("The remote snapshot listing failed once. Retrying the read.", flush=True)
            time.sleep(5)
            return read()

    def writer_lock(self):
        label = hashlib.sha256(self.destination.encode()).hexdigest()[:16]
        directory = self.password.parent / ("remote-lock-" + label)
        directory.mkdir(exist_ok=True)
        return lock(directory)

    def status(self):
        free = self.capacity()
        count, used = self.folder_size()
        print(f"Off-device quota free: {free} bytes. Repository: {used} bytes.")
        if count:
            print(f"Verified off-device snapshots: {len(self.records())}.")
        else:
            print("The remote repository has not been initialized.")

    def copy(self, identifier, approve, *, source_tag=None):
        if identifier != self.destination:
            raise BackupError("The destination does not match the configured off-device repository")
        count, used = self.folder_size()
        free = self.capacity()
        limit = int(self.source.settings.get("offsite_limit_bytes", 2 * GIB))
        incoming = disk_bytes(self.source.repo)
        if used + incoming + HEADROOM > limit or incoming + HEADROOM > free:
            raise BackupError("The conservative upload estimate exceeds the configured limit or available quota")
        confirmation(approve, "UPLOAD ENCRYPTED " + self.destination)
        tags = "verified"
        if self.destination.startswith("rclone:shopdrive:"):
            from cloud import CLOUD_TAG, POLICY, audit
            tags += "," + CLOUD_TAG
            selected = self.source.snapshot_list("--tag", tags)
            if len(selected) != 1:
                raise BackupError("Stage exactly one credential-filtered snapshot before transferring to Drive")
            receipt_path = self.source.control / "cloud-proof.json"
            if not receipt_path.is_file():
                raise BackupError("The filtered cloud-staging receipt is missing")
            proof = json.loads(receipt_path.read_text(encoding="utf-8"))
            item = selected[0]
            if (proof.get("policy") != POLICY or proof.get("snapshot") != item["short_id"]
                    or self.source.dump_hash(item["id"]) != (proof.get("sha256"), proof.get("bytes"))):
                raise BackupError("The filtered snapshot differs from its verified staging receipt")
            audit(self.source, item["short_id"])
        if not self.source.snapshot_list("--tag", tags):
            raise BackupError("There are no verified local snapshots to copy")
        self.source.check()
        if count:
            records = self.records()
            if source_tag and any(source_tag in item["tags"] for item in records):
                return self.verify()
        elif source_tag:
            raise BackupError("Scheduled copies require an existing approved repository")
        else:
            self.restic("init", operation="Initialize the approved encrypted destination")
        self.restic("copy", "--tag", tags, "--from-repo", str(self.source.repo),
                    "--from-password-file", str(self.source.key), operation="Copy encrypted snapshots", timeout=7200)
        return self.verify()

    def verify(self):
        try:
            self.restic("--no-lock", "check", "--read-data", operation="Verify encrypted remote repository", timeout=7200)
        except BackupError:
            print("The remote read failed once. Retrying verification without uploading again.", flush=True)
            time.sleep(5)
            self.restic("--no-lock", "check", "--read-data", operation="Verify encrypted remote repository", timeout=7200)
        records = self.records()
        if not records:
            raise BackupError("The remote contains no verified snapshots")
        atomic(self.source.control / "offsite.json", {"verified_snapshots": len(records), "verified_at": time.time()})
        print(f"Verified encrypted off-device snapshots: {len(records)}.")
        return records

    def fetch(self, identifier, label):
        if not IDENTIFIER.fullmatch(identifier) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,35}", label):
            raise BackupError("Use a verified hexadecimal snapshot ID and a simple recovery label")
        matches = [item for item in self.records() if item["id"].startswith(identifier)]
        if len(matches) != 1:
            raise BackupError("The off-device snapshot ID is not uniquely verified")
        destination = self.source.data / "offsite-recovery" / label
        try:
            destination.mkdir(parents=True, exist_ok=False)
        except FileExistsError as error:
            raise BackupError("Select a new recovery label") from error
        config = destination / "settings.json"
        settings = {**self.source.settings, "directory": str(destination)}
        atomic(config, settings)
        target = Backup(config)
        target.init()
        self.restic("--no-lock", "copy", "--from-repo", self.destination, "--from-password-file",
                    str(self.password), matches[0]["id"], repo=target.repo, password=target.key,
                    operation="Download into a new encrypted staging repository", timeout=7200)
        target.check()
        copied = target.snapshot_list("--tag", "verified")
        if len(copied) != 1:
            raise BackupError("The download did not produce exactly one verified staging snapshot")
        print("Staged snapshot", copied[0]["short_id"], "configuration", config)
