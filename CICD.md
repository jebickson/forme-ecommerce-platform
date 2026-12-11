# CI/CD

The workflows target GitHub repository **jebickson/forme-ecommerce-platform**.
They use standard Ubuntu runners and local test services. Pull requests use
the read-only repository token and fixture credentials generated on the runner.
They never receive deployment or provider secrets.

| Workflow | Trigger | Result |
| --- | --- | --- |
| Platform CI | Push to main, pull request, manual | Eight pytest jobs and frontend lint/types on ordinary changes. The manual `full-stack` mode adds nine Docker images, the Next.js production build, migrations, Playwright, Locust smoke, Trivy and the reusable Security checks workflow. Eligible `main` runs also validate the production build before approved EC2 deployment. |
| Approved EC2 deployment | Called by Platform CI after checks | Disabled by default. GitHub environment approval, AWS OIDC and a restricted Systems Manager document. [EC2 deployment runbook](EC2_CICD.md). |
| Security checks | Push to main, pull request, manual | Gitleaks over Git history, tracked-private-file check, Bandit, pip-audit and npm audit |
| Prepare or publish release | Manual, default branch | Require a successful manual full-stack run with the image scan executed for the exact commit, then prepare versioned source and release notes. Publication still requires approval. |
| Deployment rehearsal | Manual, default branch | Start a disposable stack, check health and migrations, back up seven test databases, restore them into separate databases, then run the smoke and browser tests |

Documentation-only changes skip the automatic workflows. Use manual runs for a
documentation-only commit that needs release validation. If branch protection
requires a check on every pull request, remove the corresponding workflow-level
path filter before making that check required. Workflows skipped by GitHub path
filters can leave required checks pending.

## GitHub settings and costs

1. Enable Actions and keep the default workflow token read-only. No repository
   secrets are required. Leave fork workflows read-only and keep private
   credentials out of workflow variables.
2. Before authorizing publication, create a **release** environment restricted to
   the default branch, enable required reviewers and prevent self-review where
   the repository plan supports those features, and set repository variable
   **RELEASE_PUBLISH_ENABLED** to **true**. Keep the variable unset until you
   want publishing. If the plan lacks the required approval controls, keep the
   workflow in preview mode. GHCR writes, when explicitly selected, use the
   job-scoped token. The repository must grant it write access to each package.
3. Standard hosted runners are free for public repositories. GitHub currently
   lists a monthly included compute allowance of USD 12 on GitHub Free for
   private repositories, with 500 MB artifact storage and 10 GB repository
   cache storage included. Check the remaining allowance in GitHub Billing.
   Keep paid runners and overage billing off. Leave `SHOP_ALLOW_PRIVATE_CI`
   unset in a private repository until you have confirmed a no-overage setup
   and adequate remaining allowance. These verification jobs skip on private
   repositories by default. Enable the variable only for the verification
   period, then unset it. The repository's existing visibility can remain as is.
   Dependabot uses monthly grouped updates. There are no scheduled workflow
   runs. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
4. Dependencies use pip and npm caches. Image layers use per-service Buildx
   cache scopes, with pull requests reading the cache. Superseded CI and
   security runs are cancelled. Artifacts expire after three days. CI uploads
   aggregate test totals and allowlisted scanner summaries. Raw XML and JSON
   reports, Playwright auth storage, request traces, screenshots, environment
   files, Docker images and backup archives stay on the disposable runner.

## Run full verification remotely

EC2 deployment stays disabled until configured as described in [the EC2 runbook](EC2_CICD.md).
After reviewing the diff, explicitly publish the workflow changes to the repository. GitHub
requires the workflow to exist on the default branch before manual dispatch.
In the browser, open **Actions → Platform CI → Run workflow**, select the
branch and choose **full-stack**. The **checks** option runs the lower-cost
backend and frontend checks. Push and PR verification use the same check jobs.

From PowerShell with the authenticated GitHub CLI, after the workflow is on GitHub:

```powershell
$Repo = 'jebickson/forme-ecommerce-platform'
gh auth status
gh workflow run ci.yml --repo $Repo --ref main -f verification=full-stack
gh run list --repo $Repo --workflow ci.yml --event workflow_dispatch --limit 5
$RunId = Read-Host 'Enter the database ID of the full-stack run'
gh run watch $RunId --repo $Repo --exit-status
gh run download $RunId --repo $Repo --dir .local-backups/remote-ci-reports
```

The full run tests a fresh PostgreSQL, Redis and RabbitMQ environment using
Mailpit and the Razorpay mock. It checks the installed revision in each of
the seven databases, builds the standalone Next.js image once, uses that image
for storefront and authenticated Playwright, then scans that same image and
the eight backend images. The separate 10-user, 30-second Locust run reuses the
backend images and its existing safety checks. It checks request activity,
errors and invariants. Results on a shared runner cannot establish production
capacity. Download the sanitized summaries from **Artifacts**. Code, images and
fixture data stay unpublished.

For private repositories, allow up to 230 runner-minutes for one full-stack
attempt based on the sum of job timeouts. Actual billing depends on which jobs
execute and their duration. Review the account's shared allowance before
dispatching or rerunning. The full-stack run displays Trivy findings at all
severities and fails for high or critical findings, potential secret matches,
or an unusable scanner result.

