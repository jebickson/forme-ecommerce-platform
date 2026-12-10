# Disaster recovery

Use an intact encrypted snapshot and its separately held password. Record the
incident time, source project, snapshot timestamp, last known application
versions and the most recent confirmed payments before proceeding. For
corruption, accidental deletion or failed migrations, pause affected writes
and preserve the original database and volumes for investigation.

## Restore and verify in isolation

From the repository root on Windows with Docker Desktop running:

```powershell
& $Python infrastructure/backup/backup.py check
& $Python infrastructure/backup/backup.py list
& $Python infrastructure/backup/backup.py restore SNAPSHOT shop-dr-incident
& $Python infrastructure/backup/backup.py restore FULL_SNAPSHOT shop-dr-files --files
```

Use a fresh **shop-dr-** project name each time. Confirm the exact snapshot
and project when prompted. The restore refuses the source project, a project
with existing containers or volumes, and a target database with application
tables. It opens no database or broker host ports and uses an internal
network. It restores the seven PostgreSQL databases with pg_restore
transactions, validates Alembic revisions and checks cross-service reference
counts. The restore leaves all application workers stopped. A full restoration
can also recover Redis, RabbitMQ, invoice and support files, and the Grafana
volume. Recovered host files are written only to the ACL-restricted recovery
folder. This folder may contain decrypted credentials and must stay private.

The worker records restore duration and snapshot age in
**.local-backups/disaster-recovery/recovery/PROJECT/result.json**.
Snapshot age at the start of a drill is a measured recovery-point lag.
The infrastructure restore duration excludes incident detection, business
reconciliation, user acceptance and production cutover. The targets are a
six-hour recovery point and one-hour service recovery. Verify both in drills
under representative data sizes and an actual availability window.

For a previously approved Google Drive copy, list the verified remote
snapshots, then fetch one into a new encrypted local staging repository. The
fetch verifies the downloaded repository and prints its generated settings
path and local snapshot ID. Use those values to restore into a fresh isolated
project. Keep a working Drive authorization and the separate remote Restic
password available for device-loss recovery. If the original local repository
and configuration were lost, reconstruct the local configuration with a new
local key and the recovered remote credentials before fetching.

```powershell
& $Python infrastructure/backup/backup.py offsite-list
& $Python infrastructure/backup/backup.py offsite-fetch REMOTE_SNAPSHOT post-device-loss
& $Python infrastructure/backup/cloud.py --config STAGED_SETTINGS audit STAGED_SNAPSHOT
& $Python infrastructure/backup/backup.py --config STAGED_SETTINGS restore STAGED_SNAPSHOT shop-dr-offsite --files
```

In a cloud-only recovery, provision fresh database, broker, application and
provider credentials. Recreate TLS configuration with fresh keys and enroll
administrators in MFA again. Restored login accounts require password resets
and new sessions. Retrieve private attachment and invoice binaries and full
message history from the separate local encrypted backup when available.
Redis, broker queues and the Grafana volume also require the local copy.
Keep all provider workers disabled during verification and reconcile external
records before enabling a production cutover.

## Recover private files, caches and queues

Select a verified **full local** snapshot captured with application writers
quiesced. Restore it with `--files` using a fresh project. Standalone file
snapshots cover Redis RDB files and online broker definitions. A full snapshot
with a cold RabbitMQ capture is required to recover durable queued messages.
Keep the source and recovered brokers on separate networks. Use a compatible
RabbitMQ image and the recorded node name. Inspect exchanges, queue depths,
dead letters and durable message IDs with consumers disabled.

For example, in an isolated full restore, reuse the generated Compose
configuration and broker override when it exists:

```powershell
$Project = 'shop-dr-files'
$Recovery = ".local-backups/disaster-recovery/recovery/$Project"
$Compose = @('compose', '-p', $Project, '--env-file', "$Recovery/fixture.env", '-f', 'docker-compose.yml', '-f', 'infrastructure/backup/restore.compose.yml')
if (Test-Path "$Recovery/rabbit-node.json") { $Compose += @('-f', "$Recovery/rabbit-node.json") }
docker @Compose exec -T redis redis-cli PING
docker @Compose exec -T rabbitmq rabbitmqctl -q list_queues name durable messages
```

Check Redis loads its RDB and inspect expected keys without printing values.
Reissue authentication sessions where required and treat expired cart or
cache entries as expected. Match the restored invoice and support database
references to their files. Use authorized application endpoints to verify
download permissions and file contents before reintroducing traffic. Keep the
private files on access-controlled Docker volumes and use the same file owner
and permissions as the service containers.

Preserve application outbox records and deduplication keys. Before replaying
any event compare it with the newest retained order, payment, refund and
notification states and reconcile provider references in read-only mode.
Re-enable consumers in a controlled order after verifying their queues and
idempotency. Hold email and payment side effects until an authorized cutover.

## Isolated application probe

Run against a verified database snapshot with an account that has linked
order, payment, shipment, notification and support records. The probe sets
a temporary password for one restored account in the disposable project,
checks real User Service login and session validation, then checks restored
data through the service routes. It uses an internal network, publishes no
ports and disables application startup workers and providers. Redis runs as
an isolated empty instance for the probe. To separately verify restored Redis
state, use a full snapshot with `--files` and the checks above.

```powershell
& $Python infrastructure/backup/application_drill.py DB_SNAPSHOT shop-dr-app-rehearsal
```

The application result is recorded in the private recovery folder as
`application-drill.json`. The database and application timing excludes user
acceptance, storefront browser testing, provider reconciliation and cutover.

## Local drill results

