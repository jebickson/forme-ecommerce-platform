"""Gate built images on OS/library vulnerabilities and potential secret matches."""
import json
import re
import subprocess
import sys

from bake import SERVICES

SCANNER = "aquasec/trivy:0.69.3"


def safe(value):
    return re.sub(r"[^A-Za-z0-9+.~:_-]", "?", str(value or "-"))[:160]


def scan(service):
    print(f"Scanning {service}-service", flush=True)
    run = subprocess.run([
        "docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock:ro",
        "-v", "shop-ci-trivy:/root/.cache/trivy", SCANNER,
        "image", "--scanners", "vuln,secret", "--pkg-types", "os,library",
        "--severity", "HIGH,CRITICAL", "--no-progress", "--quiet", "--format", "json",
        "--exit-code", "1", f"shop-ci/{service}-service:local",
    ], stdout=subprocess.PIPE, check=False)
    try:
        report = json.loads(run.stdout)
    except ValueError:
        print("Trivy did not produce a usable report.", file=sys.stderr)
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
    return run.returncode == 0 and not vulnerabilities and not secret_matches


if __name__ == "__main__":
    subprocess.run(["docker", "pull", SCANNER], check=True)
    results = [scan(service) for service in SERVICES]
    sys.exit(0 if all(results) else 1)
