# Service resilience

This deployment runs on one computer. It can tolerate several dependency
failures while the host is running. It still has one host, one database server
per domain, one Redis instance and one RabbitMQ node.

## HTTP calls

`infrastructure/resilience/shop_resilience.py` protects outbound service calls
without adding a container or persistent store. Each caller process keeps a
circuit per named dependency. Three consecutive failures open it by default.
While open, requests fail quickly. After the cooldown, one read probes the
dependency. If the first arriving request is a write, a credential-free
`GET /health` probes the dependency before the original write gets a single
attempt. A successful probe closes the circuit. A failed probe reopens it.
Late responses from an earlier circuit state cannot close a newer circuit.

| Compose environment setting | Default | Behavior |
| --- | ---: | --- |
| `RESILIENCE_FAILURE_THRESHOLD` | 3 | Consecutive upstream failures. HTTP 5xx and network errors count. An exhausted local pool and a cancelled caller do not. |
| `RESILIENCE_OPEN_SECONDS` | 10 | Cooldown before a single half-open probe on demand. |
| `RESILIENCE_DEADLINE_SECONDS` | 6 | Total outbound deadline in seconds. A shorter existing HTTP read timeout takes precedence. |
| `RESILIENCE_READ_RETRIES` | 1 | Extra attempts for buffered, bodyless GET or HEAD after selected network failures or HTTP 502, 503 or 504. Maximum 2. |

Retries use exponential backoff with jitter inside the same deadline. A
`Retry-After` longer than the remaining budget leaves the upstream response
intact. Authentication rejections and business conflicts pass through.
The HTTP client makes one attempt for a write. Persistent workflow recovery
uses the existing order, reservation, payment and refund idempotency keys.
The total budget applies per outbound call. It does not propagate across all
hops of a checkout. Razorpay, Brevo and Resend transports keep their existing
provider-specific handling.

## Dependencies and degraded behavior

| Service | Dependencies | Behavior during an outage |
| --- | --- | --- |
| User | PostgreSQL, Redis, RabbitMQ | Readiness checks PostgreSQL and Redis. Session and role checks fail closed when account data is unavailable. The outbox holds committed events during a broker outage. |
| Product | PostgreSQL, Redis, User, Order, RabbitMQ | Safe public catalog reads can bypass Redis and use PostgreSQL. Optional recommendation history can be absent while catalog routes remain available. Purchase verification still requires Order Service. |
| Cart | Redis, Product, User | Redis owns cart state. A Redis outage returns a temporary storage error. Product and session validation remain required. |
| Order | PostgreSQL, Cart, Product, User, RabbitMQ, Payment and Delivery | Orders and reservations retain their persisted reconciliation state. Notification processing runs asynchronously. The storefront shows temporary tracking unavailability when shipment status cannot be confirmed. |
| Payment | PostgreSQL, Order, User, RabbitMQ, Razorpay | Provider evidence, signatures and ownership checks remain required. Unconfirmed operations return an error or remain pending. Transport retries do not repeat a payment or refund write. |
| Delivery | PostgreSQL, RabbitMQ, User | The payment consumer acknowledges after commit. Duplicate events and a second event for an existing order reuse the existing shipment. |
| Notification | PostgreSQL, RabbitMQ, User, Order, email providers | Checkout does not wait for email. Event and delivery records retain their existing deduplication and retry behavior. |
| Support | PostgreSQL, Redis, User, Order, RabbitMQ | Chat is separate from shopping. Redis publication has a short deadline. The existing HTTP history, reconnect and polling paths can recover committed messages. |

Every application exposes `/livez` for process liveness and `/health` for
its readiness contract. Compose health checks retain `/health`. Docker
restarts on a nonzero application exit up to three times. Readiness failure
alone does not restart a process in a dependency outage. Uvicorn has a
20-second graceful shutdown window within Compose's 30-second grace period.
PostgreSQL pools continue to use `pool_pre_ping`. It replaces stale pooled
connections after recovery. An interrupted transaction still needs normal
rollback and workflow reconciliation.

