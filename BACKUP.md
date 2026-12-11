# Backup operations

JebicksonShop uses Restic to encrypt, authenticate, compress and deduplicate
backups before they reach disk. The Windows worker uses Python with Docker
Desktop. The main repository is **.local-backups/disaster-recovery/repository**.
The password is under **.local-backups/backup-secrets**, outside that repository.
Git ignores both locations. The installer restricts the directories to the
current Windows user and SYSTEM.

## Coverage and consistency

| Snapshot | Coverage | Schedule |
| --- | --- | --- |
| Database | Users, products and inventory, orders, payments, delivery, notifications and support. Each custom PostgreSQL dump includes schema, data, ACLs and Alembic history. Its cluster role definitions are encrypted in the same snapshot. | Every six hours |
| Files | Redis RDB, RabbitMQ definitions, invoice and credit-note files, support attachments, local storefront media, HTTPS and deployment configuration, and Grafana's volume when present. | Daily |
| Full recovery point | Both sets with application writers paused, plus a cold copy of the RabbitMQ node volume. | Manual maintenance window |

Cart Service uses Redis. PostgreSQL transactions give each online database dump
an internally consistent view. Separate online databases can represent
different instants. Use a full recovery point before work that requires a
common business-data boundary, and stop any direct database writers outside
Compose. RabbitMQ definitions contain exchanges, queues, bindings and access
configuration. Recovering queued messages requires a cold broker snapshot with
the original node identity. The repository also preserves PostgreSQL outbox and
deduplication state. [RabbitMQ backup and restore](https://www.rabbitmq.com/docs/3.13/backup)

The catalog audit found 36 product image references, all pointing to six
existing files under `frontend/public/product-images`. The file backup
includes those images and their attribution file. The storefront already
normalizes its local product image URLs. For future external images, keep
licensed originals under that directory, keep the attribution with them, and
point the catalog at the local storefront copies. Verify their hashes and
rendering before changing a listing. Remote URL references alone cannot
recover external image bytes. The active HTTPS ingress is Caddy. Nginx
configuration under infrastructure/nginx is included if present.

## Install and run on Windows

Install Python 3.12 and download Restic from its official GitHub release.
Verify the published SHA-256 checksum. Keep the executable outside Git.
From the repository root, pass the actual executable paths.

```powershell
$Python = 'C:\Path\To\python.exe'
$Restic = 'C:\Path\To\restic.exe'
.\infrastructure\backup\Install-BackupSchedule.ps1 -Python $Python -Restic $Restic
& $Python infrastructure/backup/backup.py list
& $Python infrastructure/backup/backup.py backup db
& $Python infrastructure/backup/backup.py backup files
& $Python infrastructure/backup/backup.py check
& $Python infrastructure/backup/backup.py backup full
```

A full backup prompts for **PAUSE ecommerce-platform**. It restarts the
application services that were running before the backup. If interrupted
during maintenance, check Compose status and restart the affected services
after inspecting the backup and migration result.

The task **JebicksonShop Backup** checks for due work every five minutes and at
Windows sign-in. Docker Desktop must be running in the same user session.
When the laptop is asleep or offline, backups run after it is available.
There is a single worker lock and Task Scheduler ignores overlapping launches.
The seven source PostgreSQL containers must be running for a database capture.
File captures also require Redis and RabbitMQ. The worker preflights the source
containers and records missing services in the local receipt. If no verified
database capture is recent enough, the scheduled cloud job records
`source_unavailable` and does not copy an older recovery point to Drive.
The worker never starts a stopped application or database automatically.
The admin can request an online database backup at **/admin/backup**. The
request is queued and picked up by the worker. Recovery is available from the
local command line only.

```powershell
Get-ScheduledTask -TaskName 'JebicksonShop Backup'
Get-ScheduledTaskInfo -TaskName 'JebicksonShop Backup'
Start-ScheduledTask -TaskName 'JebicksonShop Backup'
```

A scheduler result of zero can mean that the poll had nothing due or the job
was in its retry window. Use **/admin/backup** to compare the recorded local
and off-site results. `CloudBackupFailed` alerts on a failed attempt and
`CloudBackupOverdue` alerts when the recovery point is more than one hour past
its due time. Both require the monitoring exporter and Prometheus to be running.

## Migration gate

Use the backup-aware migration entry point for the main environment. It takes
and verifies a consistent database snapshot before running Alembic with the
bootstrap database account. It never runs Alembic if the backup fails.

```powershell
& $Python infrastructure/backup/backup.py migrate order
```

The confirmation is **MIGRATE order IN ecommerce-platform**. The command
leaves application workers stopped. Verify the new revision before restarting
compatible images. Hardened Compose and the monitoring overlay run
`alembic current --check-heads` for each PostgreSQL-backed service at startup.
They refuse to start an application while a revision is pending. Use these
profiles for the existing main databases. Base Compose still bootstraps fresh
development databases. Running base Compose alone against main volumes or
invoking Alembic as a database owner bypasses the guard.

## Integrity, retention and monitoring

Each backup verifies a SHA-256 digest and byte count by streaming the
encrypted snapshot back out of Restic. New snapshots receive the verified tag
only after that comparison. The daily worker reads and authenticates repository
pack data. Retention preserves at least two verified snapshots per backup type
when available, all snapshots from the last two days, seven daily and four
weekly recovery points. A type with only one verified snapshot is left intact.
Automatic pruning affects only the dedicated Restic repository. It does not
delete historic backups in sibling directories or Docker volumes.

The repository has an 8 GiB admission limit and requires 1 GiB of free disk
space before starting a backup. A snapshot already in progress can cross that
threshold. Increase the budget only when the destination has enough free
space. The worker records timestamps, sizes, durations, failures and
verification results under control/state.json. The existing Docker metrics
collector exposes numeric backup metrics on its private listener. Grafana's
**Backup and recovery** dashboard and the existing Alertmanager receiver
track failures, age, low storage and failed verification. The storefront
does not serve files from the repository.

## Off-device copies

Off-device copies can be manual or run every six hours after explicit approval.
The dedicated `shopdrive` remote uses Rclone's
`drive.file` scope, which limits access to files Rclone creates or opens with
that permission. Google Drive storage is shared with Gmail and Google Photos.
Use the free account and check actual available quota before any transfer.
The backup tool defaults to a separate 2 GiB cap and requires headroom for
the encrypted transfer. [Google storage](https://support.google.com/googleone/answer/9004014)

Make an offline copy of both Restic passwords. Use a sealed paper copy or a
KeePassXC database on an existing removable drive. Store it separately from the
backup repositories, and keep the vault unlock details in a different safe
location. Record which password opens the local repository and which opens
Drive. Test that each opens its repository without printing it. Losing a
repository password makes its snapshots unrecoverable.

Keep the service configuration and credentials in an offline encrypted vault
or the full encrypted local backup. This includes service and database keys,
provider settings and any private TLS material needed for recovery. Store
Google account recovery factors separately from the vault and authorize Rclone
again on a replacement device. Keep the OAuth configuration, raw keys and
password files out of Drive, Git, recovery logs and screenshots. A repository
and its only offline credential copy on the same laptop cannot cover laptop loss.

From the repository root, authorize Rclone in the browser. Use the intended
Google account, choose **Allow** on its consent screen, and return to
PowerShell. The authorization script keeps the OAuth configuration and the
separate Restic password in the ACL-restricted backup secrets folder. The
quota read completes the authorization check without creating a repository.
Keep the OAuth configuration and passwords private. [Rclone Google Drive setup](https://rclone.org/drive/)

```powershell
pwsh -NoProfile -File infrastructure/backup/Initialize-DriveBackup.ps1 -Authenticate
& $Python infrastructure/backup/backup.py offsite-status
```

Prepare a credential-filtered cloud snapshot before approving a transfer.
Replace `DB_SNAPSHOT` and `FILE_SNAPSHOT` with verified local snapshot IDs and
use a fresh clone suffix and staging label for each preparation. The first
command restores all seven databases onto an internal Docker network. The
second redacts the clone, validates it and writes a separate encrypted
staging repository. It stops the clone and preserves the original backups.

```powershell
& $Python infrastructure/backup/backup.py restore DB_SNAPSHOT shop-dr-cloud-source-run1
& $Python infrastructure/backup/cloud.py stage DB_SNAPSHOT FILE_SNAPSHOT shop-dr-cloud-source-run1 drive-run1
$Staged = '.local-backups/disaster-recovery/cloud-staging/drive-run1/settings.json'
& $Python infrastructure/backup/backup.py --config $Staged copy 'rclone:shopdrive:jebicksonshop-encrypted'
```

Type **UPLOAD ENCRYPTED rclone:shopdrive:jebicksonshop-encrypted** only after
approving the named destination and confirming the account. The command
checks quota and the local staging repository, initializes an empty remote
repository, and verifies every remote pack after transfer. The configured
Drive destination refuses original snapshots.

### Scheduled cloud copies

Enable recurring transfers only after approving the named Drive folder and
managed retention. The existing Windows task polls every five minutes and
checks whether a new six-hour database recovery point is due. It uses the
latest verified database and file snapshots, prepares a fresh credential-filtered
copy in a temporary isolated project and rechecks the folder and repository
identity before uploading. A missed run can catch up when Docker and network
access return. A failed run retries no sooner than one hour later. The task
requires the Windows user session and Docker Desktop to be available.

```powershell
& $Python infrastructure/backup/backup.py cloud-enable
Start-ScheduledTask -TaskName 'JebicksonShop Backup'
Get-ScheduledTaskInfo -TaskName 'JebicksonShop Backup'
& $Python infrastructure/backup/backup.py offsite-list
# Stop future recurring uploads and leave remote snapshots intact.
& $Python infrastructure/backup/backup.py cloud-disable
```

The worker checks free Google storage and a separate 2 GiB repository cap
before sending data, including a conservative estimate and 128 MiB of headroom.
If either limit would be exceeded, it records a failure for the admin dashboard.
For managed copies, it keeps the two newest verified snapshots, all snapshots
from the past seven days and one per ISO week up to 28 days old. Snapshots
uploaded manually are excluded from scheduled expiration. Retention runs only
after remote integrity verification and keeps the current copy. Restic reclaims
unreferenced packs without repacking partially used packs. If space remains
insufficient, inspect the private repository and free quota before trying again.

The Windows worker lock prevents overlap with local backups and restores.
A destination lock serializes authorized writes to Drive from this machine.
Each scheduled snapshot carries its source database snapshot ID. A retry
verifies an existing copy before it considers another transfer. The admin
backup page displays the last verified copy and alerts on missed or failed runs.

To rehearse the staging and duplicate-copy checks entirely on local storage:

```powershell
& $Python infrastructure/backup/backup.py cloud-rehearse DB_SNAPSHOT FILE_SNAPSHOT
```

If the transfer saves a snapshot and a subsequent integrity read fails, use
the read-only verification command below. It checks all remote packs and
writes only a local verification receipt.

```powershell
& $Python infrastructure/backup/backup.py --config $Staged offsite-check
```

The approved one-time transfer saved snapshot `cf3aa1f7`. Restic verified
both remote packs. The encrypted repository used 480,661 bytes on Drive.
Drive reported that the authorized account owned the folder and that it
was unshared. All seven listed objects matched Restic's repository layout.

On 10 December 2026, the Windows scheduled task saved and verified its first
managed snapshot, `c518cc8f`. The repository used 960,611 bytes after the run.
The original manual snapshot remained outside managed retention. A separate
local rehearsal copied the same staged snapshot twice and verified that the
destination stored one snapshot. One scheduled run establishes that the task
can execute. Continued coverage depends on Docker, Windows and Drive access.

The cloud archive contains the seven redacted database dumps, role definitions
without passwords, and public product media. The exclusion policy removes
known structured authentication credentials, credential files, selected free
text and message payloads. It scans for common secret formats. It cannot
prove that every retained business field is free of arbitrary text a person
may have used as a credential. Customer data stays encrypted in Restic packs.
Runtime credentials and both Restic passwords stay outside the cloud archive.
Restic stores the repository key in a password-wrapped envelope required for
recovery. Keep the remote password separately and offline.

See [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md) for download and isolated
restore procedures.
[Restic repositories and Rclone](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html)
