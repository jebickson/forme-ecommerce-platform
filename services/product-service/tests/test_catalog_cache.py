from types import SimpleNamespace

from pydantic import TypeAdapter
from redis.exceptions import ConnectionError

from app.catalog_cache import public_snapshot


class Database:
    revision = 1

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    async def execute(self, _statement, _parameters):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [self.revision]))


class Cache:
    def __init__(self):
        self.values = {}
        self.unavailable = False

    async def get(self, key):
        if self.unavailable:
            raise ConnectionError("isolated outage")
        return self.values.get(key)

    async def set(self, key, value, *, ex):
        assert ex == 60
        self.values[key] = value


async def test_public_cache_uses_current_db_generation_and_falls_back_on_redis_outage():
    db = Database()
    cache = Cache()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(recommendation_cache=cache)))
    loads = 0

    async def load():
        nonlocal loads
        loads += 1
        return loads

    async def snapshot():
        return await public_snapshot(request, db, "products", "20", TypeAdapter(int), load)

    assert await snapshot() == 1
    assert await snapshot() == 1
    db.revision += 1
    assert await snapshot() == 2
    cache.unavailable = True
    assert await snapshot() == 3
