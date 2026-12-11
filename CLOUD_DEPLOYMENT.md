# Zero-cost deployment preparation

Checked on 10 December 2026. The prepared configuration operates on one
Linux VM behind one HTTPS origin. It keeps all eight FastAPI services, Next.js,
seven PostgreSQL services, Redis and RabbitMQ on a private Docker network.
Caddy is the only public ingress. The default checkout gateway is the existing
fixture and email stays in Mailpit. Start with synthetic records.

**Cost incurred for preparation is ₹0.** The cloud design has a conditional
₹0 monthly budget. It requires a free-only OCI tenancy, an eligible shape and
volumes within current entitlements, a free DNS name, and egress below the
free allowance. Availability, signup, future entitlements and commercial
provider fees are separate risks. There is no guaranteed free production
hosting capacity or uptime. Keep the loopback demonstration available.

## Verified provider limits

| Provider | Current scope | Decision |
| --- | --- | --- |
| Oracle Cloud Always Free | Up to **2 OCPUs and 12 GB RAM total** on Ampere A1 in the current free-only tenancy, **200 GB** combined boot/block storage and **five** volume backups across eligible volumes in the home region. India's price list shows the first **10 TB/month** egress from APAC free. Idle instances may be reclaimed. The separate 30-day trial credit is temporary. | Conditional fit for a synthetic, low-traffic single-host demonstration. Use an Always Free eligible ARM Linux image, keep the tenancy free-only and recheck allocation during signup. [Compute and storage](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [Trial](https://www.oracle.com/in/cloud/free/) · [India pricing](https://www.oracle.com/in/cloud/price-list/) |
| Vercel Hobby | Personal, noncommercial use only. Published inclusions include 100 GB Fast Data Transfer, 10 GB Fast Origin Transfer, 1 million function invocations and 4 active CPU hours. | Optional noncommercial frontend preview only. An external host cannot use the VM's private Docker addresses, and splitting the origin breaks the existing support cookie flow without a same-origin relay. [Plan](https://vercel.com/docs/plans/hobby) · [Fair use](https://vercel.com/docs/limits/fair-use-guidelines) |
| GitHub Actions | Standard hosted runners are free for public repositories. GitHub Free private repositories have 2,000 included minutes, 500 MB artifact storage and 10 GB cache allowance. Overages can incur charges on accounts able to bill. | New manual cloud checks run only on public repositories with standard runners; private repositories can run the same checks locally. [Billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) |
| GitHub Pages | Public GitHub Free repositories can publish static sites. The published size limit is 1 GB and the soft bandwidth limit is 100 GB/month. The terms exclude running an e-commerce site. | Only the separate, explicitly approved static documentation build is eligible. [Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) |
| Render | Free web instances can sleep and have ephemeral filesystems. Free PostgreSQL expires after 30 days. | Unsuitable for this persistent stack. [Render free tier](https://render.com/docs/free) |
| Google Cloud | The Free Tier requires a billing account and offers one eligible-region `e2-micro`, 30 GB of eligible disk, and 1 GB monthly eligible transfer for Compute Engine. | The VM is undersized for the platform and the billing model can incur charges. [Google Cloud Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features) |

Oracle capacity and prices can change. The published A1 sizing above is for
the **free-only tenancy**. Avoid older guides describing 4 OCPUs and 24 GB.
Review Oracle's account verification requirements before signing up. If any
step requires a charge, nonzero estimate, or paid account conversion, use the
local option. Budgets and alerts are visibility tools rather than a billing
block. Skip paid IP, load-balancer, DNS, managed database and storage add-ons.
Provider sandbox payment behavior, delivery email, taxes and operating costs
beyond the infrastructure quote have not been priced or enabled.

## Resource sizing and architecture verification

| Measurement or allocation | Result |
| --- | --- |
| Configured footprint | **20 containers and 6,528 MiB** combined hard memory limits. Includes 7 PostgreSQL containers, 8 backend apps, Redis, RabbitMQ, Mailpit, frontend and Caddy. Separate optional Prometheus/Grafana adds 576 MiB. |
| Historical measured local backend snapshot | Approximately **1,053 MiB** aggregate across the 18 backend and infrastructure containers, with roughly **16% of one core** in a single Docker sample. The sample excludes the frontend and public load. |
| Image storage | The 8 existing `amd64` CI service image sizes sum to **2,968,516,879 bytes** before shared-layer deductions, frontend or data. Plan a **100 GB** Always Free boot disk initially for the OS, Docker layers, build scratch, domain volumes and backup headroom. Confirm eligibility and free space in the tenancy. |
| Bandwidth sizing | The previous local frontend build has **2,078,113 bytes** across 61 static files. Budgeting a full copy per 10,000 cold visits is about **20.8 GB** of uncompressed static bytes. Add page/API bodies, media, WebSockets and backup transfers separately. This is a sizing example. No cloud traffic or sustainable load was measured. |
| ARM64 | The Node, Python, PostgreSQL, Redis, RabbitMQ, Mailpit and Caddy image tags returned ARM64 manifests. The frontend lockfile includes ARM64 native artifacts, including Sharp. The installed service images are `amd64`. Native ARM64 builds and service startup still require the guarded CI job or the target VM. |

Use **2 OCPUs and 12 GB RAM** if available, with one application worker per
service and sequential builds. The memory limits are admission planning
ceilings. They do not establish throughput or recovery times. The launcher
refuses full startup when the Docker engine has under 7,000 MiB, host RAM is
under 7,800 MiB, or available host RAM is under 2,400 MiB. A 3.48 GiB local
Docker allocation was observed, so a full local cloud-style startup was
held back. Existing load and failover limitations remain in
[LOAD_TESTING.md](LOAD_TESTING.md) and [RESILIENCE.md](RESILIENCE.md).

## Deployment checklist after explicit approval

1. In your OCI home region, confirm free-only tenancy status and eligible
   capacity before creating anything. Choose one `VM.Standard.A1.Flex`, two
   OCPUs, 12 GB RAM, an Always Free eligible Linux image, and a boot volume
   within the tenancy's free total. Stay off promotional-only shapes and
   paid account upgrades. If eligible capacity or free ingress IP service
   is unavailable, stop here and keep the local demonstration.
2. Configure the cloud network security group with inbound TCP 22 limited
   to your own IP and TCP 80/443 for approved visitors. Restrict SSH to keys.
   Keep PostgreSQL (5432), Redis (6379), RabbitMQ (5672/15672), service ports,
   and monitoring ports out of public rules. At the host firewall, check the
   actual Docker publications as well as firewall rules: Docker may publish
   ports independently of host filtering defaults.
3. A free DuckDNS hostname can point an A record to the eligible public IPv4.
   Leave AAAA unset unless IPv6 is explicitly configured and reachable. Caddy requests and renews the hostname's
   HTTPS certificate on public ports 80/443; keep its data volume. The demo
   uses an internal CA. A shared free DNS subdomain does not give ownership
   of a Brevo sender domain. The prior sender authentication issue is still
   unresolved. [DuckDNS](https://www.duckdns.org/spec.jsp) · [Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
4. Install Docker Engine with Compose **2.24.4+**, Node 22, Python 3.12 and
   Restic on the VM. Check out a reviewed repository revision at
   `~/JebicksonShop`. Provision generated configuration locally on the VM;
   do not copy the workstation `.env` or backup credentials.

```bash
cd ~/JebicksonShop
python3 infrastructure/cloud/manage.py shop-cloud-preview init --host your-approved-name.duckdns.org
python3 infrastructure/cloud/manage.py shop-cloud-preview validate
python3 infrastructure/cloud/manage.py shop-cloud-preview build
python3 infrastructure/cloud/manage.py shop-cloud-preview bootstrap
```

`init` creates `stack.env`, `security.env`, a separate Restic password and
`backup.json` in `.local-backups/cloud-deployment/shop-cloud-preview/`.
The same-origin URL, TLS issuer, binding and project role are generated from
the chosen mode. Each app uses its own restricted database/broker role and
scoped tokens from the existing security bootstrap. Bootstrap runs Alembic
only for fresh volumes. After bootstrap, the public start requires an
explicit, matching confirmation:

```bash
python3 infrastructure/cloud/manage.py shop-cloud-preview start --confirm 'PUBLISH shop-cloud-preview'
```

The launcher validates the rendered model, waits for private services to
be healthy and starts Caddy last. Check `https://your-approved-name.duckdns.org/login`
and test a fictional account. Set `ADMIN_USER_IDS` and `SUPPORT_AGENT_USER_IDS`
in the generated stack environment only for verified synthetic identities.
Verify unauthenticated admin requests are denied and `/internal`, `/docs`,
and `/metrics` are blocked at ingress. No direct backend admin ports are exposed.

### Local-hosted alternative

Use the same isolated model over loopback. No public DNS, provider account or
subscription is needed. The original project remains untouched.

```powershell
python infrastructure/cloud/manage.py shop-demo-preview init
python infrastructure/cloud/manage.py shop-demo-preview validate
python infrastructure/cloud/manage.py shop-demo-preview build
python infrastructure/cloud/manage.py shop-demo-preview bootstrap
python infrastructure/cloud/manage.py shop-demo-preview start
```

Open `https://localhost:3444/login` after trusting this demo Caddy CA locally.
At the measured 3.48 GiB Docker configuration, leave the memory gate in place.
Use the existing authenticated local storefront when healthy, or the local
[documentation preview](docs/getting-started.md) while the larger synthetic
stack remains blocked. Stop only the selected demo project with the same
command and the `stop` action. It preserves the project's volumes.

## Frontend, payments and optional monitoring

The Next.js standalone image runs one Node process. It reaches FastAPI using
server-only variables and Docker DNS. Caddy routes support WebSockets on
the storefront origin. Cookies remain host-only, Secure, HttpOnly and
SameSite=Lax. The existing nonce CSP, request-origin checks, auth checks
and backend rate limiting remain active. The cloud settings preserve the
storefront UI.

`frontend/vercel.json` and `infrastructure/cloud/vercel.env.example` are a
noncommercial preview scaffold. Choose root directory `frontend` if an
eligible, separately approved preview is ever arranged. Configure only
server-side approved API addresses and the exact `APP_ORIGIN`. Vercel cannot
resolve private Docker names. A restricted server-to-server gateway and a
same-origin WebSocket relay would need separate testing. A host-only cookie
does not authenticate a socket on another hostname. Leave the Vercel preview
unlinked until these prerequisites and Hobby eligibility are satisfied.

The launcher defaults to the offline CI Razorpay fixture. This exercises
checkout APIs with synthetic transactions and is not an externally hosted
Razorpay checkout page. The optional `docker-compose.cloud-razorpay-test.yml`
is for a separately approved Test Mode provider check only. When explicitly
applied to the approved cloud project after the base files, it grants egress
only to Payment Service and requires matching `CLOUD_RAZORPAY_TEST_KEY_ID`
and `CLOUD_RAZORPAY_TEST_KEY_SECRET` from a private env file. Startup rejects
live-key and fixture-key prefixes in that mode. Ingress does not route the
provider webhook by default; verify test-mode browser confirmation and plan
an approved signed webhook route separately. No real payment, refund or
Brevo delivery is part of preparation.

`docker-compose.cloud-monitoring.yml` optionally adds Prometheus and Grafana
without changing the core configuration. It scrapes the existing catalog
and notification metrics. It uses no public Prometheus port and binds Grafana
to VM loopback on 13101. Access it through an authorized SSH tunnel.

```bash
P=shop-cloud-preview
envdir=".local-backups/cloud-deployment/$P"
docker compose -p "$P" --env-file "$envdir/stack.env" --env-file "$envdir/security.env" \
  --env-file "$envdir/monitoring.env" -f docker-compose.yml -f docker-compose.secure.yml \
  -f docker-compose.cloud.yml -f docker-compose.cloud-monitoring.yml --profile cloud-monitoring \
  up -d --wait prometheus grafana
```

Create `monitoring.env` locally with a distinct `SHOP_GRAFANA_ADMIN_PASSWORD`.
The example above starts only the two optional monitoring services. The VM
firewall does not need a Grafana rule.

## Backups, migrations and rollback

The Linux unit templates under `infrastructure/cloud/systemd` call the same
Restic worker. Initialize the project-local encrypted repository with
`python3 infrastructure/cloud/manage.py shop-cloud-preview backup-init`.
Review the unit's checkout path and project name before installing it in
`~/.config/systemd/user/`. Then run `systemctl --user daemon-reload` and
`systemctl --user enable --now jebicksonshop-cloud-backup.timer` on the VM.
The timer polls every 15 minutes. The existing worker enforces its six-hour
database cadence, daily files cadence and lock. Cloud settings reject an
offsite policy. The workstation keeps its existing Drive schedule and
encryption credentials. This prevents two machines writing to the existing
Drive repository. VM-local backups share the VM's failure domain; an
independent encrypted copy needs separate approval and a distinct repository.

For upgrades, make a verified backup before running migrations. Use
`infrastructure/backup/backup.py --config <project-backup.json> migrate <service>`
with the existing backup-aware procedure and confirmation. Do not reuse
`bootstrap` on existing data. Preserve previous code and image IDs before
building. Roll back application images only if the recorded database schema
is compatible. For incompatible migrations, restore into an isolated target,
compare record counts and payment, notification and shipment state, and
approve cutover before switching the ingress. Cloud and workstation data
transfer require explicit approval. See [BACKUP.md](BACKUP.md) and
[DISASTER_RECOVERY.md](DISASTER_RECOVERY.md).

## Validation and billing controls

The existing `Deployment rehearsal` workflow adds manual `cloud-preflight`
and `cloud-arm64-build` modes. They use standard public-repository runners,
publish no images and have no deployment credentials. The ARM64 job builds
sequentially and invokes the existing Trivy image scanner. Run preflight on
the workstation for private repositories. Maintain GitHub spending limits,
short artifact retention and review usage before rerunning long builds.

The previously reported nine docs npm findings were reproduced. The Mermaid
upgrade to 12.4.1 resolved the reported tree, including the residual KaTeX
advisory after the first update. The docs and frontend npm audits reported
zero findings during verification. No audit result guarantees a future
dependency state. Check security scan results on the reviewed build before
public ingress.

Local verification passed both Compose models, optional monitoring and Test
Mode models, Caddy configuration validation, four cloud guard tests, three
origin/cookie/WebSocket-CSP tests, TypeScript checks and 29 focused backend
regressions using fixture credentials and network-disabled containers. The
docs site rebuilt and validated all 24 Mermaid diagrams. Gitleaks reported
zero findings on Git-visible source. OSV reported no matches among 68
installed PyPI package/version pairs from the existing local backend images.
Native ARM64 image builds, OS-package scanning of those new images, full-stack
cloud startup, public certificate issuance and cloud backup execution remain
unverified.

| Symptom | Action |
| --- | --- |
| Oracle rejects the shape or shows a price | Keep the tenancy free-only and stop provisioning. Use the loopback alternative. |
| Redirect, login or socket fails | Compare `SHOP_BROWSER_ORIGIN` to the precise browser HTTPS origin, and check Caddy socket routing and the Secure cookie. |
| Certificate fails | Verify authoritative A/AAAA DNS, 80/443 ingress, the clock and Caddy's persisted certificate volume. |
| Service unhealthy | Inspect the dedicated project's health and readiness, dependency states and outboxes. Preserve volumes and avoid repeated restart loops. |
| Test checkout cannot open provider UI | The fixture is active. A real provider UI requires the separately approved Test Mode override. |
| Backup job fails | Check project ownership, Restic path/key, available disk space and the local task log. Keep the last verified backup. |
