import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Product
from app.seed import seed_catalog


@pytest.mark.asyncio
async def test_seed_catalog_is_repeatable_and_populates_catalog_api(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    async with db_session.begin():
        first_run = await seed_catalog(
            db_session,
            image_base_url="http://localhost:3000/product-images",
        )
    async with db_session.begin():
        second_run = await seed_catalog(
            db_session,
            image_base_url="http://localhost:3000/product-images",
        )

    assert first_run == (6, 36)
    assert second_run == (0, 0)
    assert len((await db_session.scalars(select(Category))).all()) == 6
    assert len((await db_session.scalars(select(Product))).all()) == 36

    categories = (await client.get("/categories")).json()
    assert len(categories) == 6
    furniture_id = next(item["id"] for item in categories if item["name"] == "Furniture")

    first_page = await client.get("/products", params={"offset": 0, "limit": 12})
    second_page = await client.get("/products", params={"offset": 12, "limit": 12})
    assert first_page.status_code == second_page.status_code == 200
    assert first_page.json()["total"] == 36
    assert len(first_page.json()["items"]) == 12
    assert len(second_page.json()["items"]) == 12
    assert {
        item["id"] for item in first_page.json()["items"]
    }.isdisjoint(item["id"] for item in second_page.json()["items"])

    furniture = await client.get(
        "/products",
        params={"category_id": furniture_id, "limit": 100},
    )
    assert furniture.json()["total"] == 6
    assert all(item["category_id"] == furniture_id for item in furniture.json()["items"])

    search = await client.get("/products", params={"q": "FRN-001"})
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["sku"] == "FRN-001"

    price_range = await client.get(
        "/products",
        params={"min_price": "1000", "max_price": "2500", "limit": 100},
    )
    assert price_range.json()["items"]
    assert all(
        1000 <= float(item["price"]) <= 2500
        for item in price_range.json()["items"]
    )
