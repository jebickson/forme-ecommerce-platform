"""Produce allowlisted CI artifacts from private runner reports."""

import argparse
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def token(value):
    """Allow package identifiers, versions and public advisory IDs."""
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9.@+_:/<>=!^|~* -]{1,140}", value):
        return value
    return None


def test_summary(path):
    root = ElementTree.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites or sum(int(suite.get("tests", 0)) for suite in suites) <= 0:
        raise ValueError("No test totals")
    return {key: sum(int(suite.get(key, 0)) for suite in suites)
            for key in ("tests", "failures", "errors", "skipped")}


def audit_summary(kind, path):
    result = load(path)
    if kind == "gitleaks":
        if result is not None and not isinstance(result, list):
            raise ValueError("Unexpected Gitleaks report")
        return {"findings": len(result or [])}
    if kind == "npm":
        return {"counts": {key: int(result["metadata"]["vulnerabilities"][key])
                           for key in ("info", "low", "moderate", "high", "critical", "total")},
                "affected_packages": sorted(filter(None, map(token, result.get("vulnerabilities", {}))))}
    return {"findings": [
        {"package": token(dep["name"]), "version": token(dep["version"]),
         "advisory": token(item["id"]), "fixed_versions": list(filter(None, map(token, item["fix_versions"])))}
        for dep in result["dependencies"] for item in dep.get("vulns", ())
    ]}


def locust_summary(path):
    report = load(path)
    summary = {key: report[key] for key in ("planned_users", "requests", "failure_rate")}
    if (summary["planned_users"] != 10 or not isinstance(summary["requests"], (int, float))
            or not isinstance(summary["failure_rate"], (int, float))):
        raise ValueError("Unexpected load report")
    summary.update(mode="shared-runner smoke; production capacity unmeasured",
                   completed=report.get("exit_code") == 0 and not report.get("stop_reason"),
                   invariants_passed=report.get("invariants_passed") is True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("pytest", "gitleaks", "npm", "pip", "locust"))
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    status = 0
    try:
        if args.kind == "pytest":
            summary = test_summary(args.report)
        elif args.kind == "locust":
            summary = locust_summary(args.report)
            if (not summary["completed"] or not summary["invariants_passed"] or summary["requests"] <= 0
                    or not 0 <= summary["failure_rate"] <= 0.05):
                status = 1
        else:
            summary = audit_summary(args.kind, args.report)
    except (OSError, ValueError, TypeError, KeyError, ElementTree.ParseError):
        summary = {"status": "missing or invalid runner report"}
        status = 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return status


if __name__ == "__main__":
    sys.exit(main())
