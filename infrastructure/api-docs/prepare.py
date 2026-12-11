"""Prepare local API assets and validate public and optionally private documentation."""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.request import urlopen

from generate import PRIVATE, PUBLIC, ROOT, SERVICES, TOOLS, write_json
from reference import SCHEMA, collection, environment, schema

POSTMAN_DIGEST = "0b99c704ae77a22cdedc841b67212eae9d72cc1fe24389d21b8c6e9ec05889df"
POSTMAN_SCHEMA = ROOT / ".local-backups/postman-collection-v2.1.schema.json"
SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:rzp_(?:live|test)_|xkeysib-|gh[pousr]_|ghs_|re_)[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"postgres(?:ql)?(?:\+\w+)?://[\w.%-]+:[^\s\"'@<>/]{12,}@", re.I),
)


def prepare_assets():
    node = TOOLS / "node_modules"
    output = ROOT / ".local-backups/api-docs-assets"
    output.mkdir(parents=True, exist_ok=True)
    for relative in ("swagger-ui-dist/swagger-ui-bundle.js", "swagger-ui-dist/swagger-ui.css", "redoc/bundles/redoc.standalone.js"):
        shutil.copyfile(node / relative, output / Path(relative).name)
    for relative, filename in (("swagger-ui-dist/LICENSE", "swagger-ui-LICENSE.txt"), ("redoc/LICENSE", "redoc-LICENSE.txt")):
        shutil.copyfile(node / relative, output / filename)
    (output / "shop-docs.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="12" fill="#526b56"/><path d="M19 27h26l3 25H16zM25 27v-5a7 7 0 0 1 14 0v5" fill="none" stroke="#fff" stroke-width="3"/></svg>',
        encoding="utf-8",
    )
    print("Prepared locally served Swagger UI and ReDoc assets.")


def postman_schema():
    if not POSTMAN_SCHEMA.exists():
        POSTMAN_SCHEMA.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(SCHEMA, timeout=20) as response:
            content = response.read(200_000)
        if hashlib.sha256(content).hexdigest() != POSTMAN_DIGEST:
            raise RuntimeError("Postman schema digest changed. Review before updating the pinned digest.")
        POSTMAN_SCHEMA.write_bytes(content)
    content = POSTMAN_SCHEMA.read_bytes()
    if hashlib.sha256(content).hexdigest() != POSTMAN_DIGEST:
        raise RuntimeError("Postman validation schema checksum failed")
    return json.loads(content)


def scan(path):
    if not path.is_file() or path.suffix not in {".md", ".json", ".html"}:
        return
    data = path.read_text(encoding="utf-8")
    if any(pattern.search(data) for pattern in SECRETS):
        raise RuntimeError(f"Possible credential in {path.relative_to(ROOT)}")


def validate(private=False, site=False):
    from jsonschema import Draft4Validator, Draft202012Validator
    from openapi_spec_validator import validate as validate_openapi

    validator = Draft4Validator(postman_schema())
    operations = 0
    for service in SERVICES:
        public = schema(service)
        validate_openapi(public)
        for path, methods in public["paths"].items():
            if path.split("/")[1] in {"admin", "internal", "webhooks"}:
                raise RuntimeError(f"Restricted route included in customer reference for {service}")
            for operation in methods.values():
                if operation.get("x-access") != "customer-reference":
                    raise RuntimeError(f"Restricted method included in customer reference for {service}")
                operations += 1
                for media in [*operation.get("requestBody", {}).get("content", {}).values(),
                              *operation["responses"].get("200", {}).get("content", {}).values()]:
                    if "example" in media:
                        example_schema = {"components": public.get("components", {}), "allOf": [media["schema"]]}
                        Draft202012Validator(example_schema).validate(media["example"])
        validator.validate(collection(service))
        if private:
            validate_openapi(schema(service, private=True))
    if private:
        validator.validate(collection())
        for path in PRIVATE.rglob("*.json"):
            scan(path)
    values = environment()["values"]
    if len({item["key"] for item in values}) != len(values) or any(item.get("type") == "secret" and item["value"] for item in values):
        raise RuntimeError("Environment template has duplicate keys or prefilled credentials")
    for source in (PUBLIC.parent, ROOT):
        paths = source.rglob("*") if source == PUBLIC.parent else source.glob("*.md")
        for path in paths:
            scan(path)
    if site:
        output = ROOT / ".local-backups/documentation-site"
        if not (output / "index.html").exists():
            raise RuntimeError("Build the site before scanning it")
        for path in output.rglob("*"):
            if path.is_file() and (path.name.startswith(".env") or path.suffix in {".sql", ".pem", ".dump"} or "documentation-private" in path.parts):
                raise RuntimeError("Unexpected private artifact in the published site")
            scan(path)
    print(f"Validated 8 customer OpenAPI specifications ({operations} operations), examples and Postman collections.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("assets", "private", "validate"))
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--site", action="store_true")
    options = parser.parse_args()
    if options.command == "assets":
        prepare_assets()
    elif options.command == "private":
        write_json(PRIVATE / "administrator.postman_collection.json", collection())
        write_json(PRIVATE / "isolated.postman_environment.json", environment())
        validate(private=True)
    else:
        validate(private=options.private, site=options.site)


if __name__ == "__main__":
    main()
