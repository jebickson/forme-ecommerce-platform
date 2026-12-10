"""Small, bounded W3C trace and OTLP/HTTP JSON transport for the local stack."""

import asyncio
import contextlib
import contextvars
import json
import os
import re
import secrets
import time
from collections import deque
from urllib.request import Request, urlopen

SERVICE = os.environ["SHOP_OBSERVE_SERVICE"]
PEERS = frozenset((
    "user-service", "product-service", "cart-service", "order-service", "payment-service",
    "delivery-service", "notification-service", "support-service",
))
RATE = float(os.getenv("SHOP_TRACE_SAMPLE_RATE", "0.1"))
PATTERN = re.compile(r"00-([a-f0-9]{32})-([a-f0-9]{16})-(0[01])")
CURRENT = contextvars.ContextVar("shop_trace", default=None)
PENDING = deque(maxlen=256)
dropped = 0


def parse_parent(value):
    match = PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match and int(match[1], 16) and int(match[2], 16):
        return match[1], match[2], match[3] == "01"
    return None


@contextlib.contextmanager
def span(name, kind, parent=None):
    global dropped
    upstream = parent or CURRENT.get()
    trace_id, parent_id, sampled = upstream or (
        secrets.token_hex(16), "", secrets.randbelow(10000) < RATE * 10000,
    )
    span_id = secrets.token_hex(8)
    token = CURRENT.set((trace_id, span_id, sampled))
    item = dict(traceId=trace_id, spanId=span_id, name=name, kind=kind,
                startTimeUnixNano=str(time.time_ns()))
    if parent_id:
        item["parentSpanId"] = parent_id
    try:
        yield item
    except BaseException:
        item["status"] = {"code": 2}
        raise
    finally:
        CURRENT.reset(token)
        if sampled or item.get("status", {}).get("code") == 2:
            if len(PENDING) == PENDING.maxlen:
                dropped += 1
            item["endTimeUnixNano"] = str(time.time_ns())
            PENDING.append(item)


def propagate():
    value = CURRENT.get()
    return f"00-{value[0]}-{value[1]}-{int(value[2]):02d}" if value else None


def install_http_tracing():
    import httpx
    original = httpx.AsyncClient.send

    async def send(client, request, *args, **kwargs):
        peer = request.url.host
        if not CURRENT.get() or peer not in PEERS:
            return await original(client, request, *args, **kwargs)
        method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"} else "HTTP"
        with span(f"{method} {peer}", 3) as record:
            request.headers["traceparent"] = propagate()
            response = await original(client, request, *args, **kwargs)
            if response.status_code >= 500:
                record["status"] = {"code": 2}
            return response

    httpx.AsyncClient.send = send


def install_amqp_tracing():
    try:
        from aio_pika import Message
        from aio_pika.exchange import Exchange
        from aio_pika.queue import Queue
    except ImportError:
        return
    publish = Exchange.publish
    consume = Queue.consume

    async def publish_traced(exchange, message, *args, **kwargs):
        parent = parse_parent((message.headers or {}).get("traceparent"))
        payload = None
        if exchange.name in {"forme.events", "forme.payment.events"} and b'"_shop_traceparent"' in message.body:
            try:
                decoded = json.loads(message.body)
                if isinstance(decoded, dict) and "_shop_traceparent" in decoded:
                    parent = parse_parent(decoded.pop("_shop_traceparent")) or parent
                    payload = decoded
            except (ValueError, UnicodeError):
                pass
        if not CURRENT.get() and not parent:
            return await publish(exchange, message, *args, **kwargs)
        with span("RabbitMQ publish", 4, parent):
            # aio-pika guards a message after publish. Preserve the caller's message.
            outbound = Message(
                message.body if payload is None else json.dumps(payload, separators=(",", ":")).encode(),
                headers={**(message.headers or {}), "traceparent": propagate()},
                **{key: getattr(message, key) for key in (
                    "content_type", "content_encoding", "delivery_mode", "priority", "correlation_id",
                    "reply_to", "expiration", "message_id", "timestamp", "type", "user_id", "app_id",
                )},
            )
            return await publish(exchange, outbound, *args, **kwargs)

    async def consume_traced(queue, callback, *args, **kwargs):
        async def traced(message):
            with span("RabbitMQ consume", 5, parse_parent((message.headers or {}).get("traceparent"))):
                return await callback(message)
        return await consume(queue, traced, *args, **kwargs)

    Exchange.publish = publish_traced
    Queue.consume = consume_traced


def _export(batch):
    payload = {"resourceSpans": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": SERVICE}}]},
        "scopeSpans": [{"scope": {"name": "jebicksonshop.local"}, "spans": batch}],
    }]}
    request = Request("http://jaeger:4318/v1/traces", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=1) as response:
        response.read(1024)


async def export_loop():
    global dropped
    while True:
        await asyncio.sleep(2)
        if PENDING:
            batch = [PENDING.popleft() for _ in range(min(64, len(PENDING)))]
            try:
                await asyncio.to_thread(_export, batch)
            except OSError:
                dropped += len(batch)
