"""JebicksonShop load journeys against fixed internal service hosts."""
from collections import Counter
from datetime import date
import hashlib
import hmac
import json
import os
from pathlib import Path
import random
import time
from uuid import uuid4

import gevent
from gevent.lock import Semaphore
from locust import HttpUser, between, events, task
from locust.exception import StopUser
from prometheus_client import REGISTRY, Counter as MetricCounter, Gauge, Histogram, start_http_server
from prometheus_client.core import GaugeMetricFamily

from fixture import ADMIN, OUTSIDER, credentials, registration
from safety import endpoint

if os.environ.get("SHOP_LOAD_ISOLATED") != "1":
    raise RuntimeError("Launch this suite with the isolated load test runner")

REQUESTS = MetricCounter("shop_load_requests", "Load requests by operation and status", ["operation", "status"])
LATENCY = Histogram("shop_load_request_seconds", "Successful load requests", ["group", "operation"],
                    buckets=(.01, .025, .05, .1, .2, .3, .5, .75, 1, 2, 5, 10, 20))
USERS = Gauge("shop_load_users", "Active simulated users")
LATENCIES = {"catalog": Counter(), "auth": Counter()}
STATUSES = Counter()
CHECKS = Counter()
SHARED = {}
SHARED_LOCK = Semaphore()
started = 0
peak_users = 0
reached_at = None


class RuntimeMetrics:
    def collect(self):
        try:
            sample = json.loads(Path("/reports/runtime-sample.json").read_text())
        except (OSError, ValueError):
            return
        if time.time() - sample["time"] > 40:
            return
        for field, name in (("cpu_percent", "container_cpu_percent"), ("memory_mib", "container_memory_mib")):
            metric = GaugeMetricFamily("shop_load_" + name, name, labels=["service"])
            for service, values in sample["services"].items():
                metric.add_metric([service], values[field])
            yield metric
        yield GaugeMetricFamily("shop_load_host_available_memory_mib", "Host free memory", value=sample["available_host_mib"])
        try:
            dependencies = json.loads(Path("/reports/dependency-sample.json").read_text())
        except (OSError, ValueError):
            return
        connections = GaugeMetricFamily("shop_load_postgres_connection_ratio", "Database connection utilization", labels=["database"])
        for name, stats in dependencies["postgres"].items():
            connections.add_metric([name], stats["ratio"])
        yield connections
        for state in ("ready", "unacknowledged"):
            yield GaugeMetricFamily(f"shop_load_rabbitmq_{state}", f"RabbitMQ deliveries {state}", value=dependencies[f"rabbitmq_{state}"])
        hits = dependencies["redis"].get("keyspace_hits", 0)
        total = hits + dependencies["redis"].get("keyspace_misses", 0)
        if total:
            yield GaugeMetricFamily("shop_load_redis_hit_ratio", "Cumulative Redis hit ratio in the isolated lab", value=hits / total)


def histogram_summary(samples):
    count = sum(samples.values())
    def percentile(fraction):
        remaining = count * fraction
        for value, frequency in sorted(samples.items()):
            remaining -= frequency
            if remaining <= 0:
                return value
        return None
    return {"count": count, "p50_ms": percentile(.5), "p95_ms": percentile(.95), "p99_ms": percentile(.99),
            "mean_ms": round(sum(value * n for value, n in samples.items()) / count, 2) if count else None}


@events.init.add_listener
def metrics_server(environment, **_kwargs):
    REGISTRY.register(RuntimeMetrics())
    start_http_server(9109)
    if os.environ.get("SHOP_LOAD_WEB") == "1":
        original_start = environment.runner.start
        def limited_start(user_count, spawn_rate, *args, **kwargs):
            return original_start(min(user_count, 25), min(spawn_rate, 5), *args, **kwargs)
        environment.runner.start = limited_start


