"""Gate built images on OS/library vulnerabilities and potential secret matches."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from bake import SERVICES

SCANNER = "aquasec/trivy:0.69.3"


def safe(value):
    return re.sub(r"[^A-Za-z0-9+.~:_-]", "?", str(value or "-"))[:160]


def scan(image, report_dir):
    print(f"Scanning {image}", flush=True)
    run = subprocess.run([
        "docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock:ro",
        "-v", "shop-ci-trivy:/root/.cache/trivy", SCANNER,
        "image", "--scanners", "vuln,secret", "--pkg-types", "os,library",
        "--no-progress", "--quiet", "--format", "json", image,
    ], stdout=subprocess.PIPE, check=False)
    try:
        report = json.loads(run.stdout)
    except ValueError:
        print("Trivy did not produce a usable report.", file=sys.stderr)
        summary = {"image": image, "complete": False}
        if report_dir:
            (report_dir / f"{image.split('/')[-1].split(':')[0]}.json").write_text(json.dumps(summary) + "\n")
        return False

    vulnerabilities = set()
    secret_matches = 0
    for result in report.get("Results") or []:
        for finding in result.get("Vulnerabilities") or []:
            vulnerabilities.add(tuple(safe(finding.get(field)) for field in (
                "Severity", "VulnerabilityID", "PkgName", "InstalledVersion", "FixedVersion",
            )))
        secret_matches += len(result.get("Secrets") or [])

    print(f"{len(vulnerabilities)} unique vulnerabilities, {secret_matches} potential secret matches", flush=True)
    for finding in sorted(vulnerabilities):
        print(" ".join(finding))
    if report_dir:
        summary = {"image": image, "complete": run.returncode in (0, 1) and bool(report.get("Results")),
                   "findings": sorted(vulnerabilities), "potential_secret_count": secret_matches}
        (report_dir / f"{image.split('/')[-1].split(':')[0]}.json").write_text(json.dumps(summary, indent=2) + "\n")
    blocking = any(item[0] in ("HIGH", "CRITICAL") for item in vulnerabilities)
    return run.returncode == 0 and bool(report.get("Results")) and not blocking and not secret_matches


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-project")
    parser.add_argument("--include-frontend", action="store_true")
    parser.add_argument("--report-dir", type=Path)
    args = parser.parse_args()
    if args.compose_project is not None and not re.fullmatch(r"shop-(?:demo|cloud)-[a-z0-9][a-z0-9-]{0,24}", args.compose_project):
        parser.error("expected an isolated cloud or demo project")
    subprocess.run(["docker", "pull", SCANNER], check=True)
    if args.compose_project:
        images = [f"{args.compose_project}-{service}-service:latest" for service in SERVICES]
        images.append(f"{args.compose_project}-frontend:latest")
    else:
        images = [f"shop-ci/{service}-service:local" for service in SERVICES]
        if args.include_frontend:
            images.append("shop-ci/frontend:local")
    if args.report_dir:
        args.report_dir.mkdir(parents=True, exist_ok=True)
    results = [scan(image, args.report_dir) for image in images]
    sys.exit(0 if all(results) else 1)
