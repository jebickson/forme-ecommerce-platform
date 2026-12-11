# Isolated load testing

Use Windows with Docker Desktop and Python 3.12. The runner needs the existing
`shop-ci/*-service:local` images. `.github/workflows/ci.yml` builds these from
the eight service Dockerfiles. Use the matching local image versions when
comparing runs. The Locust image builds separately with pinned Python tools.

```powershell
$Lab = 'shop-load-laptop'
python infrastructure/load-testing/runner.py $Lab validate
python infrastructure/load-testing/runner.py $Lab start
python infrastructure/load-testing/runner.py $Lab run --profile load --seconds 60 --label first
python infrastructure/load-testing/runner.py $Lab stop
```

The project name must begin with `shop-load-` and be unused. Use `validate` to
check the rendered Compose model before creating a project. `stop` preserves
the lab volumes and reports. Start a differently named lab for a clean fixture.
The isolated Docker bridge has no external route for the services. The runner
creates fresh environment variables and never reads the main `.env`, auth
states or backup repositories. Razorpay uses the existing CI transport stub
with the real signature verifier and Mailpit receives fixture email. The lab
does not reach any real email, payment, or cloud backup destination.

## Profiles and reports

| Profile | Workload |
| --- | --- |
| `baseline` | 10 users |
| `load` | 10, 50 and 100 users in successive plateaus |
| `stress` / `capacity` | Same initial sequence, with guarded 250 and 500 steps when explicitly enabled |
| `spike` | 10, 100, then 10 users, with rapid spawning at each step |
| `endurance` | 50 users for an hour by default. Override `--seconds` to smoke-test the profile. |
| `recovery` | 10, 100, then a 10-user recovery probe, subject to the resource safety gates |

Start with a 60-second profile. Add `--allow-high` for the 250/500 steps only
when the prior plateau passed latency, error, isolation and data-integrity
checks, host memory headroom is at least 1.8 GiB, and CPU/DB capacity permits.
Spikes are separate stages with monitoring between them. Recovery time
reports include the health wait and final probe. The workload stops if health,
host memory, storage, CPU, database connection use or broker backlog crosses
the guard thresholds. The headless runner provides the resource watchdog.
The optional manual dashboard limits interactive runs to 25 users and five
spawns per second. Run interactive and headless tests separately.

Customers register synthetic accounts and browse the catalog, search with
filters and sorting, read reviews and product ratings, manage wishlist and
cart, submit checkout and simulated payment, open order and shipment history,
create support tickets, read notifications and subscribe to a sold-out item.
Administrators exercise dashboard data endpoints, analytics, product changes,
inventory adjustments, orders and support. These are service API workloads.
Browser page rendering requires a separate browser benchmark. See [PERFORMANCE.md](PERFORMANCE.md).

HTML and CSV come from Locust. JSON adds per-group latency, success and failure
counts, Docker samples, PostgreSQL connections, Redis hit ratio, RabbitMQ
depth and notification event age measured from real application counters.
The checkout deliberately repeats order and payment requests and checks
foreign access. The runner also checks persisted duplicate order/payment
identifiers and negative stock. Recognition as sustainable requires a full
plateau, under 1% failures, p95 under 500 ms for catalog reads and under 1 s
for ordinary authenticated operations, and observed security/idempotency
checks. Aggregate latency includes unsuccessful requests. Catalog and
authenticated percentiles use successful responses only.

Reports are written to `.local-backups/load-testing/PROJECT/reports`. Fixture
configuration stays outside that directory. Keep the whole lab folder out of
Git. Copy reports individually when sharing them. Product search and login
rate limits remain active. A single local generator can encounter them before
backend resources saturate. The report includes HTTP 429 in the failure count.

## Dashboards

```powershell
python infrastructure/load-testing/runner.py $Lab web
python infrastructure/load-testing/runner.py $Lab monitoring
```

Locust is at `http://127.0.0.1:18089`, isolated Prometheus is at
`http://127.0.0.1:19091`, and isolated Grafana is at `http://127.0.0.1:13091`.
Grafana uses user `admin` and the generated `SHOP_LOAD_GRAFANA_PASSWORD` in
the private lab environment file. The provisioned **Isolated load testing**
dashboard reuses the existing application metrics and adds Locust workload
and isolated container metrics. Keep both optional dashboards off for
measurement on a memory-constrained machine unless live visualization is needed.

## Verification and troubleshooting

```powershell
python -m unittest discover -s infrastructure/load-testing -p 'test_*.py'
```

If startup fails, inspect status only for the named load project. A low-RAM
refusal is a safety result. Leave the main stack intact and free memory
before retrying. Use a new project name after a partial startup. Keep the
headless runner separate from scheduled backups and other high-load workloads
when collecting comparative measurements.

### Local acceptance run

The initial Windows memory check found **732 MiB** available. A subsequent
isolated startup reached healthy PostgreSQL, Redis and RabbitMQ containers,
but headroom later fell to **619 MiB**, below the 650 MiB startup stop
threshold. The runner stopped only the load project. The full lab now
requires at least 1,500 MiB free before startup. Neither the database
recovery volumes nor the main deployment was stopped for this test.

No platform latency, throughput, or sustainable concurrency is reported
from that attempt. The bottleneck observed was host memory headroom during
startup. Add 10-user results first once the full isolated environment is
healthy. Compare the 50- and 100-user stages only if the safety checks pass.

Six runner safety tests and 17 focused Payment and Product Service
regressions passed. Locust discovered both workload roles, the rendered
Compose model passed isolation validation, and frontend lint and TypeScript
passed. The last check found 793 MiB of available RAM, below the safety
threshold for both the full lab and the frontend production build. Live
dashboard and benchmark report generation remain to be verified.
