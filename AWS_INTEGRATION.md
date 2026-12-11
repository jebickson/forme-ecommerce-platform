# Integrate the existing JebicksonShop EC2 deployment

For reviewed application updates after the existing cloud configuration is in place, see [Approved EC2 deployments](EC2_CICD.md).

Target project `shop-cloud-jebickson`. Storefront `https://3-26-206-124.sslip.io`. Run the Ubuntu commands from the same repository directory and under the same Docker account used by the current deployment. Apply these files through your approved source-transfer process before running the commands below. Keep the same Compose project and its existing state directory. The integration procedure uses the current volumes and does not provision AWS resources.

## Diagnosis

The public storefront and catalog returned HTTP 200. An unfiltered `/api/products?limit=1` reported `total: 0`, the categories response was empty, and suggestions for `lamp` were empty. The browser is receiving an empty backend catalog. Repository bootstrap runs Alembic and provisions restricted database roles. It never calls the Product Service seed. The checked-in seed provides six categories and 36 products. Product visibility also depends on active and published flags. The private PostgreSQL counts must be checked on the instance using the command below to distinguish empty tables from unpublished stock or misrouting.

The default cloud model deliberately sets the offline Razorpay fixture, Mailpit and an internal application network. The previous optional Razorpay overlay gave Payment Service direct egress and the default validator rejected it. The integration modes now use a private allowlisted CONNECT proxy, validate the selected providers, and expose a single signed webhook path only for Razorpay Test Mode. The Product and backend ports remain private. Each PostgreSQL service explicitly resets inherited host ports.

## 1. Validate the current project and take a backup

```bash
set -euo pipefail
umask 077
P=shop-cloud-jebickson
ORIGIN=https://3-26-206-124.sslip.io
STATE="$PWD/.local-backups/cloud-deployment/$P"
test -f "$STATE/bootstrapped"
test -f "$STATE/stack.env"
test -f "$STATE/security.env"
test -f "$STATE/backup.json"
BASE=(docker compose -p "$P" --env-file "$STATE/stack.env" --env-file "$STATE/security.env"
      -f docker-compose.yml -f docker-compose.secure.yml -f docker-compose.cloud.yml)
python3 infrastructure/cloud/manage.py "$P" --ec2 validate
"${BASE[@]}" ps
free -m
df -h "$PWD"
docker system df
python3 infrastructure/cloud/manage.py "$P" --ec2 check-memory
```

The explicit Linux EC2 mode supports the reported 7,775 MiB of physical RAM with a 7,600 MiB admission floor. It still needs at least 2,400 MiB available host RAM and 7,000 MiB allocated to Docker. Builds require 2,500 MiB available. The 4 GiB swap is a transient buffer and is excluded from those checks. Both providers together add one 96 MiB capped proxy to the 6,528 MiB Compose model. With about 38 GiB storage, build only the proxy for these changes and check actual free disk before a backup or build. Leave optional monitoring off during the change.

```bash
for s in user product order payment delivery notification support; do
  "${BASE[@]}" exec -T "$s-service" alembic current --check-heads
done
python3 infrastructure/cloud/manage.py "$P" backup-init
python3 infrastructure/backup/backup.py --config "$STATE/backup.json" backup db
python3 infrastructure/backup/backup.py --config "$STATE/backup.json" check
python3 infrastructure/backup/backup.py --config "$STATE/backup.json" list
```

If any revision check fails, stop here. Take a verified backup and handle the affected schema using the runbook's backup-aware migration before upgrading that service. This integration adds no schema revision. Keep existing cloud backup credentials and the Restic password private. Workstation Google Drive settings are separate. [Backup runbook](BACKUP.md)

## 2. Check and populate the catalog

The command below runs the checked-in utility with the existing Product image and restricted database connection. The mounts supply the updated catalog tooling without a service rebuild.

```bash
CAT=("${BASE[@]}" run --rm --no-deps -T
     --volume "$PWD/services/product-service/app/catalog_transfer.py:/app/catalog_transfer.py:ro"
     --volume "$PWD/services/product-service/app/seed.py:/app/app/seed.py:ro"
     --entrypoint python)
"${CAT[@]}" product-service /app/catalog_transfer.py status
curl -fsS "$ORIGIN/api/products?limit=1" | python3 -c 'import json,sys; print(json.load(sys.stdin)["total"])'
curl -fsS "$ORIGIN/api/categories" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'
```

