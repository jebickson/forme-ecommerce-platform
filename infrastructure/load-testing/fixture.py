"""Bootstrap only synthetic accounts and catalog records inside the isolated network."""
import json
import os
from pathlib import Path
import sys
import uuid

import requests

from safety import endpoint

FIXTURE = Path("/fixture")
ADMIN = "load-admin@example.com"
OUTSIDER = "load-outsider@example.com"


def credentials(email):
    return {"username": email, "password": os.environ["SHOP_LOAD_PASSWORD"]}


def registration(email):
    return {"email": email, "password": os.environ["SHOP_LOAD_PASSWORD"],
            "first_name": "Load", "last_name": "Fixture"}


def call(client, method, service, path, allowed=(200,), **kwargs):
    response = client.request(method, endpoint(service, path), timeout=15, allow_redirects=False, **kwargs)
    if response.status_code not in allowed:
        raise RuntimeError(f"Fixture {method} {service} failed with HTTP {response.status_code}")
    return response.json()


def load_tokens(client, email):
    return call(client, "POST", "user", "/auth/login", data=credentials(email))


def main():
    if os.environ.get("SHOP_LOAD_ISOLATED") != "1" or len(sys.argv) != 2:
        raise RuntimeError("Use the isolated load test runner")
    with requests.Session() as client:
        client.trust_env = False
        if sys.argv[1] == "accounts":
            admin = call(client, "POST", "user", "/auth/register", allowed=(201,), json=registration(ADMIN))
            call(client, "POST", "user", "/auth/register", allowed=(201,), json=registration(OUTSIDER))
            (FIXTURE / "admin-id").write_text(str(uuid.UUID(admin["id"])), encoding="ascii")
        elif sys.argv[1] == "catalog":
            token = load_tokens(client, ADMIN)["access_token"]
            auth = {"Authorization": "Bearer " + token}
            category = call(client, "POST", "product", "/categories", (201,), headers=auth,
                            json={"name": "Load Sample", "description": "Synthetic benchmark products"})
            items = [call(client, "POST", "product", "/products", (201,), headers=auth,
                          json={"name": f"Load Sample Mug {index}", "sku": f"LOAD-{index:04d}", "price": 420,
                                "stock_quantity": 0 if index == 0 else 10000,
                                "category_id": category["id"], "image_urls": []})["id"] for index in range(21)]
            (FIXTURE / "catalog.json").write_text(json.dumps({"sold_out": items[0], "items": items[1:],
                                                               "category": category["id"]}), encoding="ascii")
        else:
            raise ValueError("Unknown fixture step")


if __name__ == "__main__":
    main()
