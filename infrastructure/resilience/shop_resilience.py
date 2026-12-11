"""Process-local resilience for trusted inter-service HTTP clients."""
import asyncio
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import os
import random
import re
import time

import httpx

SAFE_METHODS = frozenset(("GET", "HEAD"))
RETRY_STATUSES = frozenset((502, 503, 504))
TRANSIENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError)


class CircuitUnavailable(httpx.TransportError):
    pass


@dataclass(frozen=True)
class Policy:
    failure_threshold: int = 3
    cooldown: float = 10
    deadline: float = 6
    read_retries: int = 1

    @classmethod
    def from_env(cls):
        keys = ("FAILURE_THRESHOLD", "OPEN_SECONDS", "DEADLINE_SECONDS", "READ_RETRIES")
        threshold, cooldown, deadline, retries = (
            cast(os.getenv(f"RESILIENCE_{key}", default))
            for key, cast, default in zip(keys, (int, float, float, int), ("3", "10", "6", "1"))
        )
        if not (1 <= threshold <= 50 and 0.1 <= cooldown <= 300 and .1 <= deadline <= 30 and 0 <= retries <= 2):
            raise ValueError("Inter-service resilience settings are out of range")
        return cls(threshold, cooldown, deadline, retries)


@dataclass
class Circuit:
    policy: Policy
    clock: object = time.monotonic
    epoch: int = 0
    state: str = "closed"
    failures: int = 0
    until: float = 0
    counts: Counter = field(default_factory=Counter)

    def permit(self, request):
        if self.state == "closed":
            return self.epoch
        if self.state == "open" and self.clock() >= self.until and request.method in SAFE_METHODS:
            self.state = "half_open"
            self.counts["probe"] += 1
            return self.epoch
        self.counts["rejected"] += 1
        raise CircuitUnavailable("Downstream circuit is unavailable", request=request)

    def finish(self, epoch, failure):
        # Responses from requests admitted before an open/recovery cannot change current state.
        if epoch != self.epoch:
            return
        if failure is None and self.state != "half_open":
            return
        if failure is False:
            self.failures = 0
            if self.state == "half_open":
                self.epoch += 1
                self.counts["recovered"] += 1
            self.state = "closed"
            return
        if failure:
            self.failures += 1
        if self.state == "half_open" or self.failures >= self.policy.failure_threshold:
            self.epoch += 1
            self.state = "open"
            self.until = self.clock() + self.policy.cooldown
            self.counts["opened"] += 1


_circuits = {}


def backoff(attempt, *, base=.1, limit=1):
    cap = min(limit, base * (2 ** min(attempt, 10)))
    return random.uniform(cap / 2, cap)


def retry_delay(response, attempt):
    wait = backoff(attempt)
    if response is None or "Retry-After" not in response.headers:
        return wait
    value = response.headers["Retry-After"]
    try:
        delay = float(value) if value.isdecimal() else (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()
    except (ValueError, TypeError, OverflowError):
        return wait
    return max(wait, delay)


class ResilientClient(httpx.AsyncClient):
    def __init__(self, *, dependency, **kwargs):
        if not re.fullmatch(r"[a-z][a-z-]{0,39}", dependency):
            raise ValueError("Use a fixed downstream service name")
        super().__init__(**kwargs)
        if dependency not in _circuits:
            _circuits[dependency] = Circuit(Policy.from_env())
        self.circuit = _circuits[dependency]

    async def send(self, request, *, stream=False, **kwargs):
        try:
            phase_timeout = self.timeout.read
            budget = min(self.circuit.policy.deadline, phase_timeout) if phase_timeout else self.circuit.policy.deadline
            async with asyncio.timeout(budget) as timer:
                return await self._bounded_send(request, stream, timer, time.monotonic() + budget, **kwargs)
        except TimeoutError as error:
            raise httpx.ReadTimeout("Downstream request deadline exceeded", request=request) from error

    async def _bounded_send(self, request, stream, timer, deadline, **kwargs):
        circuit = self.circuit
        if circuit.state == "open" and circuit.clock() >= circuit.until and request.method not in SAFE_METHODS:
            probe = httpx.Request("GET", request.url.copy_with(path="/health", query=None), extensions=request.extensions)
            epoch = circuit.permit(probe)
            try:
                check = await super().send(probe, auth=None, follow_redirects=False)
            except asyncio.CancelledError:
                circuit.finish(epoch, True if timer.expired() else None)
                raise
            except httpx.RequestError:
                circuit.finish(epoch, True)
            else:
                circuit.finish(epoch, not check.is_success)
        # No request with a stream or a body is replayed, regardless of its method.
        may_retry = (not stream and request.method in SAFE_METHODS and isinstance(request.stream, httpx.ByteStream)
                     and not request.content)
        attempt = 0
        while True:
            epoch = circuit.permit(request)
            response = error = None
            try:
                response = await super().send(request, stream=stream, **kwargs)
            except asyncio.CancelledError:
                circuit.finish(epoch, True if timer.expired() else None)
                raise
            except httpx.RequestError as exc:
                error = exc
                circuit.finish(epoch, None if isinstance(error, httpx.PoolTimeout) else True)
            else:
                circuit.finish(epoch, response.status_code >= 500)
            transient = isinstance(error, TRANSIENT) or (response is not None and response.status_code in RETRY_STATUSES)
            if transient and may_retry and attempt < circuit.policy.read_retries and circuit.state == "closed":
                delay = retry_delay(response, attempt)
                if time.monotonic() + delay < deadline:
                    if response is not None:
                        await response.aclose()
                    await asyncio.sleep(delay)
                    circuit.counts["retry"] += 1
                    attempt += 1
                    continue
            if error is not None:
                raise error
            return response


async def liveness():
    return {"status": "ok"}


def metrics_lines():
    for name, circuit in _circuits.items():
        for state in ("closed", "open", "half_open"):
            yield f'shop_circuit_state{{dependency="{name}",state="{state}"}} {int(state == circuit.state)}'
        for event in ("retry", "rejected", "opened", "probe", "recovered"):
            yield f'shop_downstream_resilience_events_total{{dependency="{name}",event="{event}"}} {circuit.counts[event]}'