Choose one catalog source. For the bundled collection, run:

```bash
curl -fsS -o /dev/null "$ORIGIN/product-images/furniture.jpg"
"${CAT[@]}" product-service /app/catalog_transfer.py seed --origin "$ORIGIN"
"${CAT[@]}" product-service /app/catalog_transfer.py status
```

For your own catalog, export only category and product JSON from an approved source environment. The same tool's `export` command writes only IDs, category relationships, descriptions, SKU, prices, visible/active flags, stock, stock threshold, images, tags and attributes. Run that command against the source Product database and redirect its output to a private file. Transfer only that reviewed catalog file over your existing SSH connection. Review descriptions, tags, attributes and asset paths for private information before transfer. Inventory reservations and customer data are outside this export. Reconcile on-hand stock before enabling sales across two deployments.

```bash
# On EC2 after transferring the reviewed catalog JSON to the private state directory
chmod 600 "$STATE/catalog.json"
IMPORT=("${CAT[@]}" --volume "$STATE/catalog.json:/tmp/catalog.json:ro" product-service
        /app/catalog_transfer.py import /tmp/catalog.json --origin "$ORIGIN")
"${IMPORT[@]}"
# Apply only after reviewing the reported insert counts
"${IMPORT[@]}" --apply
"${IMPORT[@]}"
"${CAT[@]}" product-service /app/catalog_transfer.py status
```

The importer inserts new rows in one transaction and preserves existing destination categories and SKUs. It remaps category references to an existing destination category with the same name, preserves source IDs for newly inserted rows, and refuses conflicting identity assignments. Its default previews insert counts. It will not replace existing pricing or stock. New bundled image references use the public HTTPS origin. For custom image files, verify approved HTTPS asset URLs or include the reviewed static assets in a targeted frontend build. The utility moves image metadata. Existing uploads require their own reviewed transfer. Public suggestions may need a short cache expiry after importing. Check images, unfiltered results, category filtering and search before provider activation.

## 3. Prepare admin access

Sign in as your own cloud account via the storefront. Read your own UUID from the signed-in response to `GET /api/auth/me` in browser DevTools. Add that UUID to the existing `ADMIN_USER_IDS` setting in the private `stack.env` file, keeping any other approved administrator IDs. Refresh the affected services only after validating the Compose model and confirming available RAM. Existing images can be reused.

```bash
chmod 600 "$STATE/stack.env"
nano "$STATE/stack.env"
"${BASE[@]}" config --quiet
for s in user product order payment delivery notification support; do
  "${BASE[@]}" up -d --no-deps --no-build --wait "$s-service"
done
"${BASE[@]}" up -d --no-deps --no-build --wait frontend
```

Verify Administrator MFA and confirm an ordinary session receives a rejection on the admin API before enabling providers.

## 4. Enable approved providers

The optional mode flags can be used separately. Leave both off for the demonstration configuration. Check the instance firewall and security group. Storefront traffic should only reach Caddy on TCP 80 and 443. Keep SSH limited to administrator addresses. Do not open database, broker, application, or proxy ports.