Use **Actions → Deployment rehearsal → local-rehearsal** separately when
backup and restore rehearsal is needed. It uses Docker-native isolated fixtures
and does not touch the workstation or its Google Drive backup policy.

## Local checks

From the repository root, with Node 22 and the frontend dependencies installed:

```sh
cd frontend
npm ci
npm run lint
npx --no-install tsc --noEmit
npm run build
```

In a disposable Linux checkout with Python 3.12, Node 22, curl, Docker and
Compose:

```sh
SERVICE=product bash infrastructure/ci/backend.sh
npm --prefix frontend ci
cd frontend && npx --no-install playwright install chromium --with-deps && cd ..
python3 infrastructure/ci/bake.py > /tmp/jebicksonshop-bake.json
docker buildx bake --file /tmp/jebicksonshop-bake.json --load
python3 infrastructure/ci/scan-images.py
SHOP_ALLOW_ISOLATED_CI=yes SHOP_REHEARSE_BACKUP=yes bash infrastructure/ci/integration.sh
```

The integration runner reserves loopback ports 18201–18208, 18225, 13228,
13443, 19188 and 3108 on its host. It refuses to reuse a previous CI auth
fixture, and stops only its own Compose project. Use a clean checkout for each
local run. On Windows, the Compose and browser checks can also use the native
Caddy setup in [SECURITY.md](SECURITY.md) with the isolated ports. The CI
checkout uses a mock Razorpay transport mounted only in the payment test
container. Payment signature checks, stock reservation, order finalization,
RabbitMQ and notifications remain real within the isolated stack. Mailpit
receives the email. Brevo and Resend are disabled by the isolated override.
Playwright auth states live under the ignored frontend Playwright auth
directory. Local database dumps and runner fixture secrets stay out of artifacts.

Run actionlint from the repository root to validate workflow syntax. If a
container fails, check the affected service's Compose health and migration
revision before examining its local logs. Redact credentials and
customer data before sharing diagnostics. A Trivy or dependency audit failure
blocks the release check even if tests pass. Read the reported package and
advisory, then update the affected dependency or base image and rebuild.

## Version and publish

Use a new SemVer tag such as **v1.2.3** or **v1.2.3-rc.1**. Preview from a
commit on the default branch after both automatic workflows pass. The first
command prepares checksums and notes. The second is for an explicitly approved
publication on a repository with the release gate configured.

```sh
gh workflow run release.yml --ref main -f version=v1.2.3
gh workflow run release.yml --ref main -f version=v1.2.3 \
  -f publish=true -f images=false -f 'confirmation=PUBLISH v1.2.3'
```

Set **images=true** only for an approved GHCR publication. The release records
the image digests for exact redeployment. The normalized source archive is
rebuildable from the tagged commit using git archive and gzip without a current
timestamp. Service images still use upstream base tags and some dependency
ranges, so a future rebuild can resolve different packages. Use the published
digests to reproduce a deployment. If an image push or release publication
fails partway, inspect which tags or digests exist before retrying. An existing
version requires recovery of that publication or selection of a new version.

## Deployment and rollback

Use [the EC2 runbook](EC2_CICD.md) to configure the optional protected deployment.
Use the **Deployment rehearsal** workflow to validate the isolated
backup and restore. The rehearsal checks that each restored database is
readable and has the expected Alembic revision. Main-stack backups and
restores remain separate because they contain real data.

Before enabling any future deployment target:

1. Record the previous image digests, running health, Compose configuration
   version and Alembic revisions. Review migrations for compatibility with
   both the current app and the rollback images.
2. Enter a maintenance window for schema changes that require a consistent
   cross-service backup. Take separate PostgreSQL custom-format dumps for all
   seven databases. Store them in restricted, encrypted storage outside Git
   and GitHub Actions artifacts. Check each archive with pg_restore --list
   and restore to separate databases to verify retrieval.
3. Validate Compose without printing interpolated credentials. Apply the
   candidate migrations in the restored staging databases and run the smoke
   tests. Deploy the approved image digests and check every service's readiness,
   migration revisions, checkout status, notifications and monitoring.
4. If the schema supports the previous release, redeploy the previous image
   digests with the existing Compose configuration and volumes. If the schema
   cannot support it, stop writes, preserve the affected database for diagnosis,
   restore the verified backups to new databases, and point the previous
   release at those databases after approval. Check records written after
   the backup before the cutover. Keep the original databases and volumes.

## Local validation results

- Actionlint, shell and Python syntax checks, all eight Docker image builds,
  and base, hardened and observability Compose validation passed.
- The isolated stack reached healthy status. Seven Alembic heads and seven
  independent backup restores were verified. All 217 backend and two
  telemetry tests passed.
- ESLint, TypeScript, the strict-CSP production build, seven storefront
  tests and eight authenticated HTTPS tests passed locally. The mock payment
  completed, a second customer could not access the order, and the payment
  confirmation arrived in Mailpit.
- Gitleaks, Bandit and npm audit passed locally. Trivy returned 57 unique
  high-severity package findings per image, including Debian base-image
  packages and setuptools CVE-2025-47273. It reported zero potential secret
  matches in all eight images. These image findings block publishing.
- GitHub-hosted workflows, repository protection rules and publishing were
  not exercised. No code, images, releases or deployments were published.