## Broker interruption and recovery

Transactional outbox rows survive broker failures. Publishers require broker
confirms, treat unroutable mandatory deliveries as failures, and bound the
publish wait. A worker can publish and lose its connection before recording
publication. Consumers must therefore tolerate duplicates. Delivery delays
three retry attempts through a durable five-second retry queue, then sends
exhausted or malformed events to the delivery dead-letter queue. If the
durable transfer cannot be confirmed, the original is requeued after a short
pause. Notification retains its existing durable retry and dead-letter queues.

The original payment queue is preserved. New Delivery resources are
`forme.delivery.payment.recovery.v1`, `forme.delivery.payment.retry.v1`, and
`forme.delivery.payment.dead-letter.v1`. The hardened permission bootstrap
grants these resources to the Delivery service account. Apply those existing
bootstrap procedures before starting the rebuilt Delivery consumer on a
hardened deployment. Keep RabbitMQ credentials and persistence as described
in [SECURITY.md](SECURITY.md) and [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md).

When an incident occurs, open **Admin → System health**. Check the failing
dependency, last successful readiness check, circuit state, restarts and
recent HTTP 5xx/retry estimates. Use the existing Grafana **System health**
and **RabbitMQ** dashboards for history. Wait for a probe to close the
circuit, then verify the pending workflow through its normal authenticated
read endpoint. For checkout, use the original idempotency key after checking
the persisted state. Reconcile provider state before rerunning any operation
that could charge or refund money.

For a dead letter, record its queue and event ID, and inspect a redacted
copy in isolation. Check whether its shipment, payment or notification
side effect already exists. Fix the underlying dependency and verify the
event against its current schema and owner. Replay requires explicit
approval. After approval, preserve the original event ID and confirm one
targeted publish to the intended consumer before acknowledging the retained
message. Check deduplication and record the outcome. Leave ambiguous or
malformed messages in the dead-letter queue. The retry queues reuse the
existing RabbitMQ TTL/dead-letter mechanism. A single broker and local
disk do not protect against node or storage loss.

## Verification and deployment

No database migration or new dependency is required. Use the existing
Compose build command or CI Bake configuration. Standalone service builds
must supply the shared source directory explicitly:

```powershell
docker build --build-context resilience=./infrastructure/resilience --build-context api_docs=./infrastructure/api-docs -t shop-local/product-service services/product-service
```

For local service tests, add `infrastructure/resilience` and `infrastructure/api-docs` to `PYTHONPATH` from
the repository root, or use the existing CI backend command. For a Windows
shell running just the circuit tests with the required `httpx` available:

```powershell
python -m unittest discover -s infrastructure/resilience -p 'test_*.py'
```

The focused fault tests simulate connection failure, a slow upstream, a
cancelled request, concurrent half-open attempts, a lost reservation reply,
a database outage in an application readiness route, and a broker failure
while deferring a payment event. The observed mock slow-response deadline was
0.121 seconds with a 0.12-second test budget. The next successful write after
a 0.12-second test cooldown recovered in 0.147–0.148 seconds including the probe.
These are isolated test timings. Actual application recovery depends on the
production cooldown, pool state, broker and database availability, and when
the next eligible request arrives.

The focused suites passed 123 tests across the shared HTTP code, Product,
Delivery, Order, Payment, Notification and Support. Three tests requiring
live isolated dependencies were skipped. Frontend lint and TypeScript passed.
The production build was deferred with 993 MiB free against the 1,536 MiB
safety gate. The test run did not restart a Docker service, interrupt a live
database or broker, or exercise an authenticated admin browser session.

Apply the changes during an approved service rollout. Reuse the existing
backup-aware procedures for any unrelated database migration. The main
stack, scheduled encrypted cloud backup and existing archives remain
outside these tests. Multi-host availability remains future work. It needs
redundant ingress, replicated PostgreSQL with managed failover, quorum
RabbitMQ queues across independent nodes, Redis failover, shared private
storage, and tested cross-host recovery for each external integration.
