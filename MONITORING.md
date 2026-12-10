# Local observability

JebicksonShop extends its existing Prometheus and Grafana setup through
`docker-compose.monitoring.yml`. The application keeps its existing
PostgreSQL, Redis, RabbitMQ, Caddy HTTPS ingress, and provider
configuration. The observability overlay adds an ASGI wrapper to each
service without replacing its API or changing its database schema.

## Start the stack

From the repository root, create the ignored local log and incident
directories and load a private Grafana administrator password. Keep
`SHOP_GRAFANA_ADMIN_PASSWORD` in the shell environment or a gitignored
environment file. For an existing Grafana data volume, sign in with its
existing account.

```powershell
New-Item -Force -ItemType Directory .local-backups/observability-main/logs,.local-backups/observability-main/incidents
$env:SHOP_GRAFANA_ADMIN_PASSWORD = (Get-Credential -UserName admin -Message 'Local Grafana password').GetNetworkCredential().Password
$env:SHOP_BROWSER_ORIGIN = 'https://localhost:3443'
docker compose -p ecommerce-platform --env-file .env --env-file .local-backups/security-tools/.env.local-security -f docker-compose.yml -f docker-compose.secure.yml -f docker-compose.monitoring.yml --profile observability up -d --no-build --wait --wait-timeout 600
```

For this local deployment, the Grafana password is stored in the ignored
`.local-backups/observability-main/grafana.env` file. To reuse it in a Compose
command, supply `--env-file .local-backups/observability-main/grafana.env`
after the other environment files. Sign in to Grafana as `admin`.

Start the host Docker collector with access to the local Docker CLI. It runs
fixed read-only commands and exposes CPU, memory, status and restart counters
on loopback. It does not mount the Docker socket into the monitoring stack.

```powershell
node infrastructure/observability/docker-metrics.mjs ecommerce-platform
```

Run Caddy with the existing HTTPS and WebSocket instructions in
[SECURITY.md](SECURITY.md). Its metrics now listen on loopback port 9188.
Caddy is the active ingress. There is no Nginx instance to scrape.

## Local dashboards

| Tool | Address |
| --- | --- |
| Admin System Health | https://localhost:3443/admin/health |
| Grafana | http://127.0.0.1:3101 |
| Prometheus | http://127.0.0.1:9090 |
| Jaeger | http://127.0.0.1:16686 |
| Alertmanager | http://127.0.0.1:9093 |

Grafana provisions the existing performance dashboard and eight observability
dashboards. It provisions Prometheus and Loki data sources. Correlated Loki
records link directly to the native Jaeger trace viewer. Loki, Alloy
and OTLP ingestion remain on the Compose network. Keep the published ports
on loopback. The storefront reverse proxy does not publish monitoring APIs.
The admin health API requires administrator authorization and sends a
fixed set of metrics and incident fields with private, no-store caching.

## Signals and retention

- Each service exposes request duration, status, active requests and readiness.
  SQL timings omit statements and parameters. PostgreSQL connection and block
  counters come from each service's existing database. Redis stats come from
  Cart Service's existing Redis connection. Detailed RabbitMQ metrics include
  queue backlog, consumer counts and dead-letter depth.
- Each service writes structured request records with a UTC timestamp, route
  template, status, level, request ID and trace correlation ID. Alloy sends these
  records to Loki. Request bodies, raw URLs, headers, query strings, customer
  identifiers, provider credentials and SQL text are excluded. Existing
  diagnostic output stays local to its container and is excluded from Loki.
- Application traces use W3C `traceparent` and OpenTelemetry OTLP over HTTP.
  Internal HTTP calls propagate the current context. Transactional outbox
  rows can carry trace metadata that becomes an AMQP header when published.
  That metadata is stripped from the delivered event body. Email and payment
  gateways do not receive propagated trace context. Standard sampling is 10%.
  The isolated test stack can use `SHOP_TRACE_SAMPLE_RATE=1`.
