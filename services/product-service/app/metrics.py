from time import perf_counter

from prometheus_client import Histogram
from sqlalchemy import event
from sqlalchemy.engine import Engine

request_duration = Histogram(
    "shop_catalog_request_duration_seconds", "Product API duration by route template",
    ("route", "status"),
)
query_duration = Histogram(
    "shop_catalog_query_duration_seconds", "Product database SQL execution duration", ("outcome",),
)


def measure_database(engine: Engine) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def started(_connection, _cursor, _statement, _parameters, context, _executemany):
        context.started_at = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def completed(_connection, _cursor, _statement, _parameters, context, _executemany):
        query_duration.labels("success").observe(perf_counter() - context.started_at)

    @event.listens_for(engine, "handle_error")
    def failed(context):
        started_at = getattr(context.execution_context, "started_at", None)
        if started_at is not None:
            query_duration.labels("error").observe(perf_counter() - started_at)


class MeasureRequests:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in {"/health", "/metrics"}:
            return await self.app(scope, receive, send)
        started_at = perf_counter()
        status_code = 500

        async def measured_send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, measured_send)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            request_duration.labels(route, str(status_code)).observe(perf_counter() - started_at)