@events.test_start.add_listener
def start(environment, **_kwargs):
    global started, peak_users, reached_at
    started, peak_users, reached_at = time.monotonic(), 0, None
    for counter in (*LATENCIES.values(), STATUSES, CHECKS):
        counter.clear()
    def sample():
        global peak_users, reached_at
        planned = int(os.environ.get("SHOP_LOAD_USERS", "10"))
        while environment.runner:
            current = environment.runner.user_count
            USERS.set(current)
            peak_users = max(peak_users, current)
            if current == planned and reached_at is None:
                reached_at = time.monotonic()
            if os.environ.get("SHOP_LOAD_WEB") == "1" and current > 25:
                CHECKS["web_user_limit"] += 1
                environment.runner.quit()
                return
            gevent.sleep(.5)
    environment.load_sampler = gevent.spawn(sample)


@events.request.add_listener
def measure(name, response_time, response=None, exception=None, **_kwargs):
    code = str(getattr(response, "status_code", 0) or 0)
    STATUSES[code] += 1
    REQUESTS.labels(name, code).inc()
    if exception is None:
        group = name.split(":", 1)[0]
        LATENCY.labels(group, name).observe(response_time / 1000)
        if group in LATENCIES:
            LATENCIES[group][round(response_time)] += 1


@events.test_stop.add_listener
def report(environment, **_kwargs):
    environment.load_sampler.kill()
    USERS.set(0)
    stats = environment.stats.total
    seconds = time.monotonic() - started
    summary = {"requests": stats.num_requests, "successful_requests": stats.num_requests - stats.num_failures,
               "failed_requests": stats.num_failures, "failure_rate": stats.fail_ratio,
               "requests_per_second": round(stats.num_requests / seconds, 3) if seconds else 0,
               "mean_ms": stats.avg_response_time, "p50_ms": stats.get_response_time_percentile(.5),
               "p95_ms": stats.get_response_time_percentile(.95), "p99_ms": stats.get_response_time_percentile(.99),
               "peak_users": peak_users, "plateau_seconds": round(time.monotonic() - reached_at, 2) if reached_at else 0,
               "http_statuses": dict(STATUSES), "groups": {key: histogram_summary(val) for key, val in LATENCIES.items()},
               "checks": dict(CHECKS)}
    label = os.environ.get("SHOP_LOAD_LABEL", "interactive")
    (Path("/reports") / (label + "-summary.json")).write_text(json.dumps(summary, indent=2), encoding="utf-8")


class BaseUser(HttpUser):
    abstract = True
    host = endpoint("user", "/").rstrip("/")
    wait_time = between(2, 6)

    def call(self, method, service, path, label, *, expected=(200,), auth=None, parsed=False, **kwargs):
        headers = kwargs.pop("headers", {})
        if auth:
            headers = {**headers, "Authorization": "Bearer " + auth}
        with self.client.request(method, endpoint(service, path), name=label, headers=headers,
                                 timeout=12, allow_redirects=False, catch_response=True, **kwargs) as response:
            if response.status_code not in expected:
                response.failure(f"Unexpected HTTP {response.status_code or 0}")
                return None
            if parsed:
                try:
                    result = response.json()
                except ValueError:
                    response.failure("Expected JSON payload")
                    return None
            else:
                result = response.status_code
            response.success()
            return result

    def fixture_token(self, email):
        with SHARED_LOCK:
            if email not in SHARED or time.monotonic() > SHARED[email][1]:
                tokens = self.call("POST", "user", "/auth/login", "session:fixture login", parsed=True,
                                   data=credentials(email))
                if not tokens:
                    raise StopUser()
                SHARED[email] = (tokens["access_token"], time.monotonic() + 20 * 60)
            return SHARED[email][0]

    def assert_check(self, name, success):
        CHECKS[name + ("_passed" if success else "_failed")] += 1
        if not success:
            gevent.spawn(self.environment.runner.quit)
            raise StopUser()

    def on_start(self):
        self.client.trust_env = False
        self.catalog = json.loads(Path("/fixture/catalog.json").read_text())


