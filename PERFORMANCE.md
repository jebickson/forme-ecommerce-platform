# Performance verification

## Reproduce the measurements

From the repository root, run the read-only HTTP benchmark. Its isolated
default uses four concurrent readers on port 18202. Main measurements are
sequential and require the local Caddy CA.

```powershell
node infrastructure/performance/benchmark.mjs
$env:NODE_EXTRA_CA_CERTS = (Resolve-Path .local-backups/security-tools/caddy/pki/pki/authorities/local/root.crt).Path
node infrastructure/performance/benchmark.mjs --main
```

The benchmark warms each endpoint with five requests, then reports 60 measured
response-body transfers and HTTP status counts. Keep the dataset and load
profile constant when comparing versions. Do not use a live Razorpay operation
or a live email provider as a load target. Use the isolated Mailpit stack for
authenticated regressions.

The catalog can report HTTP 429 when clients exceed its existing shared
request limit. Do not count rate-limited responses as successful latency samples
and keep the security limit active during benchmarks.

## Measured isolated API results

Both runs used the same isolated database with 2,000 synthetic products and
four concurrent readers. Each endpoint returned 60 successful measured responses
in each run. Latencies are in milliseconds.

| Endpoint | Before p50 / p95 / p99 | After p50 / p95 / p99 |
| --- | ---: | ---: |
| `GET /products` | 112.3 / 231.0 / 410.5 | 47.0 / 77.9 / 115.3 |
| `GET /categories` | 22.5 / 31.5 / 33.1 | 28.3 / 56.5 / 99.3 |

The Product Service now combines nine filter aggregates into one query,
skips activity and promotion joins when the sort does not use them, and
returns published rating summaries with the product page. The catalog index
was used in the isolated newest-first plan. The read-only `EXPLAIN ANALYZE`
reported 0.470 ms execution time and zero heap fetches for the ID projection.
The category benchmark used an empty category table. The generation check and
Redis round trip cost more than scanning it directly, so category API
performance did not improve in this test.

Four concurrent authenticated Playwright browser contexts made 60 successful
profile, cart and ticket reads against the isolated HTTPS stack. The combined
latencies were 160.2 ms p50, 932.6 ms p95 and 1,104.7 ms p99. This workload
was measured once after the change, so it does not establish a speedup.

## Measured main API and page results

The main stack used sequential requests against the local deployment and its
existing catalog. Each row contains 60 successful measured requests per run,
with latencies in milliseconds. The product baseline had one warm-up error.

| Endpoint | Before p50 / p95 / p99 | After p50 / p95 / p99 |
| --- | ---: | ---: |
| Product Service `/products` | 88.1 / 144.9 / 163.0 | 9.5 / 12.5 / 13.5 |
| Product Service `/categories` | 16.1 / 26.0 / 38.0 | 7.9 / 11.3 / 12.0 |
| HTTPS `/` HTML | 48.6 / 237.9 / 316.4 | 27.2 / 58.4 / 71.9 |
| HTTPS `/products` HTML | 18.5 / 35.9 / 55.7 | 13.4 / 20.7 / 24.0 |

Captured results are local laptop measurements. These request timings exclude
browser rendering and do not predict production-scale tail latency.

## Mobile browser measurements

Each row is the median of five fresh Chrome contexts. Playwright used a 390 by
844 viewport, 4× CPU throttling, a 40 ms network delay, and a 200,000 byte/s
download limit. External hosts were blocked in both runs. The browser recorded
largest contentful paint, layout shifts, loaded JavaScript transfer bytes and
per-product rating summary requests during the initial view.

| Page | LCP before → after | JavaScript bytes before → after | Rating requests before → after |
| --- | ---: | ---: | ---: |
| Home | 1,976 → 1,720 ms | 261,599 → 250,049 | 9 → 0 |
| Products | 1,488 → 1,472 ms | 263,216 → 253,346 | 12 → 0 |

Layout shift was zero in both runs. The product-page LCP change was small.
These are lab measurements without field INP or real-user Core Web Vitals.
Fonts already use system families. Existing storefront image URLs now resolve
through Next.js for catalog cards and product details. One tested JPEG was
118,914 bytes at its original size and 37,326 bytes as 640 px WebP.

