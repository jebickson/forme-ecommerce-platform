"""Build readable reference pages and safe, fixture-only Postman collections."""
import ast
import json
import re

from generate import PRIVATE, PUBLIC, ROOT, SERVICES

SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
EXAMPLES = {
    "user": [("POST", "/auth/register"), ("POST", "/auth/login"), ("GET", "/users/me"), ("POST", "/auth/refresh")],
    "product": [("GET", "/products"), ("GET", "/categories"), ("GET", "/products/{product_id}")],
    "cart": [("GET", "/cart"), ("POST", "/cart/items")],
    "order": [("GET", "/orders"), ("POST", "/orders")],
    "payment": [("GET", "/payments")],
    "delivery": [("GET", "/shipments"), ("GET", "/shipments/orders/{order_id}")],
    "notification": [("GET", "/notifications"), ("GET", "/notifications/unread-count")],
    "support": [("GET", "/support/tickets"), ("POST", "/support/tickets")],
}
VARS = {"product_id": "productId", "order_id": "orderId"}
METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema(service, private=False):
    return read((PRIVATE if private else PUBLIC) / "openapi" / f"{service}.json")


def request_item(service, method, path, operation, *, admin=False):
    responses = operation["responses"]
    expected = [int(code) for code in responses if code.isdecimal() and code.startswith("2")]
    if not expected:
        raise ValueError(f"No documented success response for {method} {path}")
    fragment = re.sub(r"\{(\w+)\}", lambda match: "{{" + VARS[match[1]] + "}}", path)
    headers = [{"key": "Accept", "value": "application/json"}]
    if operation.get("security"):
        token = "administratorToken" if admin else "accessToken"
        headers.append({"key": "Authorization", "value": "Bearer {{" + token + "}}"})
    if method == "POST" and path == "/orders":
        headers.append({"key": "Idempotency-Key", "value": "{{idempotencyKey}}"})
    query = "?limit=12&offset=0&q=mug&availability=in_stock&sort=price_asc" if method == "GET" and path == "/products" else ""
    request = {"method": method, "url": "{{" + service + "Url}}" + fragment + query, "header": headers,
               "description": operation.get("description", operation["summary"])}
    if method == "POST":
        content = operation.get("requestBody", {}).get("content", {})
        media = next(iter(content), None)
        example = content.get(media, {}).get("example", {})
        if path == "/auth/login":
            role = "administrator" if admin else "customer"
            fields = {"username": "{{" + role + "Email}}", "password": "{{" + role + "Password}}"}
            if admin:
                fields["otp"] = "{{administratorOtp}}"
            request["body"] = {"mode": "urlencoded", "urlencoded": [{"key": key, "value": value} for key, value in fields.items()]}
        else:
            if path == "/auth/register":
                example = {**example, "email": "{{customerEmail}}"}
            if path == "/cart/items":
                example = {**example, "product_id": "{{productId}}"}
            if path == "/orders":
                example = {**example, "address_id": "{{addressId}}"}
            if path == "/auth/refresh":
                example = {"refresh_token": "{{refreshToken}}"}
            request["body"] = {"mode": "raw", "raw": json.dumps(example, indent=2), "options": {"raw": {"language": "json"}}}
            headers.append({"key": "Content-Type", "value": "application/json"})
    script = [f'pm.test("Documented success response", () => pm.expect({expected}).to.include(pm.response.code));',
              'if (pm.response.code >= 200 && pm.response.code < 300 && pm.response.code !== 204) {',
              '  pm.test("JSON response", () => pm.response.to.be.json);', "}"]
    if path in {"/auth/login", "/auth/refresh"}:
        access = "administratorToken" if admin else "accessToken"
        refresh = "administratorRefreshToken" if admin else "refreshToken"
        script += ['if (pm.response.code === 200) {', '  const tokens = pm.response.json();',
                   '  pm.test("Token pair returned", () => { pm.expect(tokens.access_token).to.be.a("string"); pm.expect(tokens.refresh_token).to.be.a("string"); });',
                   f'  pm.environment.set("{access}", tokens.access_token);',
                   f'  pm.environment.set("{refresh}", tokens.refresh_token);', '}']
    return {"name": f"{service.title()} · {operation['summary']}", "request": request,
            "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": script}}]}


def collection(service=None):
    def operation(name, method, path, private=False):
        return schema(name, private)["paths"][path][method.lower()]

    if service:
        items = [request_item(service, method, path, operation(service, method, path)) for method, path in EXAMPLES[service]]
        label = service.title()
    else:
        items = [request_item("user", "POST", "/auth/login", operation("user", "POST", "/auth/login"), admin=True)]
        for name in SERVICES:
            for path, methods in schema(name, private=True)["paths"].items():
                get = methods.get("get", {})
                if (get.get("x-access") == "administrator" and "{" not in path
                        and not any(param.get("required") and param.get("in") == "query" for param in get.get("parameters", []))):
                    items.append(request_item(name, "GET", path, get, admin=True))
                    break
        label = "Administrator (local only)"
    return {"info": {"name": f"JebicksonShop · {label}", "schema": SCHEMA,
                     "description": "Fictional API examples. The pre-request guard only permits isolated loopback fixture ports."},
            "event": [{"listen": "prerequest", "script": {"type": "text/javascript", "exec": [
                'const target = pm.variables.replaceIn(pm.request.url.toString());',
                r'const fixtureOrigin = /^http:\/\/127\.0\.0\.1:1820[1-8]\//.test(target);',
                'const writesEnabled = pm.environment.get("allowFixtureWrites") === "true";',
                'if (!fixtureOrigin || (!writesEnabled && !["GET", "HEAD"].includes(pm.request.method))) pm.execution.skipRequest();',
            ]}}], "item": items}