class Customer(BaseUser):
    weight = 9

    def on_start(self):
        super().on_start()
        self.email = f"load-{uuid4().hex}@example.com"
        if not self.call("POST", "user", "/auth/register", "session:register", expected=(201,), json=registration(self.email)):
            raise StopUser()
        self.tokens = self.call("POST", "user", "/auth/login", "session:login", parsed=True, data=credentials(self.email))
        if not self.tokens:
            raise StopUser()
        self.renew = time.monotonic() + 20 * 60
        self.address = self.order = self.ticket = None

    def token(self):
        if time.monotonic() > self.renew:
            self.tokens = self.call("POST", "user", "/auth/refresh", "session:refresh", parsed=True,
                                    json={"refresh_token": self.tokens["refresh_token"]})
            if not self.tokens:
                raise StopUser()
            self.renew = time.monotonic() + 20 * 60
        return self.tokens["access_token"]

    @task(7)
    def browse(self):
        product = random.choice(self.catalog["items"])
        self.call("GET", "product", "/categories", "catalog:categories")
        self.call("GET", "product", f"/categories/{self.catalog['category']}", "catalog:category details")
        self.call("GET", "product", f"/products/{product}", "catalog:product details")
        self.call("GET", "product", f"/reviews/products/{product}/summary", "catalog:ratings")
        self.call("GET", "product", f"/reviews/products/{product}", "catalog:reviews")

    @task(1)
    def search(self):
        query = f"/products?q=mug&category_id={self.catalog['category']}&availability=in_stock&sort=price_asc&limit=12"
        self.call("GET", "product", query, "catalog:filtered keyword search")

    @task(3)
    def wishlist_cart(self):
        token = self.token()
        product = random.choice(self.catalog["items"])
        favorite = f"/wishlist/{product}"
        qty = f"/cart/items/{product}"
        self.call("PUT", "user", favorite, "auth:wishlist add", expected=(204,), auth=token)
        self.call("GET", "user", "/wishlist", "auth:wishlist list", auth=token)
        self.call("POST", "cart", "/cart/items", "auth:cart add", auth=token, json={"product_id": product, "quantity": 1})
        self.call("PUT", "cart", qty, "auth:cart quantity", auth=token, json={"quantity": 2})
        self.call("DELETE", "cart", qty, "auth:cart remove", auth=token)
        self.call("DELETE", "user", favorite, "auth:wishlist remove", expected=(204,), auth=token)

    @task(2)
    def account(self):
        token = self.token()
        for service, path, label in (("user", "/users/me", "profile"), ("order", "/orders", "order history"),
                                     ("delivery", "/shipments", "delivery tracking"),
                                     ("notification", "/notifications", "notification inbox"),
                                     ("support", "/support/tickets", "support history")):
            self.call("GET", service, path, "auth:" + label, auth=token)

    @task(1)
    def support_stock(self):
        token = self.token()
        self.call("POST", "product", f"/inventory/subscriptions/{self.catalog['sold_out']}",
                  "auth:back in stock subscription", auth=token)
        if not self.ticket:
            ticket = self.call("POST", "support", "/support/tickets", "auth:support ticket", expected=(201,),
                               auth=token, parsed=True, json={"category": "general", "subject": "Benchmark question",
                               "message": "Synthetic support request", "client_request_id": str(uuid4())})
            if ticket:
                self.ticket = ticket["id"]
                result = self.call("GET", "support", f"/support/tickets/{self.ticket}", "security:foreign ticket",
                                   expected=(403, 404), auth=self.fixture_token(OUTSIDER))
                self.assert_check("ticket_isolation", result in (403, 404))
        else:
            self.call("GET", "support", f"/support/tickets/{self.ticket}/messages", "auth:support messages", auth=token)

    @task(1)
    def checkout(self):
        token = self.token()
        if not self.address:
            address = self.call("POST", "order", "/addresses", "checkout:address", expected=(200, 201),
                                auth=token, parsed=True, json={"recipient_name": "Fake Shopper", "phone": "+919123456789",
                                "address_line1": "12 Garden Lane", "city": "Bengaluru", "state": "Karnataka",
                                "postal_code": "560001", "country": "India", "is_default": True})
            if not address:
                return
            self.address = address["id"]
        product = random.choice(self.catalog["items"])
        if not self.call("POST", "cart", "/cart/items", "auth:checkout cart", auth=token,
                         json={"product_id": product, "quantity": 1}):
            return
        headers = {"Idempotency-Key": str(uuid4())}
        order_details = {"address_id": self.address}
        order = self.call("POST", "order", "/orders", "checkout:create order", expected=(201,), auth=token,
                          parsed=True, headers=headers, json=order_details)
        if not order:
            return
        self.order = order["order"]["id"]
        repeated = self.call("POST", "order", "/orders", "checkout:repeat order request", expected=(200, 201),
                             auth=token, parsed=True, headers=headers, json=order_details)
        if repeated:
            self.assert_check("order_idempotency", repeated["order"]["id"] == self.order)
        foreign = self.call("GET", "order", f"/orders/{self.order}", "security:foreign order",
                            expected=(403, 404), auth=self.fixture_token(OUTSIDER))
        self.assert_check("order_isolation", foreign in (403, 404))
        checkout = self.call("POST", "payment", f"/payments/orders/{self.order}/checkout", "checkout:prepare payment",
                             expected=(201,), auth=token, parsed=True, headers={"Idempotency-Key": str(uuid4())})
        if not checkout:
            return
        gateway_order = checkout["gateway_order_id"]
        self.assert_check("local_payment_gateway", gateway_order.startswith("order_ci_"))
        gateway_payment = "pay_ci_" + gateway_order
        proof = hmac.new(b"fixture-only", f"{gateway_order}|{gateway_payment}".encode(), hashlib.sha256).hexdigest()
        payload = {"razorpay_order_id": gateway_order, "razorpay_payment_id": gateway_payment, "razorpay_signature": proof}
        for label in ("verify payment", "replay payment"):
            result = self.call("POST", "payment", "/payments/verify", f"checkout:{label}",
                               auth=token, json=payload, parsed=True)
            if result:
                self.assert_check("paid_order", result["status"] == "paid" and result["order_id"] == self.order)


