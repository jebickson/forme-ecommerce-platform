import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import TypeAdapter

from app.catalog_cache import public_snapshot
from app.dependencies import AdminUser, CatalogServiceDep
from app.schemas import ProductCreate, ProductPage, ProductResponse, ProductUpdate
from app.search import query_products, record_search, normalize_query
from app.routers.search import enforce_rate_limit

router = APIRouter(prefix="/products", tags=["Products"])
admin_router = APIRouter(prefix="/admin/products", tags=["Product Administration"])
product_page_schema = TypeAdapter(ProductPage)


@admin_router.get("/metrics")
async def product_metrics(
    service: CatalogServiceDep,
    _admin_user_id: AdminUser,
    low_stock_threshold: Annotated[int, Query(ge=0, le=100)] = 5,
) -> dict[str, int]:
    return await service.admin_metrics(low_stock_threshold)


@admin_router.get("", response_model=ProductPage)
async def admin_list_products(
    service: CatalogServiceDep,
    _admin_user_id: AdminUser,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    category_id: uuid.UUID | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProductPage:
    products, total, facets = await query_products(
        service.session, query=q, category_id=category_id, subcategory_id=None,
        min_price=min_price, max_price=max_price, min_rating=None,
        availability=None, discounted=None, sort="newest", attributes={},
        offset=offset, limit=limit, include_unpublished=True,
    )
    return ProductPage(items=products, total=total, offset=offset, limit=limit, facets=facets)


@router.get("", response_model=ProductPage)
async def list_products(
    request: Request,
    service: CatalogServiceDep,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    category_id: uuid.UUID | None = None,
    subcategory_id: uuid.UUID | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    min_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    availability: Annotated[str | None, Query(pattern="^(in_stock|out_of_stock)$")] = None,
    discounted: bool | None = None,
    sort: Annotated[str, Query(pattern="^(relevance|price_asc|price_desc|newest|popularity|rating)$")] = "relevance",
    attribute: list[str] | None = Query(default=None, max_length=30),
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProductPage:
    await enforce_rate_limit(request)
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=422,
            detail="min_price cannot be greater than max_price",
        )
    attributes: dict[str, str] = {}
    for item in attribute or []:
        if ":" not in item or len(item) > 260:
            raise HTTPException(status_code=422, detail="Attributes must use key:value format.")
        key, value = item.split(":", 1)
        if not key.strip() or not value.strip():
            raise HTTPException(status_code=422, detail="Attribute names and values cannot be blank.")
        attributes[key.strip()[:60]] = value.strip()[:200]
    async def load() -> ProductPage:
        products, total, facets = await query_products(
            service.session, query=q, category_id=category_id,
            subcategory_id=subcategory_id, min_price=min_price,
            max_price=max_price, min_rating=min_rating,
            availability=availability, discounted=discounted,
            sort=sort, attributes=attributes, offset=offset, limit=limit,
        )
        if q and normalize_query(q):
            await record_search(service.session, q, total)
        return ProductPage(items=products, total=total, offset=offset, limit=limit, facets=facets)

    # Keep arbitrary searches, activity-based rankings and deep pages out of Redis.
    if (not q and not attributes and offset == 0 and limit in {4, 8, 12, 20, 24}
            and sort in {"relevance", "newest"}
            and all(value is None for value in (category_id, subcategory_id, min_price, max_price,
                                                min_rating, availability, discounted))):
        return await public_snapshot(request, service.session, "products", f"{limit}", product_page_schema, load)
    return await load()


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: uuid.UUID,
    service: CatalogServiceDep,
) -> ProductResponse:
    product = await service.get_product(product_id)
    if not product.is_active or not product.is_published:
        raise HTTPException(status_code=404, detail="Product not found")
    return ProductResponse.model_validate(product)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_product(
    data: ProductCreate,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> ProductResponse:
    product = await service.create_product(data, actor_id=admin_user_id)
    await service.record_admin_action(
        admin_user_id,
        "product.created",
        "product",
        product.id,
        {
            "name": product.name,
            "sku": product.sku,
            "stock_quantity": product.stock_quantity,
        },
    )
    return ProductResponse.model_validate(product)


@router.patch("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: uuid.UUID,
    data: ProductUpdate,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> ProductResponse:
    product = await service.update_product(product_id, data, actor_id=admin_user_id)
    await service.record_admin_action(
        admin_user_id,
        "product.updated",
        "product",
        product.id,
        {
            "name": product.name,
            "sku": product.sku,
            "stock_quantity": product.stock_quantity,
        },
    )
    return ProductResponse.model_validate(product)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: uuid.UUID,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> Response:
    product = await service.get_product(product_id)
    await service.delete_product(product_id)
    await service.record_admin_action(
        admin_user_id,
        "product.deleted",
        "product",
        product_id,
        {"name": product.name, "sku": product.sku},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
