# JebicksonShop production readiness

**Audit dates** 10–11 December 2026  
**Local demo** Backend smoke passed on 10 December. Full storefront demo sign-off is pending.  
**Public production** **NO-GO.**

## Remote verification

The manual **Platform CI / full-stack** mode is configured in the local
workflow files. It reuses nine candidate images for runner-local tests and
Trivy, verifies all seven Alembic heads, and publishes sanitized backend,
browser, migration, Locust and security summaries. The light push and PR
checks cannot satisfy the release gate. No workflow has been pushed or
dispatched for this change. Unresolved vulnerabilities, hosted full-stack
execution, native ARM64 runtime verification, sustained encrypted backup
success, Brevo sender authentication and target deployment checks remain
open. Shared-runner smoke results do not establish production capacity.
[Remote verification instructions](CICD.md)

## Main local release verification

### Docker hardening follow-up

The Docker VM log confirms a daemon restart at 01:50 UTC. Dependencies with no restart policy stayed down. The trigger for the daemon restart remains unresolved. Hardened Compose now declares persistent-infrastructure restart policies and a separate lightweight profile validates at 3,344 MiB combined limits. The profile has not been started on this host.

The rebuilt Cart candidate passed 13 isolated Redis-backed tests and contains patched Debian OpenSSL, glibc and zstd packages. Its image grew approximately 2.1%. Its offline Trivy rescan reduced high findings from 57 to 47 and reported zero critical findings. RAM blocked the full rebuild, full scan set and main restart. Both the surviving findings and unverified images remain release blockers. Cloud guard and backup unit suites passed. The existing Drive backup policy is still enabled and its last verified snapshot remains `f57cd44d`. [Docker optimization report](DOCKER_OPTIMIZATION.md)

- Rebuilt the eight main backend images sequentially from the current workspace. The hardened Compose model validated without displaying any resolved environment values.
- Observed 7,480 MiB host RAM, 8 CPUs and 3,566 MiB allocated to Docker. Available Windows RAM was 854 MiB at the first check and reached 2,068 MiB after the user freed memory. No existing development or test process was identified for termination. All seven database containers were started sequentially and passed health checks. Redis, RabbitMQ and Mailpit also passed.
- The backup-aware Order migration created and verified encrypted local snapshot `125aa896` with coverage of all seven databases. The backup receipt recorded 98,833 bytes before Restic deduplication and 12.735 seconds. The main Order database now reports `b2c3d4e5f607`. The six other installed revisions matched the source heads in the table below.
- Root configuration points to a Razorpay Test Mode key. Automated checks use Mailpit and mock payments. The Gmail sender limitation and required manual Brevo domain authentication are described below.
- After the migration, all eight rebuilt services returned HTTP 200 on `/health` and all 18 containers in the local application and infrastructure stack were healthy. Product and category reads returned 200. Anonymous session, wishlist, cart, order, notification, customer support and admin support routes returned 401. These are read-only live checks. Full authenticated workflows remain pending on the rebuilt deployment.
- The existing scheduled task copied and checked encrypted Drive snapshot `f57cd44d` at **17:24:48 UTC on 10 December**. The worker reported **1,440,569 bytes** for the off-site repository. Credential filtering and the six-hour schedule stayed in effect.
- A later poll on **11 December at 01:47 UTC** failed with `source_unavailable`. Its local receipt reports `Check running backup services: exit 1`. On recheck, PostgreSQL and RabbitMQ had exited together at approximately **01:50 UTC**, with exit code 255 and no OOM kill recorded. The simultaneous exit happened after the failed poll, so the evidence does not establish its cause. Application containers then failed or restarted while dependencies were down. The verified snapshot remains available. Wait for sustained recent successes before claiming a six-hour RPO.
- On 11 December the main dependency restart was gated at 907 MiB free and again at 822 MiB after scanning. A later check found 901 MiB free and only an unhealthy Cart Service running. The release frontend build, authenticated Playwright suite and Locust benchmarks remain pending. No main application pause was performed.

