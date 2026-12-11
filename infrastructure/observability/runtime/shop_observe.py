"""Optional ASGI wrapper. Application routes, dependencies and lifespan remain authoritative."""

import asyncio
import contextlib
import json
import logging
import os
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

from app.main import app
import telemetry
try:
    from shop_resilience import metrics_lines as resilience_metrics
except ImportError:  # Allow the monitoring overlay to remain usable during a rolling rebuild.
    def resilience_metrics():
        return ()

START = time.time()
LAST_READY = None
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
REQUESTS = defaultdict(list)
SQL = defaultdict(list)
ACTIVE = Counter()
METHODS = frozenset(("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"))
logger = logging.getLogger("shop.observability")
logger.propagate = False
logger.setLevel(logging.INFO)
try:
    logger.addHandler(RotatingFileHandler(
        f"/observability-logs/{telemetry.SERVICE}.jsonl", maxBytes=1_000_000, backupCount=2,
        encoding="utf-8",
    ))
except OSError:
    logger.addHandler(logging.StreamHandler())

try:
    from app.database import engine
    from sqlalchemy import event, text
except ImportError:
    engine = None


def observe(series, key, duration):
    values = series.setdefault(key, [0] * (len(BUCKETS) + 2))
    values[0] += duration
    values[1] += 1
    for index, boundary in enumerate(BUCKETS, 2):
        values[index] += int(duration <= boundary)


def metrics_lines(name, series, labels):
    for key, values in series.items():
        tags = ",".join(f'{key_name}="{value}"' for key_name, value in zip(labels, key))
        yield f"{name}_sum{{{tags}}} {values[0]}"
        yield f"{name}_count{{{tags}}} {values[1]}"
        for boundary, value in zip((*BUCKETS, "+Inf"), (*values[2:], values[1])):
            yield f'{name}_bucket{{{tags},le="{boundary}"}} {value}'


def configure_sql():
    if engine is None:
        return

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def start(_connection, _cursor, _statement, _parameters, context, _many):
        context.shop_started = time.monotonic()

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def finish(_connection, _cursor, _statement, _parameters, context, _many):
        observe(SQL, ("ok",), time.monotonic() - context.shop_started)

    @event.listens_for(engine.sync_engine, "handle_error")
    def error(context):
        started_at = getattr(context.execution_context, "shop_started", None)
        if started_at is not None:
            observe(SQL, ("error",), time.monotonic() - started_at)

def configure_outbox():
    if engine is None:
        return
    from sqlalchemy.orm import Session

    @event.listens_for(Session, "before_flush")
    def mark(session, _context, _instances):
        parent = telemetry.propagate()
        if parent:
            for row in session.new:
                if "outbox" in getattr(row, "__tablename__", "") and isinstance(getattr(row, "payload", None), dict):
                    row.payload = {**row.payload, "_shop_traceparent": parent}


def capture_container():
    try:
        fields = dict(line.split() for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines())
        yield f'shop_container_cpu_seconds_total {int(fields["usage_usec"]) / 1_000_000}'
        memory = int(Path("/sys/fs/cgroup/memory.current").read_text())
        yield f"shop_container_memory_bytes {memory}"
        limit = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        if limit.isdecimal():
            yield f"shop_container_memory_limit_bytes {limit}"
    except (OSError, KeyError, ValueError):
        return


DOMAIN = {
    "payment-service": ("payment_attempts", ("failed", "pending", "captured", "paid")),
    "order-service": ("orders", ("payment_failed", "failed", "cancelled", "paid")),
    "notification-service": ("email_deliveries", ("failed", "pending", "accepted", "delivered", "bounced")),
}


async def database_metrics():
    if engine is None:
        return []
    try:
        async with asyncio.timeout(1.5), engine.connect() as db:
            row = (await db.execute(text(
                "SELECT numbackends, current_setting('max_connections')::int, blks_hit, blks_read "
                "FROM pg_stat_database WHERE datname=current_database()"
            ))).one()
            lines = ["shop_dependency_up{dependency=\"postgres\"} 1"]
            for name, value in zip(("connections", "max_connections", "cache_hits_total", "reads_total"), row):
                lines.append(f"shop_postgres_{name} {value}")
            if telemetry.SERVICE in DOMAIN:
                table, statuses = DOMAIN[telemetry.SERVICE]
                query = await db.execute(text(
                    f"SELECT status, count(*) FROM {table} WHERE created_at >= now() - interval '1 hour' GROUP BY status"
                ))
                counts = dict(query.all())
                lines.extend(f'shop_domain_records_last_hour{{status="{key}"}} {counts.get(key, 0)}' for key in statuses)
            return lines
    except Exception:
        return ['shop_dependency_up{dependency="postgres"} 0']


