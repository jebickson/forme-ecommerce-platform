# Isolated storefront security tests

The test project uses its own User Service, database, Redis, and Mailpit. The
generated test accounts and browser session files are under
`frontend/playwright/.auth/security/`, which Git ignores. Test API responses
are checked without attaching cookies or credentials to test artifacts.

Run these commands in PowerShell from the repository root:

```powershell
node frontend/tests/setup-security-auth.mjs --init
$compose = @('--env-file', 'frontend/playwright/.auth/security/stack.env', '-p', 'jebicksonshop-security-e2e', '-f', 'docker-compose.yml', '-f', 'frontend/tests/security-e2e.compose.yml')
docker compose @compose build user-service
docker compose @compose up -d --no-deps --wait postgres-users redis rabbitmq mailpit user-service
node frontend/tests/setup-security-auth.mjs --register
docker compose @compose up -d --no-deps --wait user-service
```

Start the isolated frontend in a separate terminal:

```powershell
powershell -ExecutionPolicy Bypass -File frontend/tests/start-security-frontend.ps1
```

Then, from the frontend folder:

```powershell
node tests/setup-security-auth.mjs
$env:SECURITY_E2E_ISOLATED = '1'
npm.cmd exec -- playwright test --config playwright.security.config.ts
```

The isolated frontend is on port 13208 and the isolated User Service is bound
to loopback port 18201. If a test requires mail, start `postgres-notifications`
and `notification-service` with the same Compose arguments and inspect
Mailpit on loopback port 18225. The override disables both external providers.
