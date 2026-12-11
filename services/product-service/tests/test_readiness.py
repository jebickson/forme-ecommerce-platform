import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.database import get_db
from app.main import app


@pytest.mark.asyncio
async def test_database_outage_changes_readiness_and_recovers_without_restarting():
    class Database:
        available = False

        async def execute(self, statement):
            assert str(statement) == "SELECT 1"
            if not self.available:
                raise OperationalError("probe", {}, OSError("simulated disconnect"))

    database = Database()
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = lambda: database
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/livez")).status_code == 200
            assert (await client.get("/health")).status_code == 503
            database.available = True
            assert (await client.get("/health")).status_code == 200
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