def environment():
    values = [{"key": name + "Url", "value": f"http://127.0.0.1:{18201 + idx}", "enabled": True}
              for idx, name in enumerate(SERVICES)]
    fixtures = {"customerEmail": "avery@example.test", "administratorEmail": "operator@example.test", "allowFixtureWrites": "false",
                "idempotencyKey": "", "productId": "", "addressId": "", "orderId": ""}
    values.extend({"key": key, "value": value, "enabled": True} for key, value in fixtures.items())
    values.extend({"key": name, "value": "", "type": "secret", "enabled": True} for name in (
        "accessToken", "refreshToken", "administratorToken", "administratorRefreshToken", "administratorOtp",
        "customerPassword", "administratorPassword"))
    return {"name": "JebicksonShop isolated loopback", "values": values, "_postman_variable_scope": "environment"}


def operation_page(service):
    document = schema(service)
    lines = [f"# {document['info']['title']}", document['info'].get('description', ''),
             f"[Download the customer OpenAPI specification](specs/{service}.json) · [Postman collection](collections/{service}.postman_collection.json)",
             "Access shown here describes authorization on the service. Individual operations can also require resource ownership."]
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            if method not in METHODS:
                continue
            params = operation.get("parameters", [])
            labels = ", ".join(f"`{param['name']}` ({param['in']}{', required' if param.get('required') else ''})" for param in params)
            statuses = ", ".join(operation["responses"])
            access = "Access token" if operation.get("security") else "No bearer scheme declared"
            lines.extend([f"## {method.upper()} `{path}`", operation.get("description", operation["summary"]),
                          f"**Security:** {access}. **Documented responses:** {statuses}." + (f" **Parameters:** {labels}." if labels else "")])
            for heading, content in (("Request", operation.get("requestBody", {}).get("content", {})),
                                     ("Response", operation["responses"].get("200", {}).get("content", {}))):
                for media in content.values():
                    if "example" in media:
                        lines.append(f"{heading} example\n\n```json\n{json.dumps(media['example'], indent=2)}\n```")
    return "\n\n".join(lines) + "\n"


def migrations(service):
    entries = []
    for file in sorted((ROOT / "services" / f"{service}-service" / "alembic/versions").glob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        changes = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or getattr(getattr(node.func, "value", None), "id", "") != "op":
                continue
            name = node.func.attr
            if name.startswith("create_") and name != "create_table":
                arguments = [item.value for item in node.args[:2] if isinstance(item, ast.Constant) and isinstance(item.value, str)]
                changes.append(name + (" " + " on ".join(arguments) if arguments else ""))
            elif name == "execute":
                changes.append("raw SQL present")
        if changes:
            entries.append((file.stem, sorted(set(changes))))
    return entries


def database_page(service):
    models = read(PUBLIC / "models" / f"{service}.json")
    if not models:
        return "# Cart storage\n\nCart owns Redis-backed cart state and has no SQLAlchemy tables or Alembic migrations.\n"
    graph = ["erDiagram"]
    text = [f"# {service.title()} database", "Generated from registered SQLAlchemy metadata. The Alembic migration graph defines the deployed schema."]
    relationships = set()
    for name, table in models.items():
        graph.append(f"    {name} {{")
        rows = [f"## `{name}`", "| Column | PostgreSQL type | Nullable | Key | References |\n| --- | --- | --- | --- | --- |"]
        for column in table["columns"]:
            pk, refs = column["primary_key"], column["references"]
            keys = ", ".join([*(["PK"] if pk else []), *(["FK"] if refs else [])])
            rows[1] += f"\n| `{column['name']}` | `{column['type']}` | {'Yes' if column['nullable'] else 'No'} | {keys or '—'} | {', '.join(f'`{ref}`' for ref in refs) or '—'} |"
            type_name = re.split(r"[ (]", column["type"])[0].replace("[]", "_ARRAY")
            graph.append(f"        {type_name} {column['name']}" + (" " + keys if keys else ""))
            unique = any(item["type"] in {"PrimaryKeyConstraint", "UniqueConstraint"} and item["columns"] == [column["name"]] for item in table["constraints"])
            for ref in refs:
                parent = ref.split(".")[0]
                left = "o|" if column["nullable"] else "||"
                right = "o|" if unique else "o{"
                if parent in models:
                    relationships.add(f'    {parent} {left}--{right} {name} : "{column["name"]}"')
        graph.append("    }")
        for item in table["constraints"]:
            rows.append(f"- {item['type']} `{item['name'] or '(unnamed)'}` on `{', '.join(item['columns']) or 'expression'}`"
                        + (f". Expression `{item['expression']}`" if "expression" in item else "")
                        + (f". On delete `{item['on_delete']}`" if "on_delete" in item else ""))
        rows.extend(f"- Index `{index}`" for index in table["indexes"])
        text.extend([rows[0], rows[1], "\n".join(rows[2:])])
    text[2:2] = ["```mermaid\n" + "\n".join([*graph, *sorted(relationships)]) + "\n```"]
    changes = migrations(service)
    if changes:
        text.extend(["## Migration DDL to review", "\n".join(f"- `{name}` · {'; '.join(items)}" for name, items in changes)])
    return "\n\n".join(text) + "\n"
