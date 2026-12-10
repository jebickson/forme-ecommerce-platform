"""Read-only credential check for the synthetic CI account in a restored User database."""
import asyncio
import hashlib
import hmac
import os

from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.repositories.user import UserRepository
from app.services.user import UserService


async def main():
    if os.environ.get("DR_RESTORE_TEST") != "1":
        raise SystemExit("The fixture check must be run explicitly inside an isolated restore")
    secret = os.environ["DR_FIXTURE_SECRET"].encode()
    password = "A1!" + hmac.new(secret, b"customer", hashlib.sha256).hexdigest()[:40]
    async with AsyncSessionLocal() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        user = await UserService(UserRepository(session)).authenticate(
            "security-e2e-customer@example.com", password,
        )
        assert user.is_active
    print("Restored synthetic customer credentials verified through User Service")


if __name__ == "__main__":
    asyncio.run(main())
