"""Export OpenAPI and model metadata sequentially from isolated service images."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/generated"
PRIVATE = ROOT / ".local-backups/documentation-private"
SERVICES = ("user", "product", "cart", "order", "payment", "delivery", "notification", "support")


def write_json(path, data, check=False):
    content = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    if check:
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"Generated documentation is stale: {path.relative_to(ROOT)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def export(service):
    name = service + "-service"
    result = subprocess.run([
        "docker", "run", "--rm", "--network", "none", "--memory", "400m", "--entrypoint", "python",
        "-e", "PYTHONPATH=/doc-tools:/resilience:/app", "-e", "SHOP_API_DOCS_ENABLED=0",
        "-e", "SECRET_KEY=fictional-schema-fixture", "-e", "DATABASE_URL=postgresql+asyncpg://fixture:fixture@invalid/fixture",
        "-e", "RAZORPAY_KEY_ID=rzp_test_docs_fixture", "-e", "RAZORPAY_KEY_SECRET=fixture-only",
        "-e", "BREVO_ENABLED=false", "-e", "RESEND_ENABLED=false",
        "-v", f"{TOOLS}:/doc-tools:ro", "-v", f"{ROOT / 'infrastructure/resilience'}:/resilience:ro",
        "-v", f"{ROOT / 'services' / name / 'app'}:/app/app:ro",
        f"shop-ci/{name}:local", "/doc-tools/export_service.py", service,
    ], capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=100)
    if result.returncode:
        last = result.stderr.strip().splitlines()[-1:]
        raise SystemExit(f"{name}: metadata export failed. {' '.join(last)}")
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the full generated customer reference and models with source")
    parser.add_argument("--private", action="store_true", help="save complete specifications to the gitignored local directory")
    parser.add_argument("--service", choices=SERVICES, action="append")
    options = parser.parse_args()
    for service in options.service or SERVICES:
        data = export(service)
        write_json(PUBLIC / "openapi" / f"{service}.json", data["public"], options.check)
        write_json(PUBLIC / "models" / f"{service}.json", data["database"], options.check)
        if options.private:
            write_json(PRIVATE / "openapi" / f"{service}.json", data["private"])
        print(f"{service}: {len(data['public']['paths'])} customer paths, {len(data['private']['paths'])} total paths, "
              f"{len(data['database'])} SQLAlchemy tables", flush=True)


if __name__ == "__main__":
    main()