## Resource observations

Application images reuse their audited dependency layers. The metrics package
has its own cached install layer, and Support Service excludes local tooling
and test files from its Docker build context. A multistage User Service build
keeps Poetry and curl out of the runtime image. The image shrank from 637.3
MB to 330.5 MB with the same Python package inventory. Isolated customer and
administrator logins, session checks and account reads passed in that image.
The measured Product image grew by 0.94 MB and Notification by 0.91 MB.
The single Docker working-memory snapshot reported 144.7 to 171.9 MiB for
Product. These snapshots were taken at different moments and do not
establish a sustained CPU or memory change. Image sizes do not represent
unique disk space across shared layers or retained rollback images.

## Deployment verification

- The main Product database is at `1a2b3c4d5e70`. All 37 product records
  remained present after migration. Its verified archive, SHA-256 and rollback
  image tags are in `.local-backups/pre-performance-20261209`.
- All 18 main Docker containers were healthy after deployment. HTTPS, strict
  script CSP, WebP delivery and anonymous administrator API denial were
  verified on the deployed storefront.
- 217 backend tests, seven storefront browser regressions and six
  authenticated HTTPS browser tests passed. Frontend lint, TypeScript and
  the production build passed.
- A warmed listing returned new stock and price immediately after a committed
  update to an isolated synthetic product. A separate backend regression
  confirmed that reads fall back to PostgreSQL when Redis is unavailable.
- Notification prefetch of four passed isolated testing with RabbitMQ and
  Mailpit. The main environment keeps the default of one for existing delivery
  ordering. Broker throughput improvements were not measured.
- The optional monitoring containers were verified in isolation. Prometheus
  scraped both configured targets and Grafana provisioned all eight panels.

## Catalog data and rollback

Product migration `1a2b3c4d5e70` creates partial indexes for public sorting and
published ratings. It also adds a generation table and statement-level
triggers. Apply it using the database bootstrap role as described in
[SECURITY.md](SECURITY.md). The restricted application account keeps using
normal database permissions. Keep the migration in place when rolling back
application images, and retain the verified Product database archive. When
starting the previous Product image, use a temporary Compose override that
sets its command to `["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]`.
Its runtime accepts the expanded schema, while its packaged Alembic does not
recognize the newer revision. Remove the override when returning to the
current Product image.

Categories and popular first-page listing sizes reuse Redis snapshots for up
to 60 seconds. The snapshot key includes the generation read from PostgreSQL
for the request. Product, stock, price, category and review changes advance
their generation within the database transaction. A Redis failure falls back
to PostgreSQL. Keyword searches still execute and record their real impressions.
The shared cache has no private account, cart or checkout data. Checkout keeps
validating availability and price using its existing transactional workflow.

## Monitoring

Catalog and Notification Services expose Prometheus metrics at `/metrics` on
their internal ports. The catalog records request timings and statuses by
route template, SQL execution and cache outcomes. Notifications record
processing duration, retry destinations and age for timestamped messages.
Container CPU and memory can be sampled using `docker stats --no-stream`.
Keep metrics and dashboard ports private.

The optional [monitoring Compose file](docker-compose.monitoring.yml) adds
Prometheus and Grafana on loopback ports 9090 and 3101. Start only the two
monitoring containers alongside the hardened stack. Set an independent admin
password through `SHOP_GRAFANA_ADMIN_PASSWORD` before starting it.

```powershell
docker compose -p ecommerce-platform --env-file .env --env-file .local-backups/security-tools/.env.local-security -f docker-compose.yml -f docker-compose.secure.yml -f docker-compose.monitoring.yml up -d --no-deps prometheus grafana
```

Prometheus retains up to three days or 256 MB of metrics. Grafana provisions a
local dashboard with request latency, errors, database latency, Redis hit rate,
notification processing and service resource usage. The monitoring profile can
be left stopped on memory-constrained machines. When installing service
dependencies outside Docker, install `requirements-observability.txt` alongside
the normal requirements for Product and Notification Services.
