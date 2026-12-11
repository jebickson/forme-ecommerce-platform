"""Six-hour, opt-in copies of verified credential-filtered recovery points."""
import configparser
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from backup import BackupError, HOUR, atomic, confirmation, run
from cloud import CLOUD_TAG, stage
from offsite import Offsite
from recovery import restore, restore_command, snapshot

DESTINATION = "rclone:shopdrive:jebicksonshop-encrypted"
INTERVAL = 6 * HOUR


class RecoveryPointUnavailable(BackupError):
    pass


def scheduled_candidates(records):
    return sorted((item for item in records if {"scheduled-cloud", "verified", CLOUD_TAG} <= set(item["tags"])),
                  key=lambda item: datetime.fromisoformat(item["time"]), reverse=True)


def expired_snapshots(records, now):
    """Retain the newest two, every point for seven days and one per week for four weeks."""
    weeks = set()
    expired = []
    for index, item in enumerate(scheduled_candidates(records)):
        captured = datetime.fromisoformat(item["time"])
        week = tuple(captured.astimezone(timezone.utc).isocalendar()[:2])
        age = now - captured
        if index < 2 or age <= timedelta(days=7) or (age <= timedelta(days=28) and week not in weeks):
            weeks.add(week)
        else:
            expired.append(item["id"])
    return expired


def drive_repository(remote):
    if remote.destination != DESTINATION or not remote.folder_size()[0]:
        raise BackupError("Enable scheduling only for the existing approved Drive repository")
    remote.capacity()  # Refresh Rclone's OAuth token before the read-only sharing check.
    settings = configparser.ConfigParser(interpolation=None)
    settings.read(str(remote.config), encoding="utf-8")
    token = json.loads(settings["shopdrive"]["token"])["access_token"]
    params = urlencode({"q": "'root' in parents and name = 'jebicksonshop-encrypted' and trashed = false",
                        "fields": "files(ownedByMe,shared,mimeType),nextPageToken"})
    request = Request("https://www.googleapis.com/drive/v3/files?" + params,
                      headers={"Authorization": "Bearer " + token})
    try:
        with urlopen(request, timeout=20) as response:
            matches = json.load(response)
    except OSError as error:
        raise BackupError("Could not verify Drive folder ownership and sharing") from error
    if matches.get("nextPageToken") or matches["files"] != [{"mimeType": "application/vnd.google-apps.folder",
                                                            "ownedByMe": True, "shared": False}]:
        raise BackupError("The approved Drive folder is no longer uniquely owned and unshared")
    return json.loads(remote.restic("--no-lock", "cat", "config", operation="Identify approved repository",
                                    stdout=subprocess.PIPE))["id"]


def configure(source, enable, approval=None):
    policy = source.control / "cloud-policy.json"
    if enable:
        confirmation(approval, f"ENABLE RECURRING ENCRYPTED BACKUPS TO {DESTINATION}")
        atomic(policy, {"repository": drive_repository(Offsite(source))})
        print("Six-hour encrypted Drive backups enabled for the local Windows backup task.")
    else:
        policy.unlink(missing_ok=True)
        print("Scheduled cloud backups disabled. Existing remote snapshots are preserved.")
    state = source.state()
    state["cloud"] = {**state.get("cloud", {}), "enabled": enable}
    source.save(state)


def stage_point(source, database, files, operation):
    with tempfile.TemporaryDirectory(prefix="cloud-job-", dir=source.data) as temporary:
        area = Path(temporary)
        target = "shop-dr-cloud-source-" + uuid4().hex[:12]
        work = area / "restore"
        args = SimpleNamespace(identifier=database, target=target, files=False,
                               confirm=f"RESTORE {database} INTO {target}")
        try:
            restore(source, args, work=work)
            staged = stage(source, SimpleNamespace(snapshot=database, files=files, clone=target),
                           work=work, destination=area / "staged")
            return operation(staged)
        finally:
            if (work / "fixture.env").exists():
                # This is a newly allocated, isolated project with tmpfs PostgreSQL data.
                run(restore_command(source, target, work) + ["down", "--timeout", "5"],
                    operation="Release temporary cloud staging project", stdout=subprocess.DEVNULL)


