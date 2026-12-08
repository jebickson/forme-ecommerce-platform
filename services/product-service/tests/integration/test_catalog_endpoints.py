import pytest
from httpx import AsyncClient

from app.config import settings


def product_data(**overrides: object) -> dict[str, object]:
    return {
        "name": "Lightweight Laptop",
        "description": "Portable laptop",
        "sku": "LAPTOP-001",
        "price": "499.99",
        "stock_quantity": 8,
        "image_urls": ["https://example.com/laptop.jpg"],
        **overrides,
    }


async def test_product_crud_search_and_pagination(
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    category_response = await client.post(
        "/categories",
        json={"name": "Electronics"},
        headers=auth_headers,
    )
    assert category_response.status_code == 201
    category_id = category_response.json()["id"]

    created = await client.post(
        "/products",
        json=product_data(category_id=category_id),
        headers=auth_headers,
    )
    assert created.status_code == 201
    product = created.json()
    product_id = product["id"]
    assert product["price"] == "499.99"
    assert product["image_urls"] == ["https://example.com/laptop.jpg"]

    second = await client.post(
        "/products",
        json=product_data(name="Laptop Sleeve", sku="SLEEVE-001", price="24.50"),
        headers=auth_headers,
    )
    assert second.status_code == 201

    search = await client.get(
        "/products",
        params={"q": "laptop", "category_id": category_id, "limit": 1},
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["id"] == product_id

    updated = await client.patch(
        f"/products/{product_id}",
        json={"price": "449.95", "stock_quantity": 5, "stock_adjustment_reason": "Warehouse count correction"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["price"] == "449.95"
    assert updated.json()["stock_quantity"] == 5

    fetched = await client.get(f"/products/{product_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == product_id

    deleted = await client.delete(
        f"/products/{product_id}",
        headers=auth_headers,
    )
    assert deleted.status_code == 204
    assert (await client.get(f"/products/{product_id}")).status_code == 404


async def test_product_mutations_require_access_token(
    client: AsyncClient,
    auth_headers: dict[str, str],
    refresh_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = await client.post(
        "/products",
        json=product_data(),
        headers=auth_headers,
    )
    product_id = created.json()["id"]

    no_token = await client.post("/products", json=product_data(sku="NO-TOKEN"))
    assert no_token.status_code == 401
    assert (
        await client.patch(f"/products/{product_id}", json={"stock_quantity": 1})
    ).status_code == 401
    assert (await client.delete(f"/products/{product_id}")).status_code == 401

    refresh_response = await client.post(
        "/products",
        json=product_data(sku="REFRESH-TOKEN"),
        headers={"Authorization": f"Bearer {refresh_token}"},
    )
    assert refresh_response.status_code == 401

    monkeypatch.setattr(settings, "admin_user_ids", "")
    assert (
        await client.post(
            "/products",
            json=product_data(sku="NON-ADMIN"),
            headers=auth_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/products/{product_id}",
            json={"stock_quantity": 1},
            headers=auth_headers,
        )
    ).status_code == 403
    assert (
        await client.delete(f"/products/{product_id}", headers=auth_headers)
    ).status_code == 403


async def test_product_input_validation_and_duplicate_sku(
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    negative_price = await client.post(
        "/products",
        json=product_data(price="-1.00"),
        headers=auth_headers,
    )
    assert negative_price.status_code == 422

    negative_stock = await client.post(
        "/products",
        json=product_data(stock_quantity=-1),
        headers=auth_headers,
    )
    assert negative_stock.status_code == 422

    invalid_image = await client.post(
        "/products",
        json=product_data(image_urls=["not-a-url"]),
        headers=auth_headers,
    )
    assert invalid_image.status_code == 422

    assert (
        await client.post("/products", json=product_data(), headers=auth_headers)
    ).status_code == 201
    duplicate = await client.post(
        "/products",
        json=product_data(name="Other", sku="LAPTOP-001"),
        headers=auth_headers,
    )
    assert duplicate.status_code == 409


async def test_category_crud_and_referenced_delete_conflict(
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    created = await client.post(
        "/categories",
        json={"name": "  Accessories  ", "description": "Accessories"},
        headers=auth_headers,
    )
    assert created.status_code == 201
    category = created.json()
    assert category["name"] == "Accessories"

    product = await client.post(
        "/products",
        json=product_data(category_id=category["id"]),
        headers=auth_headers,
    )
    assert product.status_code == 201
    assert (
        await client.delete(
            f"/categories/{category['id']}",
            headers=auth_headers,
        )
    ).status_code == 409

    updated = await client.patch(
        f"/categories/{category['id']}",
        json={"description": "Updated"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Updated"
    assert (await client.get("/categories")).json()[0]["id"] == category["id"]
