# JebicksonShop architecture

JebicksonShop is a Next.js storefront backed by eight FastAPI services. This
document describes the repository configuration. Local deployment state can
lag source changes, especially broker recovery and circuit-breaker changes.

## Platform and communication

```mermaid
flowchart LR
    Browser --> Edge[Local Caddy HTTPS]
    Edge --> Shop[Next.js storefront and admin]
    Edge --> Chat[Support WebSocket]
    Shop --> User[User]
    Shop --> Product[Product]
    Shop --> Cart[Cart]
    Shop --> Order[Order]
    Shop --> Payment[Payment]
    Shop --> Delivery[Delivery]
    Shop --> Notification[Notification]
    Shop --> Support[Support]
    Chat --> Support
    Payment --> Razorpay[Razorpay]
    Notification --> Email[Mailpit or configured email provider]
    Order --> Product
    Order --> Cart
    Payment --> Order
```

The frontend's `/api` handlers have their own contracts, cookie handling and
origin checks. The OpenAPI exports describe the direct FastAPI services.
Internal calls use configured service URLs and scoped tokens. Customer and
admin identity still goes through the backend session and ownership checks.

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Next.js route handler
    participant S as Domain service
    participant U as User Service
    B->>F: Same-origin request with session cookie
    F->>S: Domain request with access bearer when required
    S->>U: Verify access session
    U-->>S: Active session or rejection
    S-->>F: Domain result or explicit error
    F-->>B: Frontend API response
```

## PostgreSQL and Redis ownership

```mermaid
flowchart TB
    User --> Users[(users_db)]
    Product --> Products[(products_db)]
    Cart --> Redis[(Redis cart state)]
    Order --> Orders[(orders_db)]
    Payment --> Payments[(payments_db)]
    Delivery --> DeliveryDB[(delivery_db)]
    Notification --> Notifications[(notifications_db)]
    Support --> SupportDB[(support_db)]
```

Each PostgreSQL service owns its tables and Alembic revision history. There
are seven PostgreSQL databases because Cart stores its state in Redis. Cross-
service identities are domain references and are reconciled through APIs or
events. They have no cross-database foreign keys. Order tracks immutable
address, item and pricing snapshots. Support attachments and invoices also
have private file volumes. Physical data models are available in the generated
database reference.

```mermaid
flowchart LR
    User[User rate limits] --> Redis[(Redis)]
    Cart[Cart state] --> Redis
    Product[Catalog and recommendation cache] --> Redis
    Support[Chat channels] --> Redis
    Product -->|cache miss or safe fallback| PG[(Product PostgreSQL)]
```

Catalog revisions invalidate price and availability caches after commits.
Redis is authoritative for active cart data. A Redis outage can leave a
public catalog read available while cart storage or chat fan-out is impaired.

## Event routing

```mermaid
flowchart LR
    Transaction --> Outbox[(Domain outbox row)]
    Outbox --> Publisher[Publisher confirms]
    Publisher --> Domain[Domain topic exchange]
    Domain --> Notification[Notification consumer]
    Publisher --> Completed[Payment completed direct exchange]
    Completed --> Delivery[Delivery consumer]
    Notification --> Retry[Delayed retry queues]
    Delivery --> Retry
    Retry --> DLQ[Dead-letter queues after exhaustion]
```

Publishers may deliver an event again after a lost acknowledgement. Consumers
use original event identifiers and database constraints to avoid duplicate
effects. Queue definitions alone do not contain buffered messages. See
[RESILIENCE.md](RESILIENCE.md) for retry, dead-letter handling and rollout.

## Registration, login and session lifecycle

```mermaid
sequenceDiagram
    participant B as Customer browser
    participant F as Storefront
    participant U as User Service
    participant DB as User PostgreSQL
    B->>F: Register fictional account details
    F->>U: Validate registration
    U->>DB: Store account and password verifier
    B->>F: Sign in
    F->>U: Validate password and applicable MFA
    U->>DB: Persist session
    U-->>F: Access and refresh tokens
    F-->>B: Set storefront session cookies
```

```mermaid
stateDiagram-v2
    [*] --> SignedOut
    SignedOut --> Active: Successful login
    Active --> Active: Access check and refresh rotation
    Active --> Revoked: Logout or password reset
    Active --> Expired: Session deadline
    Revoked --> SignedOut
    Expired --> SignedOut
```

Hardened deployments use RS256 verification. User Service owns session state,
refresh rotation, password recovery and MFA. Admin UUID and support role checks
are performed server-side. See [SECURITY.md](SECURITY.md).

## Shopping cart and checkout

```mermaid
sequenceDiagram
    participant B as Customer
    participant C as Cart Service
    participant O as Order Service
    participant P as Product Service
    B->>C: Add item and validate current quantity
    B->>O: Checkout with address and idempotency key
    O->>C: Read authenticated cart
    O->>P: Read current products and stock
    O->>O: Validate owner and coupon and record pending order
    O->>P: Reserve inventory using order reservation ID
    P-->>O: Reservation outcome
    O-->>B: Pending payment or explicit failure
