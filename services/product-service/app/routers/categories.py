import uuid

from fastapi import APIRouter, Request, Response, status
from pydantic import TypeAdapter

from app.catalog_cache import public_snapshot
from app.dependencies import AdminUser, CatalogServiceDep
from app.schemas import CategoryCreate, CategoryResponse, CategoryUpdate

router = APIRouter(prefix="/categories", tags=["Categories"])
category_list_schema = TypeAdapter(list[CategoryResponse])


@router.get("", response_model=list[CategoryResponse])
async def list_categories(request: Request, service: CatalogServiceDep) -> list[CategoryResponse]:
    async def load() -> list[CategoryResponse]:
        return [CategoryResponse.model_validate(category) for category in await service.list_categories()]

    return await public_snapshot(request, service.session, "categories", "all", category_list_schema, load)


@router.get("/{category_id}", response_model=CategoryResponse)
async def get_category(
    category_id: uuid.UUID,
    service: CatalogServiceDep,
) -> CategoryResponse:
    category = await service.get_category(category_id)
    return CategoryResponse.model_validate(category)


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_category(
    data: CategoryCreate,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> CategoryResponse:
    category = await service.create_category(data)
    await service.record_admin_action(
        admin_user_id,
        "category.created",
        "category",
        category.id,
        {"name": category.name},
    )
    return CategoryResponse.model_validate(category)


@router.patch("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: uuid.UUID,
    data: CategoryUpdate,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> CategoryResponse:
    category = await service.update_category(category_id, data)
    await service.record_admin_action(
        admin_user_id,
        "category.updated",
        "category",
        category.id,
        {"name": category.name},
    )
    return CategoryResponse.model_validate(category)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: uuid.UUID,
    service: CatalogServiceDep,
    admin_user_id: AdminUser,
) -> Response:
    category = await service.get_category(category_id)
    await service.delete_category(category_id)
    await service.record_admin_action(
        admin_user_id,
        "category.deleted",
        "category",
        category_id,
        {"name": category.name},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
