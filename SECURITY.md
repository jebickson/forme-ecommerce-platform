# Security configuration

Keep credentials, database dumps, generated certificate authorities and browser
authentication states outside Git. The local defaults bind service ports to
loopback. Use the [isolated security test stack](frontend/tests/security-e2e.md)
for authentication and Mailpit tests.

## Hardened local deployment

1. Use the encrypted [backup procedure](BACKUP.md) and rehearse recovery into
   disposable volumes. Keep the previous image digests and protected configuration.
2. Run main-data migrations through `infrastructure/backup/backup.py migrate user`
   or select the affected service. The migration command verifies an encrypted
   backup before using the database bootstrap account. User revision `b4c5d6e7f809`
   adds session, administrator MFA and audit tables. Verify Alembic revisions
   before changing runtime roles or restarting services. The hardened and
   monitoring startup paths check that revisions already match application
   heads. Bootstrap brand-new empty development databases with the base
   Compose profile before adopting the hardened profile.
3. From the repository root, provision the runtime accounts:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File infrastructure/security/Initialize-LocalSecurity.ps1 -ProvisionDatabaseRoles
   ```

   The script keeps bootstrap owners and application records in place. It
   writes new credentials once to `.local-backups/security-tools/.env.local-security`.
   Protect this file with OS permissions. Preserve the effective existing MFA
   encryption key in the generated configuration before cutover if anyone has
   enrolled MFA. The previous explicit `ADMIN_MFA_KEY`, or the previous
   User Service signing secret if the fallback was used, must remain available
   for existing MFA records.
4. Recreate the affected containers with the same Compose project and base
   environment, plus the hardened configuration:

   ```powershell
   docker compose --env-file .env --env-file .local-backups/security-tools/.env.local-security -f docker-compose.yml -f docker-compose.secure.yml up -d --no-build --wait --wait-timeout 600
   ```

   Build updated service images sequentially before this step. User Service
   alone holds the RS256 signing key. Other services verify with the public
   key and validate current sessions. Expect a one-time sign-in after replacing
   HS256. Directional internal HTTP credentials, PostgreSQL runtime logins and
   RabbitMQ identities must match across the overlay. Redis uses password
   authentication and remains on the local network. The secured database roles
   cannot run schema migrations. Use a bootstrap owner so migration-created
   tables inherit the runtime grants. Allow several minutes for the broker's
   first permission bootstrap on low-resource hosts.
   `SHOP_USER_POSTGRES_PORT` changes only the published loopback port. The
   primary local environment uses `15432` because a native PostgreSQL process
   already binds `5432`. Containers still connect on port `5432`.

## Local HTTPS and Content Security Policy

Install the free Caddy binary from its official release. From the repository
root, set the private storage directory and launch the supplied configuration:

```powershell
$env:SHOP_TLS_DATA = Join-Path $PWD '.local-backups/security-tools/caddy/pki'
caddy run --config infrastructure/security/Caddyfile
```

In a separate PowerShell session, configure the origin before building and
starting Next.js:

```powershell
$env:APP_ORIGIN = 'https://localhost:3443'
$env:NEXT_PUBLIC_SUPPORT_WS_URL = 'wss://localhost:3443'
$env:STRICT_CSP = '1'
Set-Location frontend
npm run build
npm run start
```

Set `SHOP_BROWSER_ORIGIN=https://localhost:3443` before starting the Docker
overlay. Trust only the local Caddy CA required for this environment. The
certificate is `pki/authorities/local/root.crt` within the configured Caddy
storage directory. The configuration does not install it automatically. Trust
the certificate in the test browser or user trust store, never distribute the
CA private key. Caddy proxies the support WebSocket at `/ws/support/*` on the
same origin. For strict mode, request-specific nonces require dynamic document
rendering. Production script policy uses nonces and `strict-dynamic`; styles
still allow inline styles used by current components.

## Public HTTPS

Use a public DNS name and a publicly trusted ACME certificate before exposing the
shop. Keep PostgreSQL, Redis, RabbitMQ management and direct service ports
private. Configure the exact frontend and WebSocket origins, HTTPS payment
webhook and reset-link URLs, secure cookies, ingress request limits, and
certificate renewal monitoring. Use private encrypted transport or mTLS
between hosts. Protect workload credentials using private file mounts or a
deployment secret store. A local CA and local HTTP service links are suitable
only within the isolated local deployment.

## Account security and rollback

Administrators can enroll MFA and review real security events in **Admin
→ Security**. Save recovery codes offline. Individual recovery codes are
single-use. Password recovery invalidates existing sessions and preserves MFA.
Customers can review and revoke other sessions in their account.

For a deployment rollback, stop traffic, keep the new database schema and
rows, and recreate services with the saved base environment and previously
tagged images. Recreate the RabbitMQ service with the saved base configuration
together with its clients so the previous application's permissions are
restored. Keep the same database and broker volumes. Rehearse a full archive
restore into new databases before choosing a data rollback. Restoring a backup
as the active database would require a separate plan to reconcile later writes.

## Verification and remaining limits

- All seven pre-upgrade database archives completed a disposable restore. The
  restored User database advanced from `a3b4c5d6e7f8` to `b4c5d6e7f809` with
  both existing user records intact. The same migration completed on the
  primary local database with the user count still at two. All 18 primary
  Compose containers reached healthy status. Archives,
  checksums and original image tags are recorded in the ignored
  `.local-backups/pre-security-20261209-094059Z` directory.
- The isolated hardened profile reached healthy status for all 18 containers.
  Database runtime roles connected to their own databases and lacked schema
  creation, temporary-table and Alembic-update privileges. RabbitMQ consumers
  for notifications, invoices and delivery were registered.
- Chrome verified administrator authorization, customer isolation, session
  revocation and refresh rotation, Mailpit password recovery, and a secure
  support WebSocket. The second customer was denied the ticket's WebSocket.
  HTTPS smoke checks trusted the local CA explicitly and verified HSTS and
  fresh script nonces on the storefront and sign-in pages.
- The backend regression suites passed 216 tests. Six authenticated HTTPS
  browser tests passed in the isolated environment. Frontend lint, TypeScript,
  and the strict-CSP production build passed. The deployed storefront and
  admin sign-in served HTTPS and rejected unauthenticated protected API
  requests. A separate Chrome test intercepted the Razorpay script, checkout
  POST and gateway frame and verified they loaded under CSP.
- Gitleaks found no leaks in 19 commits or in the non-ignored working tree.
  npm audit and pip-audit reported zero known vulnerabilities for the checked
  dependencies. The pip audit used exact package lists from all eight final
  service images. Trivy's final manifest and Dockerfile scan reported zero
  findings for the sources it detected. Base-image OS packages were outside
  this scan's scope.
- Bandit reported two low-severity pattern matches: clearing an encrypted MFA
  seed and a password-policy help string. Neither is a hardcoded credential.
  ZAP's passive baseline reported zero failures, 63 passing rules and five
  warnings. The warnings were for cache-control, CSP source allowances, the
  identified login form, form-token heuristics and the lack of COEP.
  State-changing browser requests use same-origin checks and SameSite session
  cookies. Razorpay frames and remote catalog images still require the
  configured CSP allowances.
- The local TLS profile uses a private Caddy CA. Redis uses password
  authentication. Internal HTTP, AMQP and SQL still rely on the isolated
  local network for transport privacy. Brevo sender-domain authentication
  remains deferred. Browser tests use Mailpit and Razorpay regression tests
  use test doubles.