async def redis_metrics():
    if telemetry.SERVICE != "cart-service":
        return []
    try:
        async with asyncio.timeout(1.5):
            info = await app.state.redis.info()
        fields = ("used_memory", "connected_clients", "keyspace_hits", "keyspace_misses", "evicted_keys")
        return ['shop_dependency_up{dependency="redis"} 1', *(
            f"shop_redis_{key} {info[key]}" for key in fields if type(info.get(key)) is int
        )]
    except Exception:
        return ['shop_dependency_up{dependency="redis"} 0']

async def readiness(scope):
    status = 500

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send_probe(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    health = {**scope, "path": "/health", "raw_path": b"/health", "method": "GET",
              "headers": [], "query_string": b""}
    try:
        async with asyncio.timeout(1.5):
            await app(health, receive, send_probe)
    except Exception:
        pass
    return int(200 <= status < 300)


async def scrape(scope, send):
    global LAST_READY
    database, redis, ready = await asyncio.gather(database_metrics(), redis_metrics(), readiness(scope))
    if ready:
        LAST_READY = time.time()
    lines = [
        "# TYPE shop_http_request_duration_seconds histogram",
        *metrics_lines("shop_http_request_duration_seconds", REQUESTS, ("method", "route", "status")),
        "# TYPE shop_sql_duration_seconds histogram",
        *metrics_lines("shop_sql_duration_seconds", SQL, ("outcome",)),
        f"shop_process_start_time_seconds {START}",
        f"shop_service_ready {ready}",
        f"shop_trace_dropped_total {telemetry.dropped}",
        f'shop_active_requests{{protocol="http"}} {ACTIVE["http"]}',
        f'shop_active_requests{{protocol="websocket"}} {ACTIVE["websocket"]}',
        *capture_container(), *database, *redis,
        *resilience_metrics(),
    ]
    if LAST_READY is not None:
        lines.append(f"shop_service_last_ready_timestamp_seconds {LAST_READY}")
    body = ("\n".join(lines) + "\n").encode()
    if telemetry.SERVICE in {"product-service", "notification-service"}:
        from prometheus_client import generate_latest
        body += generate_latest()
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"text/plain; version=0.0.4; charset=utf-8")]})
    await send({"type": "http.response.body", "body": body})


async def application(scope, receive, send):
    protocol = scope["type"]
    if protocol == "lifespan":
        task = asyncio.create_task(telemetry.export_loop())
        try:
            return await app(scope, receive, send)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    if protocol == "http" and scope.get("path") == "/metrics":
        return await scrape(scope, send)
    if protocol not in {"http", "websocket"}:
        return await app(scope, receive, send)
    if scope.get("path") in {"/health", "/livez"}:
        return await app(scope, receive, send)

    headers = dict(scope.get("headers", ()))
    parent = telemetry.parse_parent(headers.get(b"traceparent", b"").decode("ascii", errors="replace"))
    method = scope.get("method", "WS")
    if method not in METHODS and method != "WS":
        method = "OTHER"
    request_id = uuid4().hex
    status = 500
    started = time.monotonic()
    ACTIVE[protocol] += 1

    async def tracked_send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            message["headers"] = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
        elif message["type"] == "websocket.accept":
            status = 101
        elif message["type"] == "websocket.close" and status != 101:
            status = 403
        await send(message)

    with telemetry.span(method, 2, parent) as record:
        try:
            return await app(scope, receive, tracked_send)
        finally:
            elapsed = time.monotonic() - started
            ACTIVE[protocol] -= 1
            route = getattr(scope.get("route"), "path", "unmatched")
            record["name"] = f"{method} {route}"
            if status >= 500:
                record["status"] = {"code": 2}
            if protocol == "http":
                observe(REQUESTS, (method, route, str(status)), elapsed)
            logger.info(json.dumps({
                "timestamp": datetime.now(UTC).isoformat(),
                "level": "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO",
                "service": telemetry.SERVICE, "method": method, "route": route, "status": status,
                "duration_ms": round(elapsed * 1000, 2), "request_id": request_id,
                "correlation_id": record["traceId"],
            }, separators=(",", ":")))


configure_sql()
configure_outbox()
telemetry.install_http_tracing()
telemetry.install_amqp_tracing()
