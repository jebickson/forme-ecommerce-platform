"""Read the checked-out application metadata without running lifespan or accessing data."""
import ast
import inspect
import json
import re
import sys
import textwrap

from fastapi import routing
from fastapi.openapi.utils import get_openapi

METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
ADMINS = {"require_admin", "admin_user"}


def routes(app):
    iterator = getattr(routing, "iter_route_contexts", iter)
    return [entry for entry in iterator(app.routes)
            if isinstance(getattr(entry, "original_route", entry), routing.APIRoute) and entry.include_in_schema]


def dependencies(dependant):
    yield dependant
    for child in dependant.dependencies:
        yield from dependencies(child)


def privilege(route):
    first = route.path_format.split("/")[1]
    nodes = list(dependencies(route.dependant))
    dep_names = {getattr(node.call, "__name__", "") for node in nodes[1:]}
    if first in {"internal", "webhooks"} or any(re.search(r"^x-.*(?:token|signature)$", field.alias, re.I)
                                               for node in nodes for field in node.header_params):
        return "internal"
    if first == "admin" or dep_names & ADMINS or any("administration" in tag.lower() for tag in route.tags):
        return "administrator"
    if first in {"products", "categories"} and any(method not in {"GET", "HEAD"} for method in route.methods):
        return "administrator"
    return "customer-reference"


def explicit_errors(endpoint):
    """Collect literal status codes on this handler. Delegated errors may add other codes."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(endpoint)))
    except (OSError, TypeError):
        return set()
    errors = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or getattr(node.func, "id", "") != "HTTPException":
            continue
        code = next((item.value for item in node.keywords if item.arg == "status_code"),
                    node.args[0] if node.args else None)
        value = code.value if isinstance(code, ast.Constant) else str(getattr(code, "attr", ""))
        match = re.match(r"(?:HTTP_)?([45][0-9]{2})(?:_|$)", str(value))
        if match:
            errors.add(match[1])
    return errors


REQUEST_EXAMPLES = {
    ("POST", "/auth/register"): {"email": "avery@example.test", "password": "{{customerPassword}}", "first_name": "Avery", "last_name": "Rao"},
    ("POST", "/auth/login"): {"username": "avery@example.test", "password": "{{customerPassword}}"},
    ("POST", "/orders"): {"address_id": "00000000-0000-4000-8000-000000000101"},
    ("POST", "/cart/items"): {"product_id": "00000000-0000-4000-8000-000000000102", "quantity": 1},
    ("POST", "/support/tickets"): {"category": "general", "subject": "Product care question", "message": "How should I clean the sample mug?"},
}
RESPONSE_EXAMPLES = {
    ("GET", "/products"): {"items": [], "total": 0, "offset": 0, "limit": 20, "facets": {}},
    ("GET", "/shipments"): {"items": [], "total": 0, "offset": 0, "limit": 20},
    ("GET", "/support/tickets"): {"items": [], "total": 0, "offset": 0, "limit": 20},
}
ERRORS = {"400": "Invalid request or operation", "401": "Authentication required or no longer valid",
          "403": "Request denied", "404": "Resource unavailable", "409": "Operation conflicts with the current state",
          "422": "Validation failed", "429": "Request rate exceeded", "503": "Required dependency temporarily unavailable"}


def spec(app, entries):
    document = get_openapi(title=app.title, version=app.version, description=app.description, routes=entries)
    lookup = {(method.upper(), route.path_format): route for route in entries for method in route.methods}
    actual = {(method.upper(), path) for path, item in document["paths"].items() for method in item if method in METHODS}
    if actual != set(lookup):
        raise RuntimeError("OpenAPI and registered route methods differ")
    for (method, path), route in lookup.items():
        operation = document["paths"][path][method.lower()]
        operation["x-access"] = privilege(route)
        errors = explicit_errors(route.endpoint)
        if operation.get("security"):
            errors.add("401")
        if operation["x-access"] == "administrator":
            errors.add("403")
        for code in sorted(errors):
            operation["responses"].setdefault(code, {"description": ERRORS.get(code, "Operation error")})
        for media in operation.get("requestBody", {}).get("content", {}).values():
            if (method, path) in REQUEST_EXAMPLES:
                media.setdefault("example", REQUEST_EXAMPLES[method, path])
        media = operation["responses"].get("200", {}).get("content", {}).get("application/json")
        if media is not None and (method, path) in RESPONSE_EXAMPLES:
            media.setdefault("example", RESPONSE_EXAMPLES[method, path])
    return document


def database_models():
    if sys.argv[1:] == ["cart"]:
        return {}
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.orm import DeclarativeBase
    from sqlalchemy.schema import CreateIndex

    dialect = postgresql.dialect()
    metadata = {}
    for module in tuple(sys.modules.values()):
        if module is None or not getattr(module, "__name__", "").startswith("app."):
            continue
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, DeclarativeBase) and hasattr(value, "metadata"):
                metadata.update(value.metadata.tables)
    result = {}
    for name, table in sorted(metadata.items()):
        result[name] = {
            "columns": [{"name": column.name, "type": str(column.type.compile(dialect=dialect)),
                         "nullable": column.nullable, "primary_key": column.primary_key,
                         "references": sorted(fk.target_fullname for fk in column.foreign_keys)} for column in table.columns],
            "constraints": sorted([{"type": type(item).__name__, "name": item.name,
                                    "columns": list(item.columns.keys()),
                                    **({"expression": str(item.sqltext)} if hasattr(item, "sqltext") else {}),
                                    **({"on_delete": item.ondelete} if getattr(item, "ondelete", None) else {})}
                                   for item in table.constraints], key=lambda item: (item["type"], item["name"] or "", item["columns"])),
            "indexes": sorted(str(CreateIndex(item).compile(dialect=dialect)) for item in table.indexes),
        }
    return result


if __name__ == "__main__":
    from app.main import app
    if any(getattr(route, "path", None) in {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
           for route in app.routes):
        raise RuntimeError("A documentation route is exposed when documentation is disabled")
    entries = routes(app)
    full = spec(app, entries)
    if {(path, method) for path, item in full["paths"].items() for method in item if method in METHODS} != {
        (path, method) for path, item in app.openapi()["paths"].items() for method in item if method in METHODS
    }:
        raise RuntimeError("Reference route coverage differs from the service's own schema")
    public = spec(app, [entry for entry in entries if privilege(entry) == "customer-reference"])
    print(json.dumps({"public": public, "private": full, "database": database_models()}))
