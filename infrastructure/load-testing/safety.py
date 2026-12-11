"""Load targets and conservative acceptance criteria shared by the runner and tests."""
import re

APPS = ("user", "product", "cart", "order", "payment", "delivery", "notification", "support")
DATABASES = ("users", "products", "orders", "payments", "delivery", "notifications", "support")
TARGETS = {name: f"http://{name}-service:{port}" for port, name in enumerate(APPS, 8001)}
PROJECT = re.compile(r"shop-load-[a-z0-9][a-z0-9-]{0,22}\Z")


def endpoint(service, path):
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise ValueError("A relative service path is required")
    return TARGETS[service] + path


def acceptable(report):
    groups = report.get("groups", {})
    catalog, auth = groups.get("catalog", {}), groups.get("auth", {})
    checks = report.get("checks", {})
    return (report.get("full_plateau", False) and report.get("exit_code") == 0
            and not report.get("stop_reason") and report.get("requests", 0) > 0
            and report.get("peak_users", 0) == report.get("planned_users")
            and report.get("failure_rate", 1) < .01 and report.get("invariants_passed") is True
            and all(checks.get(name, 0) > 0 for name in ("order_idempotency_passed", "paid_order_passed", "order_isolation_passed", "ticket_isolation_passed"))
            and catalog.get("count", 0) >= 20 and auth.get("count", 0) >= 20
            and catalog["p95_ms"] < 500 and auth["p95_ms"] < 1000)
