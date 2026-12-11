# Contributing to JebicksonShop

Use a focused branch and keep customer-facing behavior compatible. Validate
with disposable data, Mock Razorpay transport and Mailpit. Keep live provider
credentials, auth storage states and local backup directories outside Git.

| Repository area | Responsibility |
| --- | --- |
| `frontend/` | Next.js storefront, admin UI, browser API handlers and Playwright tests |
| `services/` | Eight FastAPI apps, domain schemas, tests and Alembic histories where applicable |
| `infrastructure/` | Security, monitoring, resilience, backup, load testing and local CI tools |
| `docs/` and `mkdocs.yml` | Public-safe developer site and generated customer references |
| `.github/workflows/` | Build, test, documentation, security and guarded release checks |

Keep route changes close to their owning service. Add accurate request and
response types, keep server-side ownership and authorization explicit, and
preserve event IDs and idempotency rules. Review migration effects and follow
the existing backup-aware procedure for a main deployment.

Run focused backend tests and the frontend checks for affected code. See
[CI and deployment](CICD.md) for the reproducible fixture commands. When a
route or model changes, rebuild its CI image, run the generator in
`infrastructure/api-docs/generate.py`, and include the updated public contract
and model metadata with the change. Keep restricted exports local.

Documentation-only changes use the commands in the site
[getting started guide](docs/getting-started.md) from the repository. Run the
documentation validator and strict MkDocs build before requesting review.