class Administrator(BaseUser):
    weight = 1

    @task(5)
    def dashboard(self):
        token = self.fixture_token(ADMIN)
        for service, path, label in (("product", "/admin/inventory?limit=20", "inventory"),
                                     ("product", "/admin/products?limit=20", "products"),
                                     ("order", "/admin/orders?limit=20", "orders"),
                                     ("user", "/admin/users/metrics", "customers"),
                                     ("support", "/admin/support/tickets", "support"),
                                     ("payment", "/admin/payments/metrics", "payments")):
            self.call("GET", service, path, "admin:" + label, auth=token)

    @task(1)
    def manage(self):
        token = self.fixture_token(ADMIN)
        product = random.choice(self.catalog["items"])
        today = date.today().isoformat()
        self.call("GET", "user", f"/admin/users/analytics?start_date={today}&end_date={today}", "admin:customer analytics", auth=token)
        self.call("GET", "order", f"/admin/orders/analytics?start_date={today}&end_date={today}", "admin:order analytics", auth=token)
        self.call("PATCH", "product", f"/products/{product}", "admin:update product", auth=token,
                  json={"description": "Synthetic benchmark inventory"})
        self.call("POST", "product", f"/admin/inventory/{product}/adjust", "admin:adjust stock", auth=token,
                  json={"delta": 1, "reason": "Isolated load fixture", "request_id": str(uuid4())})
        self.call("GET", "support", "/admin/support/metrics", "admin:support metrics", auth=token)
        tickets = self.call("GET", "support", "/admin/support/tickets?status=Open&limit=1", "admin:find open ticket", auth=token, parsed=True)
        if tickets and tickets["items"]:
            ticket = tickets["items"][0]["id"]
            self.call("PATCH", "support", f"/admin/support/tickets/{ticket}", "admin:resolve ticket", auth=token,
                      json={"status": "Resolved"})
