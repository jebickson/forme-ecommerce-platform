# Getting started

Use Docker Desktop with Compose v2, Python 3.12 and Node 22. The application
uses Next.js, FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis and RabbitMQ.
The documentation toolchain uses MkDocs Material and Mermaid.

For a fresh, disposable development project, configure its own environment
from the repository's `.env.example`. Use fake accounts, Mailpit and test
payment credentials. Keep project names, volume names and bind ports separate
from any existing local deployment. The installed hardened environment uses
the procedures in [Security](SECURITY.md). CI fixture setup and its local
checkout stub are documented in [Testing and deployment](CICD.md).

The frontend uses npm's lockfile and expects the existing service URLs. Start
it from `frontend` after dependencies are ready:

```powershell
npm ci
npm run dev
```

## Build or serve this reference

From the repository root in PowerShell:

```powershell
python -m venv .local-backups/docs-venv
$Python = '.local-backups/docs-venv/Scripts/python.exe'
& $Python -m pip install -r infrastructure/api-docs/requirements.txt
npm ci --ignore-scripts --prefix infrastructure/api-docs
& $Python -m mkdocs build --strict
& $Python -m mkdocs serve --dev-addr 127.0.0.1:8765
```

Open [the local site](http://127.0.0.1:8765). The build output is under
`.local-backups/documentation-site`. Documentation builds require no running
service and produce a customer-reference website. See [API reference](api/index.md)
for the protected reference and offline exports.

```powershell
node infrastructure/api-docs/validate-mermaid.mjs
& $Python infrastructure/api-docs/prepare.py validate --site
```

## Optional GitHub Pages hosting

The `Documentation` workflow builds and validates by default. After approving
publication, a repository administrator can configure **Settings → Pages →
GitHub Actions**, restrict the `github-pages` deployment environment to the
default branch, and set the repository variable `DOCS_PAGES_APPROVED=true`.
The workflow only publishes for a public repository from its default branch
when `publish` is explicitly enabled on a manual run. Keep the approval
variable unset while publication is pending. GitHub Free Pages eligibility
is explained in the [GitHub Pages publishing guide](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site).
