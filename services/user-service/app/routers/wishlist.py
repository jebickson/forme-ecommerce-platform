from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.dependencies import CurrentUser, DBSession
from app.models import WishlistItem

router = APIRouter(prefix="/wishlist", tags=["Wishlist"])


@router.get("")
async def list_items(user: CurrentUser, db: DBSession) -> list[UUID]:
    items = await db.scalars(
        select(WishlistItem.product_id)
        .where(WishlistItem.user_id == user.id)
        .order_by(WishlistItem.created_at.desc(), WishlistItem.product_id)
    )
    return list(items)


@router.get("/count")
async def count_items(user: CurrentUser, db: DBSession) -> dict[str, int]:
    count = await db.scalar(
        select(func.count()).select_from(WishlistItem).where(WishlistItem.user_id == user.id)
    )
    return {"count": count or 0}


@router.put("/{product_id}", status_code=204)
async def add_item(product_id: UUID, user: CurrentUser, db: DBSession) -> Response:
    await db.execute(
        insert(WishlistItem).values(user_id=user.id, product_id=product_id)
        .on_conflict_do_nothing(index_elements=[WishlistItem.user_id, WishlistItem.product_id])
    )
    await db.commit()
    return Response(status_code=204)


@router.delete("/{product_id}", status_code=204)
async def remove_item(product_id: UUID, user: CurrentUser, db: DBSession) -> Response:
    await db.execute(
        delete(WishlistItem).where(WishlistItem.user_id == user.id, WishlistItem.product_id == product_id)
    )
    await db.commit()
    return Response(status_code=204)