### Release image scan

Trivy 0.69.3 used its local advisory database dated **10 December 2026 at 07:07 UTC** to scan OS and library packages in the rebuilt Order, Cart, User, Product, Payment, Delivery and Notification images. Each returned **248 findings, including 57 high-severity entries and zero critical entries**. Counts include separate installed packages affected by the same advisory. Examples from the Order image with a reported fixed version include setuptools `CVE-2025-47273`, OpenSSL `CVE-2026-107494` and glibc `CVE-2026-136270`. Some SQLite, ncurses and util-linux findings had no fixed package listed in that database. The scanner stopped before Support when available RAM dropped to 643 MiB. The Support and frontend images remain unscanned in this pass.

Before a public release, refresh the base image and installed packages, remediate applicable findings, rebuild, and scan every exact release image against a refreshed advisory database. Record the release image digests, results and disposition of any remaining findings. The existing scanner procedure appears under **Pending release verification commands** below.

## Blocker follow-up

| Item | Outcome |
| --- | --- |
| Checkout first-clearance race | Fixed in source. All cart mutations change a server-generated Redis version. The Order Service snapshots the matching version with the order. The Cart Service compares the version and clears the cart in one Redis operation. A concurrent edit preserves the whole current cart and the existing order and reservation remain valid. An older Cart Service or an older order without a version cannot trigger an unconditional clearance through the new Order Service. |
| Automated off-site backup | The initial failed local capture recorded `Read users Alembic revision: exit 1` at **16:16:33 UTC** on 10 December. Docker recorded the main User PostgreSQL container stopping at **15:23:46 UTC**. The ensuing off-site attempt had no database snapshot younger than six hours. The worker now checks source availability before capture and distinguishes a missing recovery point, an interrupted job and a general off-site failure. The live release check above records the subsequent success and later failed poll. |
| Alerting | Added separate Prometheus alerts for failed and overdue cloud backups, plus an allowlisted admin dashboard explanation. Promtool verified firing and clearance. The protected dashboard code passed lint and type checking. Live rendering and live alert routing are pending. |
| Brevo | Brevo is enabled and the configured sender uses Gmail. The read-only sender lookup returned HTTP **403**, so account-side sender verification was not observable. Brevo does not support authenticating Gmail as a custom domain. The previous Gmail `550 5.7.26` remains a production blocker. |
| Deployment | The checkout change and migration were tested in isolation. The new Order migration was then applied to the main deployment through the backup-aware procedure. The Windows poll schedule, existing snapshots and credential-filtered cloud policy were preserved. |

Follow-up verification passed **164 distinct backend cases** with 6 remaining skips. That includes 13 Cart tests with isolated Redis, 32 Order tests across the ordinary and PostgreSQL runs, 17 Payment tests, 36 Product tests, 49 Notification tests and 17 Support tests. The isolated PostgreSQL rerun applied the Order migration from `a1b2c3d4e5f6` to `b2c3d4e5f607`, passed `alembic current --check-heads`, and passed all three coupon tests, including the previously skipped concurrent reservation case. The full Product concurrency fixture remained skipped. Mailpit captured exactly one rendered support email for a fictional recipient with external networking disabled. Separate runs passed 18 backup tests, 6 load-safety tests, Prometheus backup alert tests, frontend ESLint and TypeScript.

Before the release restart, a read-only Restic pack integrity check passed for two existing Drive snapshots, with `c518cc8f` then the newest. The release restart enabled the scheduled success recorded above. The sustained six-hour recovery objective remains open.

### Verify the next scheduled backup

When the machine can safely run the source database containers and off-site recovery staging, start the existing infrastructure using its hardened Compose configuration. Let the scheduled worker capture a new local point. If the retry cooldown has elapsed, the existing task can also be polled on demand.

