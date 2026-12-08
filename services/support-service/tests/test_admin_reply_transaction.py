import asyncio
import json
import os
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import routers
from app.auth import admin_user
from app.database import engine, get_db
from app.main import app
from app.models import AuditLog, Message, OutboxEvent, StatusEvent, Ticket
from app.realtime import listen, publish, redis
from app.schemas import MessageCreate, TicketUpdate


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("SUPPORT_POSTGRES_REGRESSION") != "1", reason="requires migrated support PostgreSQL")
async def test_admin_reply_commits_once_and_customer_history_hides_notes(monkeypatch):
    customer, agent = uuid4(), uuid4()
    broadcast = []

    async def unavailable(ticket_id, payload):
        broadcast.append((ticket_id, payload))
        raise RuntimeError("test Redis outage")

    monkeypatch.setattr(routers, "publish", unavailable)
    async with engine.connect() as connection:
        outer = await connection.begin()
        try:
            async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as session:
                ticket = Ticket(customer_id=customer, reference=f"TEST-{uuid4().hex[:16]}", category="general", subject="Rollback test")
                session.add(ticket)
                await session.flush()
                request = MessageCreate(client_message_id=uuid4(), body="Transaction regression reply")
                path = f"/admin/support/tickets/{ticket.id}/messages"
                app.dependency_overrides.update({admin_user: lambda: agent, get_db: lambda: session})
                try:
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        response = await client.post(path, json=request.model_dump(mode="json"))
                        repeated = await client.post(path, json=request.model_dump(mode="json"))
                    assert response.status_code == repeated.status_code == 200
                    result = routers.MessageView.model_validate(response.json())
                    assert repeated.json()["id"] == str(result.id)
                finally:
                    app.dependency_overrides.pop(admin_user)
                    app.dependency_overrides.pop(get_db)
                assert broadcast[0][0] == str(ticket.id)
                assert broadcast[0][1]["message"]["id"] == str(result.id)
                await routers.update_ticket(ticket.id, TicketUpdate(status="Resolved", note="Agent eyes only"), agent, session)

            async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint") as read:
                saved = await read.get(Message, result.id)
                assert saved is not None and saved.author_id == agent and saved.body == request.body
                customer_view = await routers.ticket_view(read, await read.get(Ticket, saved.ticket_id), customer, False, True)
                assert [message.id for message in customer_view.messages] == [result.id]
                assert all(event.note is None for event in customer_view.status_history)
                assert await read.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.ticket_id == saved.ticket_id, AuditLog.action == "reply.sent")) == 1
                queued = list(await read.scalars(select(OutboxEvent).where(OutboxEvent.payload["ticket_id"].as_string() == str(saved.ticket_id))))
                assert sum(event.event_type == "support.ticket.reply.v1" for event in queued) == 1
                assert all(event.payload.get("note") != "Agent eyes only" for event in queued)
                assert await read.scalar(select(func.count()).select_from(StatusEvent).where(StatusEvent.ticket_id == saved.ticket_id)) == 2
        finally:
            await outer.rollback()


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("SUPPORT_POSTGRES_REGRESSION") != "1", reason="requires real support Redis")
async def test_redis_delivers_same_event_to_two_ticket_subscribers():
    ticket = str(uuid4())
    channel = f"support:ticket:{ticket}"
    first, second = listen(ticket), listen(ticket)
    readers = [asyncio.create_task(anext(first)), asyncio.create_task(anext(second))]
    event = {"type": "message", "message": {"id": str(uuid4()), "ticket_id": ticket}}
    try:
        async with asyncio.timeout(3):
            while (await redis.pubsub_numsub(channel))[0][1] != 2:
                await asyncio.sleep(0.02)
            await publish(str(uuid4()), {"type": "different-ticket"})
            await publish(ticket, event)
            assert [json.loads(value) for value in await asyncio.gather(*readers)] == [event, event]
    finally:
        for reader in readers:
            reader.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
        await first.aclose()
        await second.aclose()
        await redis.aclose()
