"""Build an encrypted cloud recovery snapshot from a scrubbed, isolated restore."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from backup import Backup, BackupError, DATABASES, ROOT, atomic, lock, run
from capture import HashWriter, PG_DUMP, archive_command
from recovery import pg, query, restore_command, snapshot

POLICY = "credential-free-v1"
CLOUD_TAG = "credential-free"
DISABLED = "disabled-restore-password-reset-required"
IMAGE = re.compile(r"host/frontend/public/product-images/([\w-]+\.(?:png|jpe?g|webp)|ATTRIBUTION\.txt)")
REDACT = {
    "users": f"""UPDATE users SET hashed_password='{DISABLED}', session_version=session_version+1;
        TRUNCATE auth_sessions, admin_mfa, password_resets, user_outbox_events;""",
    "products": """TRUNCATE review_outbox_events;
        UPDATE product_reviews SET title='Withheld from cloud backup',
            description='Withheld from cloud backup', response=NULL;""",
    "orders": """TRUNCATE order_outbox_events;
        UPDATE orders SET failure_reason=NULL;
        UPDATE order_status_events SET note='Withheld from cloud backup';
        UPDATE after_sales_cases SET decision_note=NULL, description=NULL, audit='[]';
        UPDATE invoices SET failure_reason=NULL;""",
    "payments": """TRUNCATE payment_outbox_events;
        UPDATE payment_attempts SET failure_reason=NULL;
        UPDATE payment_events SET note='Withheld from cloud backup';""",
    "delivery": """TRUNCATE delivery_outbox_events;
        UPDATE shipment_status_events SET note='Withheld from cloud backup';
        UPDATE admin_audit_logs SET details='{}';""",
    "notifications": """UPDATE notifications SET title='Restored notification', message='Withheld from cloud backup',
        data='{}', email_error=NULL, email_status=CASE WHEN email_status IN ('pending','sending') THEN 'disabled' ELSE email_status END;
        UPDATE email_deliveries SET payload='{}', error_details=NULL, next_attempt_at=NULL,
        lease_expires_at=NULL, status=CASE WHEN status IN ('pending','sending','retrying') THEN 'disabled' ELSE status END;""",
    "support": """TRUNCATE support_outbox_events, support_attachments;
        UPDATE support_tickets SET subject='Withheld from cloud backup', satisfaction_comment=NULL;
        UPDATE support_messages SET body='Withheld from cloud backup';
        UPDATE support_status_events SET note=NULL;
        UPDATE support_audit_logs SET details='{}';""",
}
AUTH_COLUMNS = {
    "admin_mfa.encrypted_secret", "admin_mfa.recovery_digests", "auth_sessions.refresh_digest",
    "password_resets.token_digest", "users.hashed_password",
}
COLUMNS = """SELECT table_name || '.' || column_name FROM information_schema.columns WHERE table_schema='public'
    AND column_name ~* '(password|token|secret|credential|signature|refresh_digest|recovery_digest|api_key|private_key|access_key)'"""
PATTERN_CHECK = r"""DO $$
DECLARE item record; found boolean;
BEGIN
  FOR item IN SELECT tablename FROM pg_tables WHERE schemaname='public' LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM public.%I AS r WHERE r::text ~* $1)', item.tablename)
      INTO found USING '-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[A-Z0-9]{16}|GOCSPX-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{35}|xkeysib-[a-z0-9_-]{12,}|rzp_(live|test)_[a-z0-9]{8,}|Bearer [A-Z0-9._/-]{24,}';
    IF found THEN RAISE EXCEPTION 'A known credential pattern remains in cloud staging'; END IF;
  END LOOP;
