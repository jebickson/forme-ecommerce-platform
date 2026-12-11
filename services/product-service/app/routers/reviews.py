from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from shop_resilience import ResilientClient
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import AdminUser, AuthenticatedUser, oauth2_scheme
from app.models import AdminAuditLog, Product
from app.review_models import HelpfulVote, Review, ReviewOutboxEvent

router = APIRouter(prefix="/reviews", tags=["Reviews"])
db_session = Annotated[AsyncSession, Depends(get_db)]
ReviewStatus = Literal["pending", "published", "rejected", "hidden"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2500)]


class ReviewInput(BaseModel):
    rating: Annotated[int, Field(strict=True, ge=1, le=5)]
    title: Title
    description: Description


class CreateReview(ReviewInput):
    order_id: UUID


class Moderation(BaseModel):
    status: ReviewStatus | None = None
    response: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)] | None = None


def serialize(review: Review, helpful: int = 0) -> dict:
    return {
        "id": review.id, "product_id": review.product_id,
        "rating": review.rating, "title": review.title, "description": review.description,
        "status": review.status, "response": review.response, "created_at": review.created_at,
        "helpful": helpful, "verified_purchase": True,
    }


async def check_purchase(product_id: UUID, order_id: UUID, token: str) -> None:
    try:
        async with ResilientClient(dependency="order-service", timeout=5) as client:
            result = await client.get(
                f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/review-eligibility/{product_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as error:
        raise HTTPException(503, "Purchase verification is temporarily unavailable.") from error
    if result.status_code in {401, 403, 404}:
        raise HTTPException(403, "A delivered purchase of this product is required.")
    if result.status_code != 204:
        raise HTTPException(503, "Purchase verification is temporarily unavailable.")


@router.get("/products/{product_id}/summary")
async def summary(product_id: UUID, db: db_session):
    rows = await db.execute(select(Review.rating, func.count()).where(
        Review.product_id == product_id, Review.status == "published",
    ).group_by(Review.rating))
    distribution = dict.fromkeys(range(1, 6), 0)
    distribution.update(dict(rows.all()))
    total = sum(distribution.values())
    average = sum(star * count for star, count in distribution.items()) / total if total else 0
    return {"distribution": distribution, "total": total, "average": round(average, 2)}


@router.get("/products/{product_id}")
async def public_reviews(
    product_id: UUID, db: db_session,
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    sort: Literal["newest", "highest", "lowest", "helpful"] = "newest",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    votes = select(func.count()).where(HelpfulVote.review_id == Review.id).correlate(Review).scalar_subquery()
    order = {"newest": Review.created_at.desc(), "highest": Review.rating.desc(),
             "lowest": Review.rating.asc(), "helpful": votes.desc()}[sort]
    filters = [Review.product_id == product_id, Review.status == "published"]
    if rating is not None:
        filters.append(Review.rating == rating)
    rows = (await db.execute(select(Review, votes).where(*filters)
                            .order_by(order, Review.created_at.desc(), Review.id)
                            .offset(offset).limit(limit + 1))).all()
    return {"items": [serialize(row, count) for row, count in rows[:limit]], "more": len(rows) > limit}


@router.get("/mine")
async def mine(db: db_session, user: AuthenticatedUser, offset: Annotated[int, Query(ge=0)] = 0):
    rows = list(await db.scalars(select(Review).where(Review.user_id == user)
                                 .order_by(Review.created_at.desc(), Review.id).offset(offset).limit(11)))
    return {"items": [serialize(row) for row in rows[:10]], "more": len(rows) > 10}


@router.post("/products/{product_id}", status_code=201)
async def create(product_id: UUID, data: CreateReview, db: db_session,
                 user: AuthenticatedUser, token: Annotated[str, Depends(oauth2_scheme)]):
    if not await db.get(Product, product_id):
        raise HTTPException(404, "Product not found.")
    await check_purchase(product_id, data.order_id, token)
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(select(func.pg_advisory_xact_lock(
            int.from_bytes(user.bytes[:8], "big", signed=True)
        )))
    recent = await db.scalar(select(func.count()).select_from(Review).where(
        Review.user_id == user, Review.created_at >= datetime.now(UTC) - timedelta(days=1),
    ))
    if recent >= 10:
        raise HTTPException(429, "You can submit up to ten reviews in a day.")
    statement = insert(Review).values(product_id=product_id, user_id=user, **data.model_dump())
    review = await db.scalar(statement.on_conflict_do_nothing(
        index_elements=[Review.user_id, Review.product_id]).returning(Review))
    if review is None:
        raise HTTPException(409, "You already reviewed this product.")
    await db.commit()
    return serialize(review)


async def locked_review(db: AsyncSession, review_id: UUID, user: UUID | None = None) -> Review:
    query = select(Review).where(Review.id == review_id)
    if user is not None:
        query = query.where(Review.user_id == user)
    review = await db.scalar(query.with_for_update())
    if review is None:
        raise HTTPException(404, "Review not found.")
    return review


@router.put("/{review_id}")
async def edit(review_id: UUID, data: ReviewInput, db: db_session, user: AuthenticatedUser):
    review = await locked_review(db, review_id, user)
    if any(getattr(review, key) != value for key, value in data.model_dump().items()):
        review.rating, review.title, review.description = data.rating, data.title, data.description
        review.status = "pending"
        review.response = None
        await db.commit()
    return serialize(review)


@router.delete("/{review_id}", status_code=204)
async def remove(review_id: UUID, db: db_session, user: AuthenticatedUser):
    await db.delete(await locked_review(db, review_id, user))
    await db.commit()
    return Response(status_code=204)


@router.put("/{review_id}/helpful", status_code=204)
async def helpful(review_id: UUID, db: db_session, user: AuthenticatedUser):
    review = await locked_review(db, review_id)
    if review.status != "published":
        raise HTTPException(404, "Review not found.")
    if review.user_id == user:
        raise HTTPException(403, "You cannot vote for your own review.")
    await db.execute(insert(HelpfulVote).values(review_id=review_id, user_id=user).on_conflict_do_nothing())
    await db.commit()
    return Response(status_code=204)


@router.get("/moderation")
async def moderation_queue(
    db: db_session, admin: AdminUser,
    status: ReviewStatus | None = None,
    q: Annotated[str, Query(max_length=120)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
):
    search = select(Review)
    if status:
        search = search.where(Review.status == status)
    if q.strip():
        search = search.where(Review.title.icontains(q.strip(), autoescape=True) |
                              Review.description.icontains(q.strip(), autoescape=True))
    rows = list(await db.scalars(search.order_by(Review.created_at.desc(), Review.id).offset(offset).limit(11)))
    metrics = (await db.execute(select(Review.status, func.count(), func.avg(Review.rating))
                                .group_by(Review.status))).all()
    counts = {state: count for state, count, _ in metrics}
    average = next((float(avg) for state, _, avg in metrics if state == "published"), 0)
    return {"items": [serialize(review) for review in rows[:10]], "more": len(rows) > 10,
            "counts": counts, "average": round(average, 2)}


@router.patch("/moderation/{review_id}")
async def moderate(review_id: UUID, data: Moderation, db: db_session, admin: AdminUser):
    review = await locked_review(db, review_id)
    changes = {}
    if data.status and data.status != review.status:
        changes["status"] = {"from": review.status, "to": data.status}
        review.status = data.status
    if data.response and data.response != review.response:
        changes["response"] = data.response
        review.response = data.response
    if changes:
        db.add(AdminAuditLog(actor_id=admin, entity_type="review", entity_id=review_id,
                             action="review.moderated", details=changes))
        if review.status == "published":
            events = []
            if "status" in changes:
                events.append("review.approved.v1")
            if review.response:
                events.append("review.responded.v1")
            for event in events:
                event_id = uuid5(NAMESPACE_URL, f"jebicksonshop:{event}:{review.user_id}:{review.product_id}")
                payload = {"event_id": str(event_id), "event_type": event,
                           "user_id": str(review.user_id), "product_id": str(review.product_id)}
                await db.execute(insert(ReviewOutboxEvent).values(
                    id=event_id, event_type=event, payload=payload).on_conflict_do_nothing())
        await db.commit()
    return serialize(review)


@router.get("/moderation/{review_id}/audit")
async def audit(review_id: UUID, db: db_session, admin: AdminUser,
                offset: Annotated[int, Query(ge=0)] = 0):
    return list(await db.scalars(select(AdminAuditLog).where(
        AdminAuditLog.entity_type == "review", AdminAuditLog.entity_id == review_id,
    ).order_by(AdminAuditLog.created_at.desc()).offset(offset).limit(25)))