- Prometheus retains three days or 256 MB. Loki uses local filesystem storage
  and 48-hour log retention. Request logs rotate at 1 MB with two backups per
  service. Jaeger retains up to 2,000 traces in memory. Incident history keeps
  up to 100 firing and resolved transitions. Container console logs are rotated.

## Alert rules

Backup age, worker activity, failures, repository space and integrity checks
appear in the provisioned **Backup and recovery** dashboard. See
[BACKUP.md](BACKUP.md) for the scheduled worker and alert prerequisites.

| Alert | Trigger |
| --- | --- |
| Target down | Scrape fails for 45 seconds |
| Service or dependency unavailable | Readiness fails for one minute |
| Resource usage | CPU sustained above 0.9 cores or memory above the configured warning threshold |
| API errors | More than 5% 5xx with at least five errors in the window |
| Slow API | p95 above one second with at least ten recent requests |
| PostgreSQL connections | More than 80% of configured connections |
| RabbitMQ backlog or dead letters | More than 50 queued, or dead-letter depth grows |
| Payments and notifications | Recent failed payment, delivery, or dead-letter records cross their thresholds |

Alertmanager groups by alert and target. It waits 15 seconds, groups updates
over 30 seconds and repeats firing notifications at most every four hours.
Its sole receiver stores local incident records and deduplicates retries by
fingerprint, start time and firing or resolved state. It has no email receiver.

## Troubleshooting and shutdown

Use Prometheus **Targets** to distinguish a failed scrape from application
readiness. A healthy service can show unavailable p95 until enough requests
have elapsed. Check the Docker collector process and Caddy loopback metrics
if either target is unavailable. Check additional dashboard queries from
Grafana using the provisioned data sources.

The Grafana Jaeger plugin shipped with the tested Grafana release could not
query the installed Jaeger API. Follow a Loki entry's **Trace** link or use
Jaeger's native viewer. Trace storage is in memory and clears on restart.
PostgreSQL panels report aggregate query timing and slow-query counts without
recording individual statements. The Docker and Caddy panels depend on their
host processes remaining active.

## Local verification

- All 18 base containers passed the main Compose health checks. All seven
  monitoring containers started, and all 12 Prometheus targets were up.
  Grafana returned nine dashboards and successful Prometheus and Loki data
  source checks. Jaeger and Alertmanager readiness endpoints responded.
- Temporarily stopping the isolated Cart Service produced a firing incident.
  Starting it again produced the matching resolved incident. Prometheus
  validated all 11 rules. Alertmanager had only a local webhook receiver.
- An isolated authenticated Cart request traced across Cart and User Services.
  An isolated support ticket traced through RabbitMQ into Notification Service.
  The duplicate submission returned the same ticket. Loki returned the
  correlated request records. No live payments or emails were initiated.
- All 217 existing backend tests and two telemetry privacy tests passed.
  Frontend lint, TypeScript and the strict-CSP production build passed. Seven
  storefront and seven authenticated HTTPS Playwright tests passed. The
  authenticated suite confirmed the administrator sees eight services and
  verified that guests and customers receive HTTP 401 and 403 respectively
  from the monitoring API.
- An idle main-stack `docker stats --no-stream` snapshot measured 571 MiB of
  combined memory and 10.16% combined Docker CPU across the seven monitoring
  containers. The snapshot excludes the host collector and represents one
  instant, with no sustained-load resource measurement.

To stop monitoring while retaining application, telemetry and incident
volumes, run these from the repository root:

```powershell
docker compose -p ecommerce-platform --env-file .env --env-file .local-backups/security-tools/.env.local-security --env-file .local-backups/observability-main/grafana.env -f docker-compose.yml -f docker-compose.secure.yml -f docker-compose.monitoring.yml --profile observability stop prometheus grafana loki alloy jaeger alertmanager incident-history
docker compose -p ecommerce-platform --env-file .env --env-file .local-backups/security-tools/.env.local-security -f docker-compose.yml -f docker-compose.secure.yml up -d --no-build --wait
```

Then stop the host collector terminal. The second Compose command restores
the regular service commands and the previous RabbitMQ plugin mount behavior.
Do not use volume deletion or orphan removal during shutdown.