```powershell
$envFiles = @('--env-file', '.env', '--env-file', '.local-backups/security-tools/.env.local-security')
$composeFiles = @('-f', 'docker-compose.yml', '-f', 'docker-compose.secure.yml')
docker compose @envFiles @composeFiles start postgres-users postgres-products postgres-orders postgres-payments postgres-delivery postgres-notifications postgres-support redis rabbitmq
docker compose @envFiles @composeFiles ps
Start-ScheduledTask -TaskName 'JebicksonShop Backup'
Get-ScheduledTaskInfo -TaskName 'JebicksonShop Backup'
```

Verify that **/admin/backup** shows a newer verified local database backup and a newer successful cloud point. Confirm the existing credential-filtered policy, then run the read-only remote integrity procedure in [BACKUP.md](BACKUP.md). Do not infer success from Task Scheduler exit status. Docker Desktop, the source services and the signed-in task account need to be available during the backup window. The worker preserves the hourly failure retry and the six-hour capture schedule.

### Brevo manual setup

1. In Brevo open **Settings → Senders, Domains & Dedicated IPs**. Review **Senders** for address verification and **Domains** for authentication status. The configured Gmail address can be verified as a sender identity, but Gmail does not grant control of its DNS.
2. If you already control a domain at no additional cost, add it under **Domains** and publish the exact DNS records Brevo gives you for the verification code, DKIM and DMARC. Preserve existing mail policies. Keep one DMARC record for the domain and merge any required reporting address. Use SPF changes only when Brevo's instructions for that setup require them.
3. Wait for Brevo to show the domain authenticated and verify a sender on that domain. Change the private sender setting only after the new sender is ready. Leave the Brevo integration enabled as configured until then.
4. After explicit approval for a live email, confirm **Delivered** in Brevo and check SPF, DKIM and DMARC in Gmail's **Show original**. Use isolated Mailpit for automated verification.

