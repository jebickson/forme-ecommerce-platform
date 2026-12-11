"""Catalog-only PostgreSQL transfer. Existing category and SKU rows are preserved."""

import argparse
import asyncio
from ipaddress import ip_address
from pathlib import Path
import re
import sys
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.database import AsyncSessionLocal, engine
from app.models import Category, Product
from app.schemas import CategoryCreate, InputModel, ProductCreate
from app.seed import seed_catalog

MAX_BYTES = 16 * 1024 * 1024
ASSET = re.compile(r"/product-images/[\w.-]+\Z", re.ASCII)


class CatalogCategory(CategoryCreate):
    id: UUID


class CatalogProduct(ProductCreate):
    id: UUID


class Catalog(InputModel):
    version: Literal[1]
    categories: list[CatalogCategory] = Field(max_length=512)
    products: list[CatalogProduct] = Field(max_length=20_000)


def storefront_origin(value):
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Supply the public HTTPS storefront origin")
    return value.rstrip("/")


def image_url(value, origin=None):
    if value is None:
        return None
    url = urlsplit(str(value))
    if url.username or url.password or url.query or url.fragment:
        raise ValueError("Catalog image URLs cannot contain credentials, queries or fragments")
    if url.hostname in {"localhost", "127.0.0.1", "::1"}:
        if ASSET.fullmatch(url.path):
            return origin + url.path if origin else str(value)
        raise ValueError("Copy local catalog images into the storefront assets before importing")
    if url.scheme != "https":
        raise ValueError("Catalog image URLs must use HTTPS or a bundled local product image")
    hostname = url.hostname or ""
    try:
        address = ip_address(hostname)
    except ValueError:
        if "." not in hostname or hostname.endswith((".local", ".internal", ".localhost")):
            raise ValueError("Catalog image URLs must reference public assets") from None
    else:
        if not address.is_global:
            raise ValueError("Catalog image URLs must reference public assets")
    return str(value)


def ordered_categories(catalog):
    ids = {item.id for item in catalog.categories}
    if (len(ids) != len(catalog.categories) or len({item.name for item in catalog.categories}) != len(ids)
            or len({item.id for item in catalog.products}) != len(catalog.products)
            or len({item.sku for item in catalog.products}) != len(catalog.products)):
        raise ValueError("Catalog has duplicate IDs, categories or SKUs")
    if any(item.category_id is not None and item.category_id not in ids for item in catalog.products):
        raise ValueError("Catalog has a product with a missing category")
    remaining = dict.fromkeys(item.id for item in catalog.categories)
    while remaining:
        ready = [item for item in catalog.categories if item.id in remaining and item.parent_id not in remaining]
        if not ready or any(item.parent_id is not None and item.parent_id not in ids for item in ready):
            raise ValueError("Catalog has a missing or circular category parent")
        for item in ready:
            del remaining[item.id]
            yield item


async def transfer(session, catalog, origin, *, apply=False):
    categories = list(ordered_categories(catalog))
    category_images = {item.id: image_url(item.image_url, origin) for item in categories}
    product_images = {item.id: [image_url(url, origin) for url in item.image_urls] for item in catalog.products}
    if apply and session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SET LOCAL lock_timeout = '5s'"))
        await session.execute(text("LOCK TABLE categories, products IN SHARE ROW EXCLUSIVE MODE"))
    existing_categories = list((await session.scalars(select(Category))).all())
    existing_products = (await session.execute(select(Product.id, Product.sku))).all()
    names = {row.name: row.id for row in existing_categories}
    category_ids = {row.id: row.name for row in existing_categories}
    skus = {row.sku for row in existing_products}
    product_ids = {row.id: row.sku for row in existing_products}
    if (any(item.id in category_ids and category_ids[item.id] != item.name for item in categories)
            or any(item.id in product_ids and product_ids[item.id] != item.sku for item in catalog.products)):
        raise ValueError("A catalog ID already belongs to a different category or product")
    target = {}
    counts = {"categories_to_create": 0, "products_to_create": 0}
    for item in categories:
        target[item.id] = names.get(item.name, item.id)
        if item.name not in names:
            counts["categories_to_create"] += 1
            if apply:
                values = item.model_dump()
                values.update(parent_id=target.get(item.parent_id), image_url=category_images[item.id])
                session.add(Category(**values))
                await session.flush()
    for item in catalog.products:
        if item.sku not in skus:
            counts["products_to_create"] += 1
            if apply:
                values = item.model_dump()
                values.update(category_id=target.get(item.category_id), image_urls=product_images[item.id])
                session.add(Product(**values))
    return counts


async def run(options):
    if options.action == "import":
        if options.file.stat().st_size > MAX_BYTES:
            raise ValueError("Catalog file exceeds 16 MiB")
        catalog = Catalog.model_validate_json(options.file.read_bytes())
        origin = storefront_origin(options.origin)
    async with AsyncSessionLocal() as session, session.begin():
        if options.action == "status":
            categories = await session.scalar(select(func.count()).select_from(Category))
            products = await session.scalar(select(func.count()).select_from(Product))
            visible = await session.scalar(select(func.count()).select_from(Product).where(Product.is_active, Product.is_published))
            output = f"categories={categories} products={products} active_published={visible}\n"
        elif options.action == "export":
            if session.get_bind().dialect.name == "postgresql":
                await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            category_rows = (await session.scalars(select(Category).order_by(Category.id))).all()
            product_rows = (await session.scalars(select(Product).order_by(Product.id))).all()
            result = Catalog(version=1, categories=[CatalogCategory.model_validate(row, from_attributes=True) for row in category_rows],
                             products=[CatalogProduct.model_validate(row, from_attributes=True) for row in product_rows])
            for item in result.categories:
                image_url(item.image_url)
            for item in result.products:
                for url in item.image_urls:
                    image_url(url)
            payload = result.model_dump_json(indent=2) + "\n"
            if len(payload.encode("utf-8")) > MAX_BYTES:
                raise ValueError("Catalog file exceeds 16 MiB")
            output = payload
        elif options.action == "seed":
            if session.get_bind().dialect.name == "postgresql":
                await session.execute(text("SET LOCAL lock_timeout = '5s'"))
                await session.execute(text("LOCK TABLE categories, products IN SHARE ROW EXCLUSIVE MODE"))
            categories, products = await seed_catalog(session, storefront_origin(options.origin) + "/product-images")
            output = f"categories_created={categories} products_created={products}\n"
        else:
            counts = await transfer(session, catalog, origin, apply=options.apply)
            output = " ".join(f"{key}={value}" for key, value in counts.items()) + "\n"
    print(output, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "export"):
        actions.add_parser(action)
    seed = actions.add_parser("seed")
    seed.add_argument("--origin", required=True)
    source = actions.add_parser("import")
    source.add_argument("file", type=Path)
    source.add_argument("--origin", required=True)
    source.add_argument("--apply", action="store_true", help="Commit the catalog. The default previews insertion counts.")
    options = parser.parse_args()

    async def execute():
        try:
            await run(options)
        finally:
            await engine.dispose()

    try:
        asyncio.run(execute())
    except (ValidationError, OSError, SQLAlchemyError):
        sys.exit("Catalog operation failed. Check file format, database connectivity and permissions.")
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
