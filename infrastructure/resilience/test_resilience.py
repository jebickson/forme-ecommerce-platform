import asyncio
import time
from unittest import IsolatedAsyncioTestCase

import httpx

from shop_resilience import CircuitUnavailable, Policy, ResilientClient, _circuits, metrics_lines


class ResilienceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        _circuits.clear()

    def client(self, handler, policy):
        client = ResilientClient(dependency="product-service", base_url="http://product-service:8002",
                                 transport=httpx.MockTransport(handler))
        client.circuit.policy = policy
        self.addAsyncCleanup(client.aclose)
        return client

    async def test_idempotent_read_retries_but_authentication_rejection_does_not(self):
        seen = []
        def reply(request):
            seen.append(request)
            return httpx.Response([503, 200, 401][len(seen) - 1])
        client = self.client(reply, Policy())
        self.assertEqual((await client.get("/products")).status_code, 200)
        self.assertEqual((await client.get("/auth/session", headers={"Authorization": "Bearer test-fixture"})).status_code, 401)
        self.assertEqual(len(seen), 3)
        self.assertEqual(client.circuit.counts["retry"], 1)
        self.assertNotIn("test-fixture", "\n".join(metrics_lines()))

    async def test_open_circuit_uses_one_health_probe_for_write_recovery(self):
        seen = []
        def reply(request):
            seen.append((request.method, request.url.path, "Authorization" in request.headers))
            return httpx.Response(503 if len(seen) == 1 else (200 if request.method == "GET" else 201))
        client = self.client(reply, Policy(failure_threshold=1, cooldown=.12))
        headers = {"Authorization": "Bearer fixture"}
        self.assertEqual((await client.post("/reserve", json={}, headers=headers)).status_code, 503)
        with self.assertRaises(CircuitUnavailable):
            await client.post("/reserve", json={}, headers=headers)
        self.assertEqual(len(seen), 1)
        began = time.monotonic()
        await asyncio.sleep(.13)
        self.assertEqual((await client.post("/reserve", json={}, headers=headers)).status_code, 201)
        self.assertEqual(seen, [("POST", "/reserve", True), ("GET", "/health", False), ("POST", "/reserve", True)])
        self.assertEqual(client.circuit.state, "closed")
        print(f"Mock recovery after configured .12 s cooldown: {time.monotonic() - began:.3f} s")

    async def test_half_open_only_allows_one_probe_and_ignores_stale_success(self):
        old_started, release_old, probe_started, release_probe = (asyncio.Event() for _ in range(4))
        async def reply(request):
            if request.url.path == "/old":
                old_started.set()
                await release_old.wait()
            elif request.url.path == "/probe":
                probe_started.set()
                await release_probe.wait()
            else:
                return httpx.Response(503)
            return httpx.Response(200)
        client = self.client(reply, Policy(failure_threshold=1))
        old = asyncio.create_task(client.get("/old"))
        await old_started.wait()
        self.assertEqual((await client.get("/fail")).status_code, 503)
        release_old.set()
        self.assertEqual((await old).status_code, 200)
        self.assertEqual(client.circuit.state, "open")
        client.circuit.until = 0
        probe = asyncio.create_task(client.get("/probe"))
        await probe_started.wait()
        self.assertEqual(client.circuit.state, "half_open")
        with self.assertRaises(CircuitUnavailable):
            await client.get("/another")
        release_probe.set()
        self.assertEqual((await probe).status_code, 200)
        self.assertEqual(client.circuit.state, "closed")

    async def test_deadline_slow_response_opens_circuit_and_never_retries_post(self):
        called = 0
        async def reply(_request):
            nonlocal called
            called += 1
            await asyncio.sleep(8)
        client = self.client(reply, Policy(failure_threshold=1, deadline=.12))
        began = time.monotonic()
        with self.assertRaises(httpx.ReadTimeout):
            await client.post("/pay", json={"reference": "fixture"})
        elapsed = time.monotonic() - began
        self.assertLess(elapsed, .8)
        self.assertEqual(called, 1)
        self.assertEqual(client.circuit.state, "open")
        print(f"Mock slow response deadline: {elapsed:.3f} s")

    async def test_retry_after_outside_budget_returns_original_503(self):
        client = self.client(lambda request: httpx.Response(503, headers={"Retry-After": "30"}), Policy(deadline=.2))
        self.assertEqual((await client.get("/product")).status_code, 503)
        self.assertEqual(client.circuit.counts["retry"], 0)

    async def test_mutating_methods_are_not_retried_even_while_closed(self):
        seen = []
        def reply(request):
            seen.append(request.method)
            return httpx.Response(502)
        client = self.client(reply, Policy(failure_threshold=10, read_retries=2))
        for method in ("POST", "PATCH", "DELETE"):
            self.assertEqual((await client.request(method, "/inventory")).status_code, 502)
        self.assertEqual(seen, ["POST", "PATCH", "DELETE"])
        self.assertEqual(client.circuit.state, "closed")

    async def test_cancelled_caller_is_not_an_upstream_failure(self):
        started = asyncio.Event()
        async def reply(_request):
            started.set()
            await asyncio.Future()
        client = self.client(reply, Policy(failure_threshold=1))
        task = asyncio.create_task(client.get("/products"))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(client.circuit.state, "closed")