def rehearse(source, database, files):
    """Exercise the scheduled staging and encrypted copy using local storage only."""
    def verify(staged):
        from backup import Backup
        from cloud import audit
        directory = staged.data.with_name("rehearsal-receiver")
        directory.mkdir()
        settings = directory / "settings.json"
        atomic(settings, {**staged.settings, "directory": str(directory)})
        receiver = Backup(settings)
        receiver.init()
        for _ in range(2):
            receiver.restic("copy", "--from-repo", str(staged.repo), "--from-password-file", str(staged.key),
                            "--tag", "scheduled-cloud,verified,credential-free", operation="Rehearse encrypted copy")
        receiver.check()
        records = scheduled_candidates(receiver.snapshot_list())
        if len(records) != 1:
            raise BackupError("A retried scheduled copy did not preserve exactly one recovery point")
        manifest = audit(receiver, records[0]["id"])
        print(f"Scheduled-copy rehearsal verified one encrypted copy for {len(manifest['revisions'])} databases.")
    stage_point(source, database, files, verify)


def copy_due(source, status, approved_repository, remote):
    state = source.state()
    database = next((item for item in state["history"] if item["kind"] in ("db", "full") and item["verified"]), None)
    files = next((item for item in state["history"] if item["kind"] in ("files", "full") and item["verified"]), None)
    if not database or not files or time.time() - database["started"] >= INTERVAL:
        raise RecoveryPointUnavailable("A recent verified database backup and a verified file backup are required")
    identifier = "source-" + snapshot(source, database["snapshot"])
    if drive_repository(remote) != approved_repository:
        raise BackupError("Drive repository identity changed. Review and approve it again.")
    matches = [item for item in scheduled_candidates(remote.records()) if identifier in item["tags"]]
    if matches:
        # Interrupted post-copy verification is retried without staging or uploading again.
        records = remote.verify()
    else:
        def upload(staged):
            return Offsite(staged).copy(DESTINATION, "UPLOAD ENCRYPTED " + DESTINATION, source_tag=identifier)
        records = stage_point(source, database["snapshot"], files["snapshot"], upload)
    current = [item for item in scheduled_candidates(records) if identifier in item["tags"]]
    if len(current) != 1:
        raise BackupError("The scheduled recovery point was not uniquely verified on Drive")
    now = datetime.now(timezone.utc)
    remove = [item for item in expired_snapshots(records, now) if item != current[0]["id"]]
    if remove:
        remote.restic("forget", *remove, operation="Expire older managed cloud snapshots")
        remote.restic("prune", "--max-repack-size", "0", "--max-unused", "unlimited",
                      operation="Reclaim unreferenced cloud packs")
        remote.verify()
    status.update(last_verified=time.time(), next_due=database["started"] + INTERVAL,
                  snapshot=current[0]["short_id"], used_bytes=remote.folder_size()[1], free_bytes=remote.capacity())


def tick(source):
    policy = source.control / "cloud-policy.json"
    if not policy.is_file():
        return
    state = source.state()
    status = {**state.get("cloud", {}), "enabled": True}
    now = time.time()
    if status.get("running"):
        status.update(running=False, success=False, failure_code="interrupted")
        state["cloud"] = status
        source.save(state)
    if now < status.get("next_due", 0) or now - status.get("last_attempt", 0) < HOUR:
        return
    status.update(last_attempt=now, running=True)
    state["cloud"] = status
    source.save(state)
    try:
        remote = Offsite(source)
        with remote.writer_lock():
            copy_due(source, status, json.loads(policy.read_text(encoding="utf-8"))["repository"], remote)
        status.update(success=True)
        status.pop("failure_code", None)
    except (BackupError, OSError, KeyError, ValueError) as error:
        status.update(success=False, failure_code=(
            "source_unavailable" if isinstance(error, RecoveryPointUnavailable) else "offsite_failed"
        ))
        raise BackupError(str(error) if isinstance(error, BackupError) else "Cloud backup configuration or data validation failed") from error
    finally:
        status["running"] = False
        state = source.state()
        state["cloud"] = status
        source.save(state)