[Brevo domain authentication](https://help.brevo.com/hc/en-us/articles/12163873383186-Authenticate-your-domain-with-Brevo-Brevo-code-DKIM-DMARC) · [Brevo Gmail delivery troubleshooting](https://help.brevo.com/hc/en-us/articles/36039161138706-Troubleshooting-Deliverability-issues-with-Gmail)

### Pending release verification commands

Run the following from a disposable Linux checkout once the machine has sufficient RAM for the eight-service integration stack, Chromium and a production build. The CI script uses isolated credentials, Mailpit and mocked Razorpay.

```bash
npm --prefix frontend ci
(cd frontend && npx --no-install playwright install chromium --with-deps)
python3 infrastructure/ci/bake.py > /tmp/jebicksonshop-bake.json
docker buildx bake --file /tmp/jebicksonshop-bake.json --load
python3 infrastructure/ci/scan-images.py
SHOP_ALLOW_ISOLATED_CI=yes bash infrastructure/ci/integration.sh
```

The integration command runs the production build, browser suite, database revision checks, checkout and after-sales tests. The authenticated support chat suite is separate. After starting the existing isolated `frontend/tests/support-e2e.compose.yml` fixture and its frontend on port 13108, run the following from the repository root with the fixture admin ID already configured and Chromium available. Generate the three local sessions through the existing fixture script.

```powershell
node frontend/tests/setup-support-auth.mjs
Push-Location frontend
$env:SUPPORT_E2E_URL = 'http://localhost:13108'
$env:SUPPORT_E2E_MAILPIT_URL = 'http://127.0.0.1:18025'
$env:SUPPORT_E2E_SAFE_MAIL = '1'
$env:SUPPORT_E2E_CUSTOMER_STATE = 'playwright/.auth/customer.json'
$env:SUPPORT_E2E_ADMIN_STATE = 'playwright/.auth/admin.json'
$env:SUPPORT_E2E_OTHER_CUSTOMER_STATE = 'playwright/.auth/other-customer.json'
npx.cmd --no-install playwright test --config playwright.support.config.ts --workers=1
Pop-Location
```

The general isolated browser setup is documented in [CICD.md](CICD.md) and [SECURITY.md](SECURITY.md). To check installed **main** revisions after backing up and starting the intended release, run `docker compose @envFiles @composeFiles exec -T SERVICENAME alembic current --check-heads` for the seven PostgreSQL-backed services. Use the backup-aware Order migration in [BACKUP.md](BACKUP.md), and hold checkout until both upgraded Cart and Order Service instances are ready. The migration adds a nullable UUID column and leaves historical orders untouched.

When the existing Locust start gate of **1,500 MiB available RAM** and **1 GiB disk space** passes, run a 10-user baseline before the graduated profile.

```powershell
$Python = (Get-ScheduledTask -TaskName 'JebicksonShop Backup').Actions[0].Execute
$Lab = 'shop-load-readiness'
& $Python infrastructure/load-testing/runner.py $Lab validate
& $Python infrastructure/load-testing/runner.py $Lab start
& $Python infrastructure/load-testing/runner.py $Lab run --profile baseline --seconds 60 --label readiness
& $Python infrastructure/load-testing/runner.py $Lab stop
```

The host showed **755 to 1,013 MiB available** during this follow-up. The full frontend build, authenticated browser flows, main migration checks, final-image scans and Locust benchmark remain pending. The isolated checks below do not substitute for live verification.

This audit covered the local workspace, including uncommitted work present when the audit started. The baseline Git commit was `b442472`. Fresh isolated tests and source inspection are identified separately from earlier recorded drills. The main Compose environment was stopped during the audit. The public target, complete checkout and fulfillment flow in a production-equivalent environment, current six-hour recovery objective, and sustainable capacity remain unverified.

## System inventory

| Component | Responsibility and persistence |
| --- | --- |
| Next.js storefront, account, admin and BFF | App Router, same-origin API proxy, session cookies, CSRF checks and security headers. The lightweight cloud option places Caddy in front of Next.js. |
| User Service | PostgreSQL. Accounts, roles, sessions, MFA, password recovery and wishlist. |
| Product Service | PostgreSQL. Categories, catalog, search, reviews, recommendation data, inventory, reservations, movements and stock subscriptions. Redis accelerates public catalog and related reads. |
| Cart Service | Redis. Account carts, quantity changes and idempotent guest cart merges. |
| Order Service | PostgreSQL. Addresses and immutable order snapshots, order state, coupons, after-sales cases and invoices. |
| Payment Service | PostgreSQL. Razorpay attempts, captured payments, signed webhooks and refund reconciliation. |
| Delivery Service | PostgreSQL. Shipments, tracking and delivery status. |
| Notification Service | PostgreSQL. Notifications, preferences, deduplication and email handling. Brevo, Mailpit and Resend adapters are present. |
| Support Service | PostgreSQL. Ticket, chat and audit records. Redis Pub/Sub carries live updates. Private attachments use persistent storage. |
| RabbitMQ and workers | Outbox publishers, consumers, retries and dead-letter queues. Order, payment and notification records remain authoritative in their owning databases. |
| Operations | Local Compose, security and monitoring overlays, Caddy/Nginx, Prometheus, Alertmanager, Grafana, Loki, Alloy and Jaeger. GitHub Actions defines CI, security, documentation, release and a deployment rehearsal. |
| Backups and documentation | Local Restic plus credential-filtered, encrypted off-site copies via Rclone. MkDocs, service OpenAPI, Postman collections and runbooks. |

[Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [Monitoring](MONITORING.md) · [CI/CD](CICD.md) · [Cloud runbook](CLOUD_DEPLOYMENT.md)

## Functionality verification matrix

| Area | Evidence | Remaining launch check |
| --- | --- | --- |
| Registration, login, password reset, MFA and sessions | User authentication unit tests ran. Source contains refresh rotation, session revocation, password-reset token hashing, administrator TOTP and recovery codes. Earlier security run recorded authenticated HTTPS browser tests. | Fresh isolated registration, reset delivery through Mailpit, password change, session revocation, MFA enrollment and recovery in separate browser contexts. |
| Catalog, category, search and filtering | Product suite exercised catalog routes, search, recommendations, reviews and inventory logic. PostgreSQL-specific cases were skipped in this run. | Run PostgreSQL full-text, typo tolerance, stock invalidation and combined filters through the browser on the release image. |
| Wishlist, reviews and ratings | Wishlist ownership and uniqueness in source. Review and product rating regression tests ran. | Fresh wishlist persistence across two sessions, delivered-order eligibility through both services, moderation and public rating refresh. |
| Cart, checkout and coupons | Source validates inventory and prices server-side. Order suites cover idempotency, discounts and immutable snapshots. This audit changes checkout retries to avoid clearing a cart again when the reservation is already complete. | Full storefront checkout with multiple sessions, coupon limit concurrency on PostgreSQL, and a complete Mailpit/mock payment run. |
| Inventory and stock alerts | Product tests cover stock and alert logic. Row locks, reservation constraints and transactional outbox are present in source. | PostgreSQL concurrent checkout, expiration and restoration alongside isolated RabbitMQ publishing, notification delivery and stock consistency. |
| Razorpay, cancellation, returns, refunds and tracking | Root key configuration was checked by prefix only and uses Test Mode. Payment and delivery suites ran. Order source includes after-sales state transitions and Payment processes signed captures and refunds. | Confirm webhooks through deployed Test Mode ingress and reconcile partial refund, inventory and delivery updates across services before release. |
| Email, in-app notifications and invoices | Notification and invoice paths were inspected. Notification tests cover message processing, privacy, and mocked email. A prior Brevo inventory email was accepted by Brevo and rejected by Gmail with DMARC failure. | Verify sender-domain alignment, bounce reporting, actual approved delivery and notification bell refresh in separate sessions. |
| Support tickets, live chat and admin | Support suite covers authorization and chat behavior at the application level with two PostgreSQL cases skipped. Separate-page authorization and admin endpoints exist. | Fresh customer, administrator and second customer browser sessions covering WebSocket reconnect, ticket and notification isolation, attachments and read receipts. |
| Admin operations and analytics | Source includes catalog, order, customer, inventory, reporting, security, support and monitoring sections. Service admin tests ran for several areas. | Confirm every protected page and API rejects a normal customer with the final deployment configuration. Reconcile analytics and exports with fixture records. |

## Security and data integrity

- **Authentication and access**. The hardened configuration separates User Service signing keys from verifier public keys. Sessions, password reset, account ownership and administrator checks exist at backend boundaries. Review service-to-service key scopes, MFA enforcement policy and key rotation on the destination. Local Test Mode settings do not establish a destination's settings.
- **Request handling**. Source uses validated request models and SQLAlchemy bindings. Check exact allowed origins and credentials handling, proxy header trust, browser CSP, body limits, SSRF egress policy and rate limits on the release host. A source review and selected regressions cannot establish coverage of every SQL injection, XSS, CSRF, SSRF or IDOR path.
- **Payment and stock**. Webhook signatures, persisted payment identifiers, row locks, unique constraints, one-time reservation transitions and checkout idempotency protect state changes. PostgreSQL concurrency, provider reconciliation and post-restore message replay remain acceptance gates.
- **Events and caches**. Transactional outboxes, idempotent consumers and dead-letter handling are present. PostgreSQL is authoritative for product stock and price. Redis cache failures can fall back where implemented. Live broker failure, recovery, queue ordering and cache convergence were not induced in the main environment.
- **Migrations and data**. Seven services own PostgreSQL schema histories. Cart is covered by Redis backup and restore. Audit work added no migration. Main database heads and schema drift could not be checked against stopped main services. Use the backup-aware migration path and compare installed revisions with release heads before deployment.
- **Containers and TLS**. Security overlays, private networking, health checks and cloud Caddy configuration are present. Prior local TLS validation covered protected route exposure. Native ARM64 application builds, final image OS advisory scans, public DNS, certificate issuance and deployment headers remain unverified.

Checkout replay returns the original order. With the follow-up change, a first clearance also preserves the cart if its version changed during order creation. Where the original clearance fails, checkout still returns the persisted order and the UI asks the customer to check the bag.

## Audit results

| Fresh check | Result |
| --- | --- |
| User | 13 auth unit tests passed. User integration cases with PostgreSQL and Redis were outside this isolated run. |
| Product | 36 passed, 3 skipped. |
| Cart | 9 passed using disposable Redis without external networking. |
| Order | 30 passed, 1 skipped, including checkout replay and interrupted reservation recovery. |
| Payment | 17 passed with fixtures. No provider charge or refund was triggered. |
| Delivery | 16 passed. |
| Notification | 49 passed, 1 skipped. No email was sent to a real recipient. |
| Support | 17 passed, 2 skipped. |
| Infrastructure | 7 resilience, 3 documentation-access, 16 backup, 6 load-safety and 4 cloud guard tests passed. A host Python attempt to run the docs tests lacked `httpx`. The isolated rerun passed. |
| Frontend | ESLint and TypeScript passed after the checkout message change. Production build, Playwright and full visual validation were skipped under the current memory constraints. |
| Dependency and secret checks | npm audit reported zero advisories in the frontend and API documentation lockfiles. Gitleaks found no leaks across 24 commits in local Git refs. `.env`, local backups and Playwright storage were confirmed ignored. Earlier Python package scans do not cover the current OS packages in final images. |
| Infrastructure configuration | Base Compose and the combined hardened/monitoring Compose model passed configuration validation. Both cloud Compose modes validated at 20 services and **6,528 MiB** of combined container limits. All workflow definitions passed local actionlint. No running main project was available for a live health check. Existing OpenAPI and telemetry end-to-end results in the linked runbooks are historical. GitHub Actions was not triggered by this audit. |
| Migration source | 43 revisions across seven PostgreSQL services. Each has one source head, valid parent references and no cycles. No migration was applied. |

Final backend result **187 passed, 7 skipped across eight services**. Cases requiring PostgreSQL and some broker-dependent integration ran only where specifically identified. Default fixture settings were used for safe payment and email testing.

| Database owner | Source head |
| --- | --- |
| User | `b4c5d6e7f809` |
| Product | `1a2b3c4d5e70` |
| Order | `b2c3d4e5f607` in follow-up source and the isolated PostgreSQL migration test |
| Payment | `a2b3c4d5e6f7` |
| Delivery | `3c4d5e6f7a8b` |
| Notification | `4d5e6f708192` |
| Support | `003_support_ticket_idempotency` |

## Backup and recovery

| Evidence | Status |
| --- | --- |
| Windows Task Scheduler | `JebicksonShop Backup` was configured to poll and returned result 0 at 21:56:32 IST. The poll result alone cannot establish a successful backup. |
| Latest successful local captures in the receipt | Database **09:11:06 UTC**, files **09:09:59 UTC**, 10 December. The database capture became due again at **15:11:06 UTC**. |
| Local integrity receipt | Successful at **10:40:55 UTC**, 10 December. |
| Cloud job | Enabled. Latest verified receipt for snapshot `c518cc8f` at **13:14:03 UTC**. Latest recorded attempt **16:16:40 UTC** failed and the next due timestamp remained overdue. The receipt does not contain the cloud failure cause. The main stack was observed stopped during this audit. |
| Fresh Google Drive integrity check | Read-only Restic `check --read-data` passed. Two verified remote snapshots were listed. The newest was still `c518cc8f` with a snapshot timestamp of **13:10:32 UTC** on 10 December. This confirms the existing encrypted repository can be read and its packs verified. |
| Retention | Source keeps at least the newest two managed verified snapshots, keeps all managed copies for seven days and retains weekly copies through 28 days. It checks available quota and excludes manual snapshots from managed expiry. |
| Historical Google Drive drill | All seven PostgreSQL databases restored in **85.305 s** with a **3 h 43 min 28 s** snapshot age. |
| Historical isolated application drill | **136.359 s** including authenticated application checks. Snapshot age **4 h 3 min 38 s**. Full-volume restore requires a verified full local backup for private files, Redis and durable broker data. |

The local database capture was over seven hours old by the latest recorded failed cloud attempt. The point-in-time drills met the stated objectives for those snapshots. Recent scheduling evidence does not demonstrate a sustained six-hour RPO. Production cutover RTO remains unmeasured. Offline Restic passwords and application credentials require independently accessible custody. The audit did not verify physical custody. No backup, uploaded object or scheduled-task settings were changed during the audit.

[Backup operations](BACKUP.md) · [Recovery operations and historical measurements](DISASTER_RECOVERY.md)

## Performance and frontend quality

- Existing public reads use caching, grouped database access, indexes and connection pools. Prior isolated measurements showed Product catalog p95 of about **78 ms** and category reads about **57 ms**. Those figures describe the prior fixture on local hardware.
- There was no running main stack for current API p50/p95/p99, slow-query frequency, container CPU or memory samples. Docker reported about **3.48 GiB** allocated, below the cloud runtime validation guard of **7,000 MiB**. The Windows host reported about **7,480 MiB** total, below the cloud runtime guard of **7,800 MiB**.
- A prior local build contained **61 static files / 2,078,113 bytes**. This is an aggregate, separate from transferred JavaScript for any particular route. Next Image is in use for shared product surfaces. Current route budgets, compression, current browser transfer size and Core Web Vitals still require measurement.
- Locust tooling implements isolation, graduated load and stop thresholds. The previous attempts stopped before applying load. A sustainable concurrent-user count and crash recovery under load are **unverified**.
- Source inspection found responsive styles, theme support, form validation, loading and empty states, focus styling and SEO metadata. It cannot certify accessibility, link coverage, mobile rendering or Firefox/Safari parity. A fresh browser and accessibility pass remains open.

[Performance results](PERFORMANCE.md) · [Locust scenarios and safety gates](LOAD_TESTING.md) · [Resilience checks](RESILIENCE.md)

## Launch checklist and priorities

| Priority | Launch gate |
| --- | --- |
| Critical launch gate | Identify an approved public host that meets the ₹0 requirement and verify the final deployment from TLS ingress to the database with isolated checkout, refund, support and authorization scenarios. No public deployment was performed. |
| High | Diagnose the overdue cloud backup run and independently verify a newer snapshot, successful retention and an isolated restore. Monitor actual RPO over multiple cycles. |
| High | Complete Gmail-compatible Brevo sender authentication and verified approved delivery. Keep real customer emails out of automated tests. |
| High | Run authenticated browser crossings and PostgreSQL/RabbitMQ integration on the same images intended for launch. Confirm actual migration heads and the ability to restore before applying migrations. |
| High | Scan final tagged images, including their OS packages, against current advisories. Verify public HTTPS headers, key rotation and least-privilege configuration. |
| Medium | Establish a capacity baseline at 10, 50 and 100 users when safety gates permit. Verify application alert routing, recovery and trace linkage on the final deployment. |
| Medium | Complete responsive, keyboard and screen-reader checks, browser compatibility, broken-link audit and frontend performance budgets. |
| Low | Record native ARM64 image results for any ARM deployment and update operating evidence after each release. Move this to a launch gate when the selected host is ARM64. |

The NO-GO is based on incomplete release evidence, overdue backups and unresolved mail delivery. The tested loopback demonstration configuration remains the zero-cost fallback. The cloud model is validated source configuration. It still needs a suitable host and a verified deployment before public traffic can be approved.