In Brevo, verify a sender and authenticate a domain you control. The public sslip.io TLS hostname can be used in reset links. Its certificate alone does not grant control of sender DNS. Check the provider dashboard for authenticated status before enabling email and keep any initial smoke recipient within your explicit approval. The optional test recipient setting restricts app delivery to that configured address. Remove it only after approving general sending. Existing outbox items may be processed when workers restart, so inspect the current email queue and complete or defer old demo work before switching. [Brevo sender authentication](https://help.brevo.com/hc/en-us/articles/12163873383186-Authenticate-your-domain-with-Brevo-Brevo-code-DKIM-DMARC)

In the Razorpay dashboard choose **Test Mode** and obtain the matching test key and secret. Set a separate webhook signing secret of at least 24 characters. Register **`https://3-26-206-124.sslip.io/webhooks/razorpay`** for `payment.captured`, `payment.failed`, `refund.created`, `refund.processed` and `refund.failed` in Test Mode. Existing application code verifies the raw signed body and checks duplicates. Finish pending simulated checkout attempts before switching. [Razorpay webhook validation](https://github.com/razorpay/markdown-docs/blob/master/webhooks/validate-test.md)

```bash
if [ ! -e "$STATE/integrations.env" ]; then install -m 600 /dev/null "$STATE/integrations.env"; fi
chmod 600 "$STATE/integrations.env"
nano "$STATE/integrations.env"
```

Enter only the applicable keys below, with the values filled privately. Use plain, single-line values. Keep the file outside Git and out of workflow artifacts.

```dotenv
CLOUD_BREVO_API_KEY=
CLOUD_BREVO_SENDER_EMAIL=
CLOUD_BREVO_TEST_RECIPIENT=
CLOUD_RAZORPAY_TEST_KEY_ID=
CLOUD_RAZORPAY_TEST_KEY_SECRET=
CLOUD_RAZORPAY_TEST_WEBHOOK_SECRET=
```

```bash
FLAGS=(--ec2 --brevo --razorpay-test) # Remove either provider flag if it is not yet approved
python3 infrastructure/cloud/manage.py "$P" "${FLAGS[@]}" validate
python3 infrastructure/cloud/manage.py "$P" "${FLAGS[@]}" build provider-proxy
python3 infrastructure/cloud/manage.py "$P" "${FLAGS[@]}" apply-integrations --confirm "INTEGRATE $P"
"${BASE[@]}" ps
```

The command uses existing application images and only reconciles the proxy, Notification Service, Payment Service and Caddy. Provider clients connect through an internal network. The proxy allows CONNECT to the two approved provider API hostnames on port 443. Caddy limits inbound webhook bodies and forwards only the Test Mode endpoint. No new AWS service or public provider port is involved. Keep `integrations.env` in your approved secret storage. The existing database backup does not capture the provider credentials.

## 5. Verify and roll back if needed

Check public catalog/search and private service health. Test registration/login, wishlist, cart, reviews, and support with synthetic accounts. Confirm ordinary accounts fail admin authorization. With specific approval, request a reset for your nominated test inbox and confirm its link uses the public origin. Use only a Razorpay Test Mode payment on a synthetic order and verify order state, matching provider event, and invoice or notification behavior. Validate shopper and staff support views. Local GitHub full-stack CI remains the automated regression path. It uses Mailpit and mocked payments.

```bash
curl -fsS -o /dev/null "$ORIGIN/"
curl -fsS "$ORIGIN/api/products?limit=1" | python3 -c 'import json,sys; print(json.load(sys.stdin)["total"])'
"${BASE[@]}" ps
# After approval to change provider mode and once outstanding test transactions are reconciled
python3 infrastructure/cloud/manage.py "$P" --ec2 apply-integrations --confirm "INTEGRATE $P"
```

With no provider flags the last command restores Mailpit and the simulated gateway, disables webhook ingress and stops the proxy. It preserves all data. The catalog import intentionally has no destructive undo. Hide reviewed suspect SKUs through the admin interface if needed. For database recovery use a separate restore project and verify the snapshot before planning any cutover. Keep the private settings and original image digests during rollout. No change is automatic.

## Verification performed before rollout

The four cloud Compose modes and the ordinary local Compose model passed with fixture settings. Eleven cloud management tests passed, including rejection of live payment keys, approval gating and the EC2 memory profile. Caddy configuration validation passed in both modes. A loopback upstream test confirmed the exact POST route was forwarded only when enabled. GET and other webhook paths remained closed. Catalog fixture checks covered dry-run, duplicate-free replay, stock preservation, category hierarchy, asset rewriting and bundled seed reruns. All 17 Payment tests and 49 Notification tests passed. The Notification test requiring external fixtures was skipped. The three browser-origin and cookie-policy tests passed. No tests used EC2 credentials, altered the deployed catalog or contacted either provider. The proxy image, PostgreSQL import and authenticated application workflows still require verification during the approved rollout.
