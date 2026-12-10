"""Run isolated application routes without starting consumers or external providers."""
import asyncio
import json
import os
from pathlib import Path
import traceback
from uuid import UUID

import httpx

from app.main import app

ROOT = Path("/dr-probe")
SERVICE = os.environ["DR_SERVICE"]
PATHS = {
    "product": ("/products?limit=2", None, True),
    "cart": ("/cart", None, False),
    "order": ("/orders", None, True),
    "payment": ("/payments", None, True),
    "delivery": ("/shipments", None, True),
    "notification": ("/notifications", None, True),
    "support": ("/support/tickets", "/admin/support/tickets", True),
}


async def probe():
    from app.config import settings

    fixture = json.loads((ROOT / "credentials.json").read_text())
    if SERVICE == "user":
        import redis.asyncio
        import uvicorn
        from sqlalchemy import update
        from app.database import AsyncSessionLocal
        from app.models import User
        from app.services.auth import hash_password

        # Change one password only in the isolated copy. Existing customer credentials are never used.
        async with AsyncSessionLocal() as session:
            result = await session.execute(update(User).where(User.id == UUID(fixture["owner"])).values(
                email=fixture["email"], hashed_password=hash_password(fixture["password"])))
            assert result.rowcount == 1
            await session.commit()
        app.state.redis = redis.asyncio.from_url(settings.redis_url)
        server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8001, lifespan="off", access_log=False))
        await server.serve()
        return

    # Read-only routes receive only the local dependencies they need. All event workers stay disabled.
    if SERVICE == "cart":
        import redis.asyncio
        from app.products import ProductClient
        app.state.redis = redis.asyncio.from_url(settings.redis_url, decode_responses=True)
        app.state.product_client = ProductClient(settings.product_service_url, settings.product_connect_timeout,
                                                 settings.product_read_timeout)
    if SERVICE == "order":
        app.state.order_clients = None
    if SERVICE == "payment":
        app.state.order_client = app.state.razorpay_gateway = None
    async with httpx.AsyncClient(timeout=10) as auth:
        for attempt in range(30):
            try:
                await auth.get("http://user-service:8001/auth/session")
                break
            except httpx.ConnectError:
                if attempt == 29:
                    raise
                await asyncio.sleep(1)
        token = await auth.post("http://user-service:8001/auth/login", data={"username": fixture["email"],
                                                                          "password": fixture["password"]})
        assert token.status_code == 200, f"User Service login returned {token.status_code}"
        headers = {"Authorization": "Bearer " + token.json()["access_token"]}
        session = await auth.get("http://user-service:8001/auth/session", headers=headers)
        assert session.status_code == 204, f"User Service session returned {session.status_code}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://recovery") as client:
        path, admin_path, require_rows = PATHS[SERVICE]
        if SERVICE != "product":
            public = await client.get(path)
            assert public.status_code in (401, 403), f"{SERVICE} accepted anonymous access"
        result = await client.get(path, headers=headers)
        assert result.status_code == 200, f"{SERVICE} returned {result.status_code}"
        if require_rows:
            assert result.json()["items"], f"{SERVICE} returned no restored data for the account"
        if admin_path:
            denied = await client.get(admin_path, headers=headers)
            assert denied.status_code == 403, "Customer gained administrator access"
        if SERVICE == "order":
            order = result.json()["items"][0]["id"]
            detail = await client.get(f"/orders/{order}", headers=headers)
            assert detail.status_code == 200
    print(f"{SERVICE}: application route checks passed", flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(probe())
    except AssertionError as error:
        print(f"Recovery probe failed: {error or 'application response did not match the check'}", flush=True)
        raise SystemExit(1)
    except Exception as error:
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print(f"Recovery probe failed: {type(error).__name__} in {Path(frame.filename).name}:{frame.lineno}", flush=True)
        raise SystemExit(1)
