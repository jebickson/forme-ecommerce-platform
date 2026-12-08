import json
from redis.asyncio import Redis
from app.config import settings

redis = Redis.from_url(settings.redis_url, decode_responses=True)

async def publish(ticket_id: str, payload: dict) -> None:
    text = json.dumps(payload, default=str)
    await redis.publish(f"support:ticket:{ticket_id}", text)

async def listen(ticket_id: str):
    async with redis.pubsub() as pubsub:
        await pubsub.subscribe(f"support:ticket:{ticket_id}")
        async for item in pubsub.listen():
            if item.get("type") == "message":
                yield item["data"]