```

```mermaid
flowchart LR
    Reserve[Lock inventory and reserve] --> Pending[Reserved]
    Pending -->|confirmed payment| Committed[Commit stock]
    Pending -->|expired or eligible cancellation| Release[Release once]
    Committed -->|approved restockable receipt| Returned[Record return and restore stock]
```

## Payment, orders and delivery

```mermaid
sequenceDiagram
    participant B as Customer
    participant P as Payment Service
    participant R as Razorpay
    participant O as Order Service
    B->>P: Prepare checkout using order ID
    P->>O: Read owned order and discounted amount
    P->>R: Create provider checkout order
    R-->>B: Provider checkout result
    B->>P: Submit signed payment result
    R->>P: Signed webhook
    P->>P: Verify signature and deduplicate
    P->>R: Verify captured payment and amount
    P->>O: Confirm captured payment
    O-->>P: Confirm paid order and inventory commit
```

```mermaid
flowchart LR
    Pending[Reservation pending] --> Payment[Pending payment]
    Payment --> Paid[Paid order]
    Payment --> Cancelled[Eligible cancellation or expiration]
    Paid --> Outbox[Payment completion event]
    Outbox --> Processing[Shipment processing]
    Processing --> Transit[Shipment in progress]
    Transit --> Delivered[Delivery confirmed]
    Delivered --> Returns[Eligible returns and refund reconciliation]
```

Payment history uses verified provider references. Email, invoice generation
and tracking are separate asynchronous effects. The UI distinguishes a
temporary outage from a confirmed provider or shipment state.

## Notifications and support

```mermaid
flowchart LR
    Domain[Committed domain event] --> Inbox[Notification Service]
    Inbox --> User[Resolve registered recipient and permissions]
    User --> Store[(In-app notification and delivery state)]
    Store --> Bell[Storefront notification polling]
    Store --> Provider[Configured provider or Mailpit]
    Provider --> Acceptance[Provider acceptance]
    Acceptance --> Delivery[Delivery confirmation when recorded]
```

```mermaid
sequenceDiagram
    participant C as Customer
    participant S as Support Service
    participant DB as Support PostgreSQL
    participant A as Authorized agent
    C->>S: Create owned ticket
    S->>DB: Commit ticket and notification outbox
    A->>S: Submit authorized reply over HTTP
    S->>DB: Commit message and event
    S-->>C: Redis fan-out over authenticated WebSocket
    C->>S: Reload missed messages over HTTP if needed
```

Support uses private attachments and keeps internal notes outside the
customer-visible history and notification payloads.

## Backups and observability

```mermaid
flowchart LR
    DB[(Domain databases)] --> Local[Verified encrypted local Restic backup]
    Files[Private files and broker state] --> Local
    Local --> Filter[Credential-filtered recovery archive]
    Filter --> Drive[Approved private encrypted Drive repository]
    Local --> Restore[Isolated restore]
    Drive --> Restore
```

```mermaid
flowchart LR
    Services --> Prom[Prometheus metrics]
    Docker[Docker and broker signals] --> Prom
    Prom --> Grafana
    Prom --> Alertmanager
    Services --> Alloy[Opt-in Alloy collection]
    Alloy --> Loki
    Services --> Jaeger[Sampled traces]
    Prom --> Health[Protected system health]
```

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open: Failure threshold reached
    Open --> HalfOpen: Cooldown and eligible probe
    HalfOpen --> Closed: Healthy reply
    HalfOpen --> Open: Failure or probe cancellation
```

The circuit breaker is process-local, and one host remains a single point
of failure. Recorded recovery and load-test boundaries are in
[DISASTER_RECOVERY.md](DISASTER_RECOVERY.md), [MONITORING.md](MONITORING.md),
[LOAD_TESTING.md](LOAD_TESTING.md) and [RESILIENCE.md](RESILIENCE.md).

## CI, releases and deployment

```mermaid
flowchart LR
    Pull[Push or pull request] --> Matrix[Backend test matrix]
    Pull --> UI[Frontend and integration checks]
    Pull --> Security[Security checks]
    Pull --> Docs[Documentation validation]
    UI --> Images[Versioned image build and scanning]
    Images --> Rehearsal[Manual deployment rehearsal]
    Rehearsal --> Release[Separately authorized release]
```

Deployment rehearsal validates migrations and recovery. Public release and
hosting remain opt-in. See [CICD.md](CICD.md).
