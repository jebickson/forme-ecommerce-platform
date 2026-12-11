# API reference

These specifications describe direct FastAPI endpoints. Browser integrations
use the storefront's separate Next.js `/api` layer and its same-origin
cookies. Direct service requests use `Authorization: Bearer …` on endpoints
that require an access token. Login is form encoded. Registration and most
other request payloads are JSON. A refresh token is exchanged through User
Service and cannot be used as an access bearer.

The individual specifications document required headers and input bounds,
filters, sorting, and pagination. Prefer `offset` and `limit` where declared
and respect the route's maximum limit. FastAPI validation commonly returns
422. Authentication and ownership can cause 401, 403 or a scoped 404. A
409 can mean a conflict with current inventory or the original idempotent
request. A 429 requires slowing down. Backend dependency failures may return
503. Handlers that delegate to another layer can return additional errors.

User login permits 500 attempts per source, 40 per account and 10 per
source/account pair in 15 minutes. Password reset requests use separate
source and email counters, with a generic response for unknown or throttled
email addresses. Product search allows 90 requests per client and minute
when its Redis limiter is available. Examples use fictional data.

| Service | Responsibilities |
| --- | --- |
| [User](user.md) | Authentication, customer profile, wishlist and recovery |
| [Product](product.md) | Catalog, search, reviews, stock and recommendations |
| [Cart](cart.md) | Authenticated cart and current quantity checks |
| [Order](order.md) | Addresses, checkout, orders, coupons, returns and invoices |
| [Payment](payment.md) | Checkout preparation, history and provider verification |
| [Delivery](delivery.md) | Customer shipment tracking |
| [Notification](notification.md) | Customer inbox and unread counts |
| [Support](support.md) | Tickets, messages, attachments and FAQ |

## Isolated Postman testing

Import the [isolated local environment](collections/isolated.postman_environment.json)
and the collection linked from each service. The template points to the
existing isolated security fixture's loopback service ports, 18201–18208.
Register and log in to a synthetic account in that isolated project. Set
secret variables locally and mark them sensitive. The login and refresh
examples store returned tokens in the selected environment. Set a fixture
product, address or order ID when requested. Set `allowFixtureWrites=true`
only for isolated fixture writes. The collections skip other origins and
skip writes by default. They contain no provider payment trigger and do not
automatically run. Clear token values before sharing any saved environment.

## Protected service reference

Swagger UI, ReDoc and raw OpenAPI are disabled by default on all eight
services. The optional Compose override `docker-compose.api-docs.yml` serves
all three on the direct backend port using local assets and a dedicated
documentation password. Share it only with authorized developers. Enabling
the reference does not grant access to API operations. Keep service ports
on loopback. The documentation credentials are separate from storefront
credentials. Swagger is read-only and its external validator is disabled.

Prepare the local assets without contacting a running service:

```powershell
python infrastructure/api-docs/prepare.py assets
```

In an isolated fixture environment with unused direct service ports, generate
a dedicated password without printing it. Use an already provisioned CI-only
fixture environment file and the locally built `shop-ci/*-service:local`
images. Keep the unique project name and fixture overlays:

```powershell
$env:SHOP_API_DOCS_PASSWORD = python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose -p shop-api-docs-local --env-file $FixtureEnv `
  -f docker-compose.yml -f frontend/tests/security-e2e.compose.yml `
  -f infrastructure/ci/compose.yml -f docker-compose.api-docs.yml up -d --no-build --wait
```

Authenticate as `docs` at `/docs`, `/redoc` or `/openapi.json` on each
fixture port. For example, Product Swagger UI is at
[127.0.0.1:18202/docs](http://127.0.0.1:18202/docs). This is optional for
the static website. Stop the named fixture project when finished using the
same Compose options with `stop`.

For a local developer bundle containing restricted operations, first build
the eight existing `shop-ci/*-service:local` images using the CI Bake plan.
Then run:

```powershell
python infrastructure/api-docs/generate.py --private
python infrastructure/api-docs/prepare.py private
```

The offline contracts and administrator collection stay in
`.local-backups/documentation-private`. The website and GitHub build use the
customer reference only. Full exports must stay in an authorized developer
workspace.
