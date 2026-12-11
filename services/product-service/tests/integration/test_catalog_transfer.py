from uuid import uuid4

import pytest
from sqlalchemy import select

from app.catalog_transfer import Catalog, image_url, ordered_categories, transfer
from app.models import Category, Product


@pytest.mark.asyncio
async def test_catalog_transfer_previews_then_inserts_without_overwriting(db_session):
    parent, child, product = uuid4(), uuid4(), uuid4()
    catalog = Catalog.model_validate({
        "version": 1,
        "categories": [{"id": child, "name": "Child", "parent_id": parent},
                       {"id": parent, "name": "Parent"}],
        "products": [{"id": product, "category_id": child, "sku": "FIXTURE-1",
                      "name": "Catalog fixture", "price": "25.50", "stock_quantity": 8,
                      "is_published": False, "attributes": {"material": "oak"}, "tags": ["sample"],
                      "image_urls": ["http://localhost:3000/product-images/furniture.jpg"]}],
    })
    origin = "https://shop.example.test"
    async with db_session.begin():
        assert await transfer(db_session, catalog, origin) == {"categories_to_create": 2, "products_to_create": 1}
        assert (await db_session.scalars(select(Product))).all() == []
        await transfer(db_session, catalog, origin, apply=True)
    async with db_session.begin():
        stored = await db_session.get(Product, product)
        stored.stock_quantity = 2
        assert stored.price == catalog.products[0].price
        assert not stored.is_published
        assert stored.image_urls == [origin + "/product-images/furniture.jpg"]
        assert stored.attributes == {"material": "oak"}
        assert (await db_session.get(Category, child)).parent_id == parent
        assert await transfer(db_session, catalog, origin, apply=True) == {"categories_to_create": 0, "products_to_create": 0}
        assert stored.stock_quantity == 2


def test_catalog_rejects_unknown_fields_cycles_and_private_images():
    identifier = uuid4()
    catalog = Catalog.model_validate({
        "version": 1, "products": [],
        "categories": [{"id": identifier, "name": "Cycle", "parent_id": identifier}],
    })
    with pytest.raises(ValueError, match="circular"):
        list(ordered_categories(catalog))
    for url in ("https://10.0.0.1/image.png", "https://localhost/private.png", "https://assets.example.test/a?token=x"):
        with pytest.raises(ValueError):
            image_url(url)
    with pytest.raises(ValueError):
        Catalog.model_validate({"version": 1, "categories": [], "products": [], "customers": []})