END $$"""


@contextmanager
def bundle(backup, identifier):
    with tempfile.TemporaryFile(dir=backup.data) as stream:
        backup.restic("dump", snapshot(backup, identifier), "/backup.zip",
                      operation="Read verified local archive", stdout=stream)
        stream.seek(0)
        with ZipFile(stream) as archive:
            yield archive


def clone_compose(backup, clone, original, work=None):
    if not re.fullmatch(r"shop-dr-cloud-source(?:-[a-z0-9]{1,12})?", clone):
        raise BackupError("Credential redaction requires a dedicated cloud source clone")
    directory = work or backup.data / "recovery" / clone
    result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    flag = run(["docker", "network", "inspect", "--format", "{{.Internal}}", clone + "_default"],
               operation="Validate isolated cloud source network", stdout=subprocess.PIPE).strip()
    if flag != b"true" or not result["success"] or result["snapshot"] != original or result["databases"] != 7:
        raise BackupError("The clone is not a verified isolated restore of the selected source snapshot")
    return restore_command(backup, clone, directory)


def sanitize(compose):
    for name in DATABASES:
        discovered = set(query(compose, name, COLUMNS))
        expected = AUTH_COLUMNS if name == "users" else set()
        if discovered != expected:
            raise BackupError(f"Credential-related schema changed in {name}; review the redaction policy")
        run(pg(compose, name, 'exec psql -Xq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'),
            operation=f"Redact credentials and operational payloads in isolated {name}",
            input=("BEGIN;\n" + REDACT[name] + "\n" + PATTERN_CHECK + ";\nCOMMIT;").encode())
    audit_users(compose)


def audit_users(compose):
    for table in ("auth_sessions", "admin_mfa", "password_resets"):
        if query(compose, "users", f"SELECT count(*) FROM {table}") != ["0"]:
            raise BackupError("An authentication table is not empty")
    if query(compose, "users", f"SELECT count(*) FROM users WHERE hashed_password <> '{DISABLED}'") != ["0"]:
        raise BackupError("A password verifier remains in the database")


def emit(backup, clone, original, files, marker, work=None):
    compose = clone_compose(backup, clone, original, work)
    audit_users(compose)
    with bundle(backup, original) as source:
        manifest = json.loads(source.read("manifest.json"))
    manifest.update(kind="full", coverage=list(DATABASES) + ["product-images"], rabbit_node=None,
                    credential_policy=POLICY, source_snapshot=original)
    writer = HashWriter(sys.stdout.buffer)
    with ZipFile(writer, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for name in DATABASES:
            service = "postgres-" + name
            version = query(compose, name, "SELECT version_num FROM alembic_version ORDER BY version_num")
            if version != manifest["revisions"][name]:
                raise BackupError(f"Unexpected schema revision in {name}")
            archive_command(archive, f"postgres/{name}.dump", pg(compose, name, PG_DUMP))
            roles = run(pg(compose, name, 'exec pg_dumpall --roles-only --no-role-passwords -U "$POSTGRES_USER"'),
                        operation=f"Read password-free {service} roles", stdout=subprocess.PIPE)
            if re.search(rb"\bPASSWORD\b|\bALTER ROLE.*\bSET\b", roles, re.IGNORECASE):
                raise BackupError(f"Credential material may exist in {service} roles")
            archive.writestr(f"postgres/{name}.roles.sql", roles)
        with bundle(backup, files) as file_archive:
            for item in file_archive.infolist():
                if IMAGE.fullmatch(item.filename):
                    with file_archive.open(item) as content, archive.open(item.filename, "w") as saved:
                        shutil.copyfileobj(content, saved)
        archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    atomic(marker, {"bytes": writer.size, "sha256": writer.digest.hexdigest()})


def audit(backup, identifier):
    with bundle(backup, identifier) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("credential_policy") != POLICY:
            raise BackupError("Cloud restore archive does not declare the credential exclusion policy")
        expected = {"manifest.json", *(f"postgres/{name}.{suffix}" for name in DATABASES
                                     for suffix in ("dump", "roles.sql"))}
        names = archive.namelist()
        if len(set(names)) != len(names) or not expected.issubset(names):
            raise BackupError("Cloud archive contains duplicates or is missing database files")
        if any(name not in expected and not IMAGE.fullmatch(name) for name in names):
            raise BackupError("Unexpected material in the filtered cloud archive")
        for name in DATABASES:
            if re.search(rb"\bPASSWORD\b", archive.read(f"postgres/{name}.roles.sql"), re.IGNORECASE):
                raise BackupError("Cloud archive contains a role password directive")
        return manifest


def stage(backup, args, *, work=None, destination=None):
    clone = clone_compose(backup, args.clone, args.snapshot, work)
    destination = destination or backup.data / "cloud-staging" / args.label
    destination.mkdir(parents=True, exist_ok=False)
    settings = destination / "settings.json"
    atomic(settings, {**backup.settings, "directory": str(destination)})
    staged = Backup(settings)
    try:
        sanitize(clone)
        staged.init()
        marker = staged.control / "capture.json"
        extra = ["--work", str(work)] if work else []
        output = staged.restic(
            "backup", "--json", "--tag", CLOUD_TAG, "--stdin-filename", "backup.zip",
            "--stdin-from-command", "--", sys.executable, str(Path(__file__).resolve()), "--config",
            str(backup.path), "_emit", args.snapshot, args.files, args.clone, str(marker), *extra,
            operation="Encrypt filtered cloud recovery archive", stdout=subprocess.PIPE,
        )
        records = [row for line in output.splitlines() if (row := json.loads(line)).get("snapshot_id")]
        if len(records) != 1:
            raise BackupError("Filtered capture did not create one snapshot")
        identifier = records[0]["snapshot_id"]
        proof = json.loads(marker.read_text(encoding="utf-8"))
        if staged.dump_hash(identifier) != (proof["sha256"], proof["bytes"]):
            raise BackupError("Filtered archive digest differs from the written stream")
        # A tag alone does not establish eligibility. Inspect the archive before and after verification.
        tags = "verified"
        if work:
            tags += ",scheduled-cloud,source-" + snapshot(backup, args.snapshot)
        staged.restic("tag", "--add", tags, identifier, operation="Mark sealed filtered cloud snapshot")
        records = staged.snapshot_list("--tag", CLOUD_TAG + ",verified")
        try:
            manifest = audit(staged, records[0]["short_id"])
        except (BackupError, KeyError, ValueError):
            staged.restic("tag", "--remove", "verified", records[0]["id"], operation="Quarantine invalid cloud snapshot")
            raise
        atomic(staged.control / "cloud-proof.json", {
            **proof, "snapshot": records[0]["short_id"], "policy": POLICY, "source": manifest["source_snapshot"],
            "source_captured": manifest["captured"],
        })
        print(f"Verified credential-filtered snapshot {records[0]['short_id']}: {proof['bytes']} bytes")
        print(f"Cloud staging configuration: {settings}")
        return staged
    finally:
        run(clone + ["stop", "-t", "5", *["postgres-" + name for name in DATABASES]],
            operation="Stop isolated credential-redaction databases", stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / ".local-backups/disaster-recovery/settings.json")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("stage", "_emit"):
        action = sub.add_parser(command)
        action.add_argument("snapshot")
        action.add_argument("files")
        action.add_argument("clone")
        action.add_argument("label" if command == "stage" else "marker")
        if command == "_emit":
            action.add_argument("--work", type=Path)
    examine = sub.add_parser("audit")
    examine.add_argument("snapshot")
    args = parser.parse_args()
    backup = Backup(args.config)
    if args.command == "_emit":
        emit(backup, args.clone, args.snapshot, args.files, Path(args.marker), args.work)
    elif args.command == "audit":
        manifest = audit(backup, args.snapshot)
        print(f"Filtered archive audit passed for {len(manifest['revisions'])} databases")
    else:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,35}", args.label):
            raise BackupError("Use a simple new cloud staging label")
        with lock(backup.control):
            stage(backup, args)


if __name__ == "__main__":
    try:
        main()
    except (BackupError, KeyError, ValueError, OSError) as error:
        print(str(error) if isinstance(error, BackupError) else "Cloud staging configuration or data validation failed",
              file=sys.stderr)
        sys.exit(1)
