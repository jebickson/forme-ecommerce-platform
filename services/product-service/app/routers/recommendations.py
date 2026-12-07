from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from app.dependencies import AccessToken, AdminUser, AuthenticatedUser, RecommendationServiceDep
from app.models import Product, ProductInteraction
from app.recommendations import RecommendationService
from app.schemas import ProductResponse

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])
admin_router = APIRouter(prefix="/admin/recommendations", tags=["Recommendation Administration"])


class ActivityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    event_type: Literal["view", "impression", "click"]


class PreferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    personalized_enabled: bool


class RecommendationConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: dict[str, bool] | None = None
    limits: dict[str, int] | None = None
    weights: dict[str, float] | None = None


@router.get("/trending")
async def trending(
    service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=24)] = 8,
) -> dict[str, object]:
    try:
        return {"items": [ProductResponse.model_validate(p) for p in await service.trending(limit)], "personalized": False}
    except Exception:
        return {"items": [], "personalized": False}


@router.get("/home")
async def for_customer(
    user_id: AuthenticatedUser,
    access_token: AccessToken,
    service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=24)] = 8,
) -> dict[str, object]:
    try:
        result = await service.personalized(user_id, access_token, limit)
        result["items"] = [ProductResponse.model_validate(p) for p in result["items"]]
        return result
    except Exception:
        return {"items": [], "personalized": False, "disabled": False}


@router.get("/products/{product_id}/similar")
async def similar(
    product_id: UUID,
    service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=24)] = 6,
) -> dict[str, object]:
    try:
        return {"items": [ProductResponse.model_validate(p) for p in await service.similar(product_id, limit)]}
    except Exception:
        return {"items": []}


@router.get("/products/{product_id}/frequently-bought-together")
async def frequently_bought(
    product_id: UUID,
    service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=12)] = 4,
) -> dict[str, object]:
    try:
        return {"items": await service.frequently_bought(product_id, limit)}
    except Exception:
        return {"items": []}


@router.get("/recently-viewed")
async def recently_viewed(
    user_id: AuthenticatedUser,
    service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=24)] = 12,
) -> dict[str, object]:
    try:
        if not await service.preference(user_id):
            return {"items": [], "disabled": True}
        return {"items": [ProductResponse.model_validate(p) for p in await service.recently_viewed(user_id, limit)], "disabled": False}
    except Exception:
        return {"items": [], "disabled": False}


@router.post("/activity", status_code=status.HTTP_202_ACCEPTED)
async def record_activity(
    body: ActivityInput,
    user_id: AuthenticatedUser,
    service: RecommendationServiceDep,
) -> dict[str, str]:
    product = await service.db.get(Product, body.product_id)
    if product is None:
        raise HTTPException(404, "Product is unavailable.")
    if body.event_type == "view" and not await service.preference(user_id):
        return {"status": "skipped"}
    since = datetime.now(UTC) - timedelta(seconds=20)
    exists = await service.db.scalar(
        select(ProductInteraction.id).where(
            ProductInteraction.user_id == user_id,
            ProductInteraction.product_id == body.product_id,
            ProductInteraction.event_type == body.event_type,
            ProductInteraction.created_at >= since,
        ).limit(1)
    )
    if exists is None:
        service.db.add(ProductInteraction(user_id=user_id, product_id=body.product_id, event_type=body.event_type))
        await service.db.flush()
        if body.event_type != "impression":
            await service.invalidate_user(user_id)
    return {"status": "recorded"}


@router.get("/preferences")
async def get_preferences(user_id: AuthenticatedUser, service: RecommendationServiceDep) -> dict[str, bool]:
    return {"personalized_enabled": await service.preference(user_id)}


@router.put("/preferences")
async def set_preferences(
    body: PreferenceInput,
    user_id: AuthenticatedUser,
    service: RecommendationServiceDep,
) -> dict[str, bool]:
    return {"personalized_enabled": await service.set_preference(user_id, body.personalized_enabled)}


@router.delete("/history", status_code=204)
async def clear_history(user_id: AuthenticatedUser, service: RecommendationServiceDep) -> None:
    await service.db.execute(delete(ProductInteraction).where(ProductInteraction.user_id == user_id))
    await service.db.flush()
    await service.invalidate_user(user_id)


@admin_router.get("")
async def recommendation_admin_stats(_admin: AdminUser, service: RecommendationServiceDep) -> dict[str, object]:
    try:
        return await service.admin_stats()
    except Exception:
        return {"period_days": 30, "impressions": 0, "clicks": 0, "conversions": 0, "trending_products": [], "config": await service.config(), "partial": True}


@admin_router.patch("/config")
async def update_recommendation_config(
    body: RecommendationConfigInput,
    admin_id: AdminUser,
    service: RecommendationServiceDep,
) -> dict[str, object]:
    return await service.set_config(body.model_dump(exclude_none=True), admin_id)
