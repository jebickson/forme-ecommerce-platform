import json
import logging
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("SHOP_OBSERVE_SERVICE", "product-service")
os.environ.setdefault("SHOP_TRACE_SAMPLE_RATE", "1")

import incidents
import shop_observe
import telemetry


class PrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_log_and_span_keep_template_and_trace_but_omit_input(self):
        class Capture(logging.Handler):
            def emit(self, record):
                output.append(json.loads(record.getMessage()))

        async def application(scope, _receive, send):
            scope["route"] = SimpleNamespace(path="/reviews/{id}")
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"discarded"})

        async def receive():
            return {"type": "http.request", "body": b"BODY_SENTINEL"}

        async def send(message):
            responses.append(message)

        trace_id = "1" * 32
        output, responses = [], []
        handler = Capture()
        old_app = shop_observe.app
        shop_observe.app = application
        shop_observe.logger.addHandler(handler)
        try:
            await shop_observe.application({
                "type": "http", "method": "GET", "path": "/reviews/PRIVATE_VALUE",
                "query_string": b"SECRET_QUERY",
                "headers": [(b"authorization", b"PRIVATE_AUTH"),
                            (b"traceparent", f"00-{trace_id}-{'2' * 16}-01".encode())],
            }, receive, send)
        finally:
            shop_observe.app = old_app
            shop_observe.logger.removeHandler(handler)
        record = output[0]
        self.assertEqual(record["route"], "/reviews/{id}")
        self.assertEqual(record["correlation_id"], trace_id)
        self.assertIn((b"x-request-id", record["request_id"].encode()), responses[0]["headers"])
        self.assertEqual(telemetry.PENDING[-1]["name"], "GET /reviews/{id}")
        for value in ("PRIVATE_VALUE", "SECRET_QUERY", "PRIVATE_AUTH", "BODY_SENTINEL"):
            self.assertNotIn(value, json.dumps(record) + json.dumps(telemetry.PENDING[-1]))

    def test_incidents_allow_only_valid_identity_fields(self):
        result = incidents.sanitize({
            "status": "firing", "fingerprint": "a" * 16, "startsAt": "2026-01-01T00:00:00Z",
            "labels": {"alertname": "TargetDown", "service": "cart-service", "queue": "space means invalid",
                       "email": "SENSITIVE"},
            "annotations": {"description": "PRIVATE_DESCRIPTION"},
        })
        self.assertEqual(result["service"], "cart-service")
        self.assertNotIn("queue", result)
        self.assertNotIn("SENSITIVE", json.dumps(result))
        self.assertNotIn("PRIVATE_DESCRIPTION", json.dumps(result))
