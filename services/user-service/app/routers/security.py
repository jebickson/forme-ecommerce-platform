import hashlib
import hmac

from fastapi import APIRouter, HTTPException, Query, Response
from redis.exceptions import RedisError
from sqlalchemy import func, select

from app.config import settings
from app.dependencies import AdminUser, DBSession, RedisClient
from app.models import SecurityEvent

router = APIRouter(prefix="/admin/security", tags=["Security administration"])

RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""


async def count_attempt(redis: RedisClient, bucket: str, identifier: str, seconds: int) -> int:
    # Redis stores only keyed digests, never email addresses or source IPs.
    digest = hmac.new(settings.secret_key.encode(), f"{bucket}:{identifier}".encode(), hashlib.sha256).hexdigest()
    try:
        return int(await redis.eval(RATE_LIMIT_SCRIPT, 1, f"auth:security:{bucket}:{digest}", seconds))
    except RedisError as error:
        raise HTTPException(503, "Authentication is temporarily unavailable.") from error


@router.get("/events")
async def events(response: Response, _admin: AdminUser, db: DBSession,
                 limit: int = Query(default=40, ge=1, le=100),
                 offset: int = Query(default=0, ge=0, le=10000)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    total = await db.scalar(select(func.count()).select_from(SecurityEvent))
    rows = await db.scalars(select(SecurityEvent).order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc())
                            .offset(offset).limit(limit))
    return {"items": [{"id": e.id, "kind": e.kind, "user_id": e.user_id, "created_at": e.created_at} for e in rows],
            "total": total or 0, "offset": offset, "limit": limit}