| Drill | Snapshot | Snapshot age when restore started | Restore to verified infrastructure |
| --- | --- | ---: | ---: |
| Main PostgreSQL copy into a new internal-only project | `783c47aa` | 103.140 s | 65.669 s |
| Synthetic PostgreSQL, Redis, application files and cold RabbitMQ | `e55fd476` | 115.479 s | 120.852 s |
| Synthetic Redis key and non-empty invoice and support files | Files-only drill | 14.196 s | 49.939 s |
| Encrypted Google Drive download and isolated database and product-media restore | `cf3aa1f7` | 3 h 43 min 28 s | 76.139 s |
| Isolated application drill using all seven restored PostgreSQL databases | `783c47aa` | 4 h 3 min 38 s | 136.359 s including the application checks |

Both drills recovered all seven PostgreSQL databases. The main database copy
passed the customer, order, product, payment, shipment and support reference
checks. The synthetic cold broker returned both durable fixture messages in
their original order. The separate file drill matched the Redis value and
both persisted files byte for byte. The restored synthetic credentials passed
the User Service authentication check, and the application images accepted
all seven restored Alembic heads.
The synthetic database report flagged two orders whose accounts were absent.
The restore preserved those records for reconciliation. A deliberately
damaged disposable repository failed the Restic integrity check. The main
and synthetic repositories passed their integrity checks.

The drill timings are below the infrastructure targets for these snapshots.
Production cutover timing and the ability to sustain a six-hour RPO across
laptop sleep, outages or device loss remain to be measured.

The Drive download and integrity check took 27.836 seconds. The isolated
restore took 48.303 seconds. Including the extended record, file and
credential checks, the two phases took 85.305 seconds. The recovery point
age uses the original database capture time. All seven database record
counts matched the source, the cross-service relationship checks passed,
and the restore recovered six public product images. The database roles
had no stored passwords. The drill ran on an internal Docker network with
application workers off. Account recovery and production cutover time are
outside this measurement.

The application drill verified login and session validation and then read the
restored catalog, cart, order history and details, payment history, shipments,
in-app notifications and support tickets through the eight services. It also
checked anonymous access restrictions and that a customer was denied access
to the support admin endpoint. The drill used a fresh isolated Redis instance
and made no payment or email calls. It did not exercise browser flows, private
file downloads, provider integrations or a live production cutover.

## Choose the recovery action

| Incident | Procedure |
| --- | --- |
| Accidental deletion or corruption | Restore the last good snapshot to a fresh project. Review missing or changed records and reconcile approved data changes. Preserve the affected database. |
| Failed migration | Use the verified pre-migration snapshot. Restore into new databases. Confirm revision and compatibility with the previous image digests before any cutover. |
| Application deployment failure | If the schema remains compatible, roll back application images to their prior digests and keep the existing databases. Use a restored copy when the schema has changed incompatibly. |
| Docker volume loss | Restore to new volume names. Recover databases and file volumes from the same full point when available. Verify file permissions, support attachment access and invoice downloads before cutover. |
| Redis failure | Restore the RDB into an empty Redis volume. Compare cart contents and expiration policy. Review restored auth rate-limit and session keys before exposing traffic. Rotate sessions when credentials may be compromised. |
| RabbitMQ failure | Restore a cold backup with the same RabbitMQ version and node name. Keep consumers disconnected and inspect definitions, queue counts and dead letters. A definitions-only restore cannot recreate queued messages. |
| Complete device loss | Obtain an offline or approved off-device Restic copy and its password. Install Docker, Python, Caddy and Restic. Recover Compose and security files in isolation, load the matching image versions and restore into new volumes before reconnecting the storefront. |

## Reconcile payments, inventory and messages before cutover

1. Compare restored order owners and references with payments, shipments and
   support tickets. Check inventory reservations and stock movements against
   orders at the recovery point. A warning about a deleted historical
   product can be legitimate. Investigate mismatches individually.
2. Compare payment captures, refund references and totals against the provider
   ledger in read-only mode. Record discrepancies and missing post-snapshot
   transactions. Do not retry gateway mutations to repair a data mismatch.
   Recovery tests use the test fixture. Keep real Razorpay credentials out of
   the isolated project.
3. Cross-check broker messages with provider webhook receipts, database
   outboxes and processed-event records. Keep the original event IDs,
   payment references and idempotency keys. Reconcile confirmed external
   side effects that occurred after the database snapshot before replaying
   anything. The saved deduplication table cannot contain events newer than
   its snapshot. Preserve the cold broker for evidence while reviewing any
   older database boundary or mixed-time backup.
4. Review unsent and delivered notification records before enabling a consumer.
   Leave Brevo and Resend disabled during recovery validation. If a synthetic
   workflow requires email, route it to isolated Mailpit. Enable existing
   production providers only after approving the reconciled cutover.

## Main environment cutover

The recovery command intentionally restores into a separate project. After
checking cross-service records, actual payments, queue state and application
health, take a new snapshot of the current source. Record rollback image
digests, database endpoint mappings and TLS configuration. In a maintenance
window, explicitly approve switching the affected service configuration to
the verified recovered database or volumes. Preserve the old data and
configuration until the cutover is accepted. If checks fail, stop the affected
writers and switch back only when the previous schema and external side
effects are compatible. This procedure avoids an in-place destructive restore.

## Troubleshooting

- A password error requires the password file for that repository. Keep the
  encrypted backup and locate the offline credential copy.
- A failed checksum, corrupt pack or database restore is a stop condition.
  Inspect a different verified snapshot. Preserve the damaged backup and
  diagnose the storage device.
- If the broker cannot start, check the recovered node name, image version,
  cookie permissions and the RabbitMQ metadata. Preserve the original volume.
- If applications fail migration checks, compare the saved Alembic heads with
  the exact application images. Run candidate migrations on a separate copy.
- If a task missed a backup, check Docker Desktop access, Task Scheduler's
  interactive user, free disk space and **/admin/backup**.
