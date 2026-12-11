# JebicksonShop

[![Platform CI](https://github.com/jebickson/forme-ecommerce-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/jebickson/forme-ecommerce-platform/actions/workflows/ci.yml)
[![Security checks](https://github.com/jebickson/forme-ecommerce-platform/actions/workflows/security.yml/badge.svg)](https://github.com/jebickson/forme-ecommerce-platform/actions/workflows/security.yml)

A Next.js storefront for considered homewares and everyday essentials. FastAPI microservices own their domain data and exchange durable events through RabbitMQ.

Start with the [system architecture](ARCHITECTURE.md), [developer guide](CONTRIBUTING.md), and [documentation setup](docs/getting-started.md). The MkDocs site includes the customer API reference and Postman collections. Administrative and internal API contracts are available through the separately protected developer reference.

## Local startup

See [BACKUP.md](BACKUP.md) for encrypted local backups, the approval-controlled six-hour Google Drive schedule, and offline password storage. [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md) covers isolated restores, application probes, and private file and queue recovery.

See [LOAD_TESTING.md](LOAD_TESTING.md) for the isolated Locust lab, safety limits, and capacity reports.

See [RESILIENCE.md](RESILIENCE.md) for service timeouts, circuit breakers, recovery checks, and the dead-letter runbook.

See [CLOUD_DEPLOYMENT.md](CLOUD_DEPLOYMENT.md) for the zero-cost hosting assessment and isolated cloud or loopback templates.

Use Node 22 and Python 3.12 for development. See [CICD.md](CICD.md) for
the local checks, isolated CI stack, release and rollback procedures.

Use the ignored root `.env` and `.env.example` as a reference. Keep existing verified Brevo sender details and Razorpay Test Mode credentials.

The hardened local storefront is available at [https://localhost:3443](https://localhost:3443).
Use the [hardened setup and restart instructions](SECURITY.md) for an existing
secure stack. A browser must trust the local Caddy CA before opening this URL.

For a separate development stack on a host where the default ports are free:

```powershell
docker compose -p jebicksonshop-dev up -d --wait
Set-Location frontend
npm ci
npm run dev
```

- Storefront: http://localhost:3000
- Admin sign-in: http://localhost:3000/admin/login
- Account recovery: http://localhost:3000/forgot-password

| Service | Port | Responsibility |
| --- | ---: | --- |
| User | 8001 | Accounts, JWT issuance, session checks, and password recovery |
| Product | 8002 | Catalog and stock |
| Cart | 8003 | Redis-backed shopping bags |
| Order | 8004 | Orders, addresses, and after-sales requests |
| Payment | 8005 | Razorpay Test Mode checkout and refunds |
| Delivery | 8006 | Shipment tracking |
| Notification | 8007 | In-app notifications, Mailpit, Resend, and Brevo |

PostgreSQL-backed containers apply Alembic migrations at startup. Internal service identifiers, queues, storage keys, and historical references are retained for compatibility.

The [security guide](SECURITY.md) covers verified backups, migration and
rollback, per-service credentials, local HTTPS, strict CSP, MFA and verification results. Use
[the isolated security test stack](frontend/tests/security-e2e.md) for
authenticated Playwright and Mailpit verification.

See the [performance guide](PERFORMANCE.md) for catalog caching, monitoring and benchmark commands.
See [MONITORING.md](MONITORING.md) for optional local telemetry, dashboard URLs and alert rules.

## Password recovery

- Configure `PASSWORD_RESET_SIGNING_KEY` and `PASSWORD_RESET_MAIL_TOKEN` as separate random secrets of at least 32 characters. The signing key belongs to User Service. Only User and Notification Services share the mail authorization token.
- Set `PUBLIC_FRONTEND_URL` to the storefront origin. Use HTTPS outside local loopback development.
- Keep Brevo selected and configured with a verified sender. A Brevo test-recipient setting restricts delivery to that recipient. The sender display name is JebicksonShop.
- Recovery responses are generic and rate limited with Redis. A new link replaces older links and expires after 15 minutes or one use.
- RabbitMQ carries a reset record ID. Notification Service resolves the link over a protected endpoint and stores a content-free deduplication receipt. Security emails do not create in-app notifications.
- A successful reset invalidates previous sessions. Deploy the upgraded User Service before dependent services start checking session versions. A User Service outage temporarily blocks authenticated actions, while public browsing stays available.

## Verification

Run each backend service's pytest suite against isolated fixtures and disposable databases. The frontend checks are:

```powershell
Set-Location frontend
npm run lint
npx tsc --noEmit
npm run build
npx playwright test
```

Browser tests use Chrome and mocked APIs. Get approval before sending any live test email.
