from __future__ import annotations
import asyncio, html, json, logging, re, uuid
from contextlib import aclosing, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID
import httpx
from shop_resilience import ResilientClient
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from redis.asyncio import Redis
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.auth import AgentId, UserId, admin_user, verify_token, websocket_user
from app.config import settings
from app.database import get_db, SessionLocal
from app.models import Attachment, AuditLog, Message, OutboxEvent, ReadState, StatusEvent, Ticket
from app.realtime import listen, publish, redis
from app.schemas import MessageCreate, MessageView, RatingInput, StatusEventView, TicketCreate, TicketPage, TicketUpdate, TicketView

router = APIRouter(tags=["Customer Support"])
admin = APIRouter(prefix="/admin/support", tags=["Support Administration"])
VALID_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf", "text/plain"}
logger = logging.getLogger(__name__)

def clean_text(value: str) -> str:
    value = re.sub(r"<[^>]*>", "", html.unescape(value))
    value = "".join(ch for ch in value if ch in "\n\t" or ord(ch) >= 32)
    return value.strip()

async def rate_limit(user_id: UUID, action: str):
    key = f"support:rate:{action}:{user_id}"
    count = await redis.eval("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],60) end; return n", 1, key)
    if count > (5 if action == "ticket" else 30):
        raise HTTPException(429, "Please wait before sending another support request.", headers={"Retry-After": "60"})

async def ticket_for(session: AsyncSession, ticket_id: UUID, user_id: UUID, is_agent: bool) -> Ticket:
    row = await session.get(Ticket, ticket_id)
    if row is None or (not is_agent and row.customer_id != user_id): raise HTTPException(404, "Support ticket not found.")
    return row

async def ticket_view(session: AsyncSession, row: Ticket, viewer_id: UUID, is_agent: bool, include_messages: bool = False) -> TicketView:
    unread = await session.scalar(select(func.count(Message.id)).where(Message.ticket_id == row.id, Message.author_id != viewer_id, Message.internal.is_(False), Message.read_at.is_(None))) or 0
    messages = []
    if include_messages:
        query = select(Message).where(Message.ticket_id == row.id)
        if not is_agent: query = query.where(Message.internal.is_(False))
        messages = list((await session.scalars(query.order_by(Message.created_at).limit(200))).all())
    history = list((await session.scalars(select(StatusEvent).where(StatusEvent.ticket_id == row.id).order_by(StatusEvent.created_at.desc()).limit(50))).all())
    if not is_agent:
        history = [StatusEventView.model_validate(event).model_copy(update={"note": None}) for event in history]
    return TicketView(id=row.id, reference=row.reference, customer_id=row.customer_id, category=row.category, subject=row.subject, order_id=row.order_id, status=row.status, priority=row.priority, assigned_to=row.assigned_to, satisfaction=row.satisfaction, created_at=row.created_at, updated_at=row.updated_at, unread_count=unread, messages=messages, status_history=history)

async def verify_owned_order(order_id: UUID, token: str, customer_id: UUID):
    try:
        async with ResilientClient(dependency="order-service", timeout=5) as client:
            response = await client.get(f"{settings.order_service_url.rstrip('/')}/orders/{order_id}", headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc: raise HTTPException(503, "Order verification is temporarily unavailable.") from exc
    if response.status_code == 404: raise HTTPException(404, "Order not found.")
    if response.status_code == 401: raise HTTPException(401, "Your session has expired.")
    if response.status_code != 200: raise HTTPException(503, "Order verification is temporarily unavailable.")
    # The Order Service customer endpoint already applies ownership checks and its
    # customer response intentionally does not disclose user_id.

async def queue_event(
    session: AsyncSession, ticket: Ticket, event_type: str, *, staff: bool = False,
):
    event_id = uuid.uuid4()
    payload = {
        "event_id": str(event_id), "event_type": event_type, "user_id": str(ticket.customer_id),
        "ticket_reference": ticket.reference, "ticket_id": str(ticket.id), "status": ticket.status,
        "ticket_subject": ticket.subject, "occurred_at": datetime.now(UTC).isoformat(),
        "support_staff": staff,
        "assigned_to": str(ticket.assigned_to) if ticket.assigned_to else None,
    }
    session.add(OutboxEvent(id=event_id, event_key=str(event_id), event_type=event_type, payload=payload))

async def publish_best_effort(ticket_id: str, payload: dict) -> None:
    try:
        await asyncio.wait_for(publish(ticket_id, payload), timeout=1)
    except Exception as exc:
        # Persistence is authoritative; Redis Pub/Sub is a realtime hint.
        logger.warning("Support realtime publish failed; persisted data remains available (%s).", type(exc).__name__)

async def persist_message(session: AsyncSession, ticket: Ticket, author_id: UUID, role: str, client_id: UUID, body: str, internal: bool = False) -> tuple[Message, bool]:
    stmt = pg_insert(Message).values(id=uuid.uuid4(), ticket_id=ticket.id, author_id=author_id, author_role=role, client_message_id=client_id, body=body, internal=internal).on_conflict_do_nothing(constraint="uq_support_message_client_id").returning(Message.id)
    message_id = (await session.execute(stmt)).scalar_one_or_none()
    if message_id is None:
        existing = await session.scalar(select(Message).where(Message.ticket_id == ticket.id, Message.author_id == author_id, Message.client_message_id == client_id))
        if existing is None: raise HTTPException(409, "Message could not be saved safely. Please retry.")
        return existing, False
    return await session.get(Message, message_id), True

@router.get("/support/faqs")
async def faqs():
    return {"items": [
        {"question": "Where can I track my order?", "answer": "Open your order history to see the latest shipment status."},
        {"question": "How do returns work?", "answer": "Open the order in your account and use the return action while it is eligible."},
        {"question": "How can I get payment help?", "answer": "Create a support ticket and include the relevant order reference."},
    ]}

@router.post("/support/tickets", response_model=TicketView, status_code=201)
async def create_ticket(data: TicketCreate, request: Request, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    await rate_limit(user_id, "ticket")
    subject = clean_text(data.subject)[:160]
    body = clean_text(data.message)
    if len(subject) < 4: raise HTTPException(422, "Subject must contain at least 4 characters.")
    if not body: raise HTTPException(422, "Message cannot be empty.")
    if data.client_request_id:
        existing = await session.scalar(select(Ticket).where(Ticket.customer_id == user_id, Ticket.client_request_id == data.client_request_id))
        if existing:
            return await ticket_view(session, existing, user_id, False)
    token = request.cookies.get("store_access") or (request.headers.get("authorization", "").removeprefix("Bearer "))
    if data.order_id: await verify_owned_order(data.order_id, token, user_id)
    ticket_id = uuid.uuid4()
    reference = f"JBS-{datetime.now(UTC):%y%m%d}-{uuid.uuid4().hex[:8].upper()}"
    if data.client_request_id:
        inserted_id = (await session.execute(
            pg_insert(Ticket)
            .values(id=ticket_id, reference=reference, customer_id=user_id, category=data.category, subject=subject, order_id=data.order_id, client_request_id=data.client_request_id, status="Open", priority="Medium")
            .on_conflict_do_nothing(index_elements=[Ticket.customer_id, Ticket.client_request_id], index_where=Ticket.client_request_id.is_not(None))
            .returning(Ticket.id)
        )).scalar_one_or_none()
        if inserted_id is None:
            row = await session.scalar(select(Ticket).where(Ticket.customer_id == user_id, Ticket.client_request_id == data.client_request_id))
            if row is None: raise HTTPException(409, "This support request is still being processed. Retry with the same request.")
            await session.commit()
            return await ticket_view(session, row, user_id, False)
        row = await session.get(Ticket, inserted_id)
    else:
        row = Ticket(id=ticket_id, reference=reference, customer_id=user_id, category=data.category, subject=subject, order_id=data.order_id)
        session.add(row)
    first = Message(ticket_id=row.id, author_id=user_id, author_role="customer", client_message_id=uuid.uuid4(), body=body)
    session.add(first); await session.flush()
    session.add(StatusEvent(ticket_id=row.id, actor_id=user_id, from_status=None, to_status="Open", note="Request created."))
    await queue_event(session, row, "support.ticket.created.v1")
    await queue_event(session, row, "support.ticket.new.v1", staff=True)
    await session.commit(); await session.refresh(row)
    view = await ticket_view(session, row, user_id, False)
    await publish_best_effort(str(row.id), {"type": "ticket.created", "ticket": view.model_dump(mode="json")})
    return view

@router.get("/support/tickets", response_model=TicketPage)
async def list_tickets(user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)], offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=50)] = 20):
    total = await session.scalar(select(func.count()).select_from(Ticket).where(Ticket.customer_id == user_id)) or 0
    rows = list((await session.scalars(select(Ticket).where(Ticket.customer_id == user_id).order_by(Ticket.updated_at.desc()).offset(offset).limit(limit))).all())
    return TicketPage(items=[await ticket_view(session, row, user_id, False) for row in rows], total=total, offset=offset, limit=limit)

@router.get("/support/tickets/{ticket_id}", response_model=TicketView)
async def get_ticket(ticket_id: UUID, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    row = await ticket_for(session, ticket_id, user_id, False)
    await session.execute(update(Message).where(Message.ticket_id == row.id, Message.author_id != user_id, Message.internal.is_(False), Message.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    await session.execute(update(ReadState).where(ReadState.ticket_id == row.id, ReadState.user_id == user_id).values(last_read_at=datetime.now(UTC)))
    state = await session.scalar(select(ReadState).where(ReadState.ticket_id == row.id, ReadState.user_id == user_id))
    if not state: session.add(ReadState(ticket_id=row.id, user_id=user_id, last_read_at=datetime.now(UTC)))
    await session.commit()
    return await ticket_view(session, row, user_id, False, True)

@router.get("/support/tickets/{ticket_id}/messages")
async def list_messages(ticket_id: UUID, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)], before: datetime | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    await ticket_for(session, ticket_id, user_id, False)
    query = select(Message).where(Message.ticket_id == ticket_id, Message.internal.is_(False))
    if before: query = query.where(Message.created_at < before)
    rows = list((await session.scalars(query.order_by(Message.created_at.desc()).limit(limit + 1))).all())
    has_more = len(rows) > limit; rows = list(reversed(rows[:limit]))
    return {"items": rows, "has_more": has_more, "next_before": rows[0].created_at.isoformat() if has_more and rows else None}

@router.post("/support/tickets/{ticket_id}/messages", response_model=dict)
async def send_message(ticket_id: UUID, data: MessageCreate, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    await rate_limit(user_id, "message")
    row = await ticket_for(session, ticket_id, user_id, False)
    if row.status == "Closed": raise HTTPException(409, "This ticket is closed. Reopen it to continue.")
    body = clean_text(data.body)
    if not body: raise HTTPException(422, "Message cannot be empty.")
    msg, created = await persist_message(session, row, user_id, "customer", data.client_message_id, body)
    if not created:
        await session.commit()
        result = {"id": str(msg.id), "ticket_id": str(row.id), "author_id": str(user_id), "author_role": msg.author_role, "client_message_id": str(msg.client_message_id), "body": msg.body, "internal": False, "read_at": None, "created_at": msg.created_at.isoformat()}
        await publish_best_effort(str(row.id), {"type": "message", "message": result})
        return result
    previous_status = row.status
    row.updated_at = datetime.now(UTC); row.status = "Open" if row.status in ("Resolved", "Closed") else "In Progress"
    await queue_event(session, row, "support.ticket.customer_reply.v1", staff=True)
    if previous_status != row.status: session.add(StatusEvent(ticket_id=row.id, actor_id=user_id, from_status=previous_status, to_status=row.status))
    if row.status == "Open":
        await queue_event(session, row, "support.ticket.reopened.v1")
    await session.commit(); await session.refresh(msg)
    result = {"id": str(msg.id), "ticket_id": str(row.id), "author_id": str(user_id), "author_role": "customer", "client_message_id": str(msg.client_message_id), "body": msg.body, "internal": False, "read_at": None, "created_at": msg.created_at.isoformat()}
    await publish_best_effort(str(row.id), {"type": "message", "message": result})
    return result

@router.post("/support/tickets/{ticket_id}/rating")
async def rate_ticket(ticket_id: UUID, data: RatingInput, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    row = await ticket_for(session, ticket_id, user_id, False)
    if row.status not in ("Resolved", "Closed"): raise HTTPException(409, "Only resolved tickets can be rated.")
    row.satisfaction = data.rating; row.satisfaction_comment = clean_text(data.comment or "") or None; await session.commit()
    return {"status": "saved"}

@router.post("/support/tickets/{ticket_id}/attachments", status_code=201)
async def upload_attachment(ticket_id: UUID, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)], message_id: UUID = Form(...), file: UploadFile = File(...)):
    row = await ticket_for(session, ticket_id, user_id, False)
    msg = await session.get(Message, message_id)
    if msg is None or msg.ticket_id != row.id or msg.author_id != user_id: raise HTTPException(404, "Message not found.")
    content_type = (file.content_type or "").lower()
    if content_type not in VALID_TYPES: raise HTTPException(415, "Use a JPG, PNG, WebP, PDF or text file.")
    content = await file.read(5 * 1024 * 1024 + 1)
    if not content or len(content) > 5 * 1024 * 1024: raise HTTPException(413, "Attachments are limited to 5 MB.")
    signatures = {"image/jpeg": content.startswith(b"\xff\xd8\xff"), "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"), "image/webp": content[:4] == b"RIFF" and content[8:12] == b"WEBP", "application/pdf": content.startswith(b"%PDF"), "text/plain": b"\x00" not in content}
    if not signatures.get(content_type, False): raise HTTPException(415, "File content does not match its declared type.")
    attachment_id = uuid.uuid4(); storage_name = f"{attachment_id.hex}.blob"; folder = Path(settings.attachment_path); folder.mkdir(parents=True, exist_ok=True)
    target = folder / storage_name
    target.write_bytes(content)
    filename = Path(file.filename or "attachment").name.replace("\x00", "")[:180]
    attachment = Attachment(id=attachment_id, message_id=msg.id, storage_name=storage_name, filename=filename, content_type=content_type, size=len(content)); session.add(attachment)
    try: await session.commit()
    except Exception: target.unlink(missing_ok=True); raise
    return {"id": str(attachment.id), "filename": filename, "size": len(content), "download_url": f"/support/attachments/{attachment.id}"}

@router.get("/support/attachments/{attachment_id}")
async def download_attachment(attachment_id: UUID, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    attachment = await session.get(Attachment, attachment_id)
    if not attachment: raise HTTPException(404, "Attachment not found.")
    msg = await session.get(Message, attachment.message_id)
    is_agent = str(user_id).lower() in {v.strip().lower() for v in (settings.admin_user_ids + "," + settings.support_agent_user_ids).split(",") if v.strip()}
    await ticket_for(session, msg.ticket_id, user_id, is_agent)
    return FileResponse(Path(settings.attachment_path) / attachment.storage_name, media_type=attachment.content_type, filename=attachment.filename, content_disposition_type="attachment")

@router.get("/support/tickets/{ticket_id}/attachments")
async def customer_attachments(ticket_id: UUID, user_id: UserId, session: Annotated[AsyncSession, Depends(get_db)]):
    await ticket_for(session, ticket_id, user_id, False)
    rows = (await session.execute(select(Attachment.id, Attachment.message_id, Attachment.filename, Attachment.size).join(Message, Message.id == Attachment.message_id).where(Message.ticket_id == ticket_id, Message.internal.is_(False)))).all()
    return {"items": [{"id": str(row.id), "message_id": str(row.message_id), "filename": row.filename, "size": row.size} for row in rows]}

@admin.get("/tickets", response_model=TicketPage)
async def admin_list_tickets(_agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)], q: str | None = Query(None, max_length=160), status: str | None = Query(None, max_length=32), priority: str | None = Query(None, max_length=16), offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    filters = []
    if q: filters.append(or_(Ticket.reference.ilike(f"%{q}%"), Ticket.subject.ilike(f"%{q}%")))
    if status: filters.append(Ticket.status == status)
    if priority: filters.append(Ticket.priority == priority)
    total = await session.scalar(select(func.count()).select_from(Ticket).where(*filters)) or 0
    rows = list((await session.scalars(select(Ticket).where(*filters).order_by(Ticket.updated_at.desc()).offset(offset).limit(limit))).all())
    return TicketPage(items=[await ticket_view(session, row, _agent, True) for row in rows], total=total, offset=offset, limit=limit)

@admin.get("/tickets/{ticket_id}", response_model=TicketView)
async def admin_get_ticket(ticket_id: UUID, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    row = await ticket_for(session, ticket_id, agent, True)
    await session.execute(update(Message).where(Message.ticket_id == row.id, Message.author_id != agent, Message.internal.is_(False), Message.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    await session.commit()
    return await ticket_view(session, row, agent, True, True)

@admin.get("/tickets/{ticket_id}/messages")
async def admin_list_messages(ticket_id: UUID, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)], before: datetime | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    await ticket_for(session, ticket_id, agent, True)
    query = select(Message).where(Message.ticket_id == ticket_id)
    if before: query = query.where(Message.created_at < before)
    rows = list((await session.scalars(query.order_by(Message.created_at.desc()).limit(limit + 1))).all())
    has_more = len(rows) > limit; rows = list(reversed(rows[:limit]))
    return {"items": rows, "has_more": has_more, "next_before": rows[0].created_at.isoformat() if has_more and rows else None}

@admin.patch("/tickets/{ticket_id}")
async def update_ticket(ticket_id: UUID, data: TicketUpdate, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    row = await ticket_for(session, ticket_id, agent, True)
    old_status = row.status
    old_priority = row.priority
    old_assignee = row.assigned_to
    if data.status: row.status = data.status; row.resolved_at = datetime.now(UTC) if data.status in ("Resolved", "Closed") else None
    if data.priority: row.priority = data.priority
    if "assigned_to" in data.model_fields_set:
        if data.assigned_to is not None and str(data.assigned_to).lower() not in {v.strip().lower() for v in (settings.admin_user_ids + "," + settings.support_agent_user_ids).split(",") if v.strip()}:
            raise HTTPException(422, "Assignee is not an authorized support agent.")
        row.assigned_to = data.assigned_to
    if data.note:
        note = clean_text(data.note)
        if note: session.add(Message(ticket_id=row.id, author_id=agent, author_role="admin", client_message_id=uuid.uuid4(), body=note, internal=True))
    changes = {}
    if "status" in data.model_fields_set and old_status != row.status: changes["status"] = row.status
    if "status" in data.model_fields_set and old_status != row.status:
        session.add(StatusEvent(ticket_id=row.id, actor_id=agent, from_status=old_status, to_status=row.status, note=clean_text(data.note or "")[:240] or None))
    if "priority" in data.model_fields_set: changes["priority"] = row.priority
    if "assigned_to" in data.model_fields_set: changes["assigned_to"] = str(row.assigned_to) if row.assigned_to else None
    if data.note: changes["internal_note_added"] = True
    if changes: session.add(AuditLog(ticket_id=row.id, actor_id=agent, action="ticket.updated", details=changes))
    row.updated_at = datetime.now(UTC)
    if row.status in ("Resolved", "Closed") and old_status != row.status:
        await queue_event(session, row, f"support.ticket.{row.status.lower()}.v1")
    elif data.status == "Open" and old_status in ("Resolved", "Closed"):
        await queue_event(session, row, "support.ticket.reopened.v1")
        await queue_event(session, row, "support.ticket.staff_reopened.v1", staff=True)
    elif old_status != row.status:
        await queue_event(session, row, "support.ticket.status_changed.v1")
    if row.assigned_to and old_assignee != row.assigned_to:
        await queue_event(session, row, "support.ticket.assigned.v1", staff=True)
    if row.priority == "Urgent" and old_priority != row.priority:
        await queue_event(session, row, "support.ticket.urgent.v1", staff=True)
    await session.commit(); await publish_best_effort(str(row.id), {"type": "ticket.updated", "ticket_id": str(row.id), "status": row.status, "priority": row.priority})
    return await ticket_view(session, row, agent, True)

@admin.post("/tickets/{ticket_id}/messages", response_model=MessageView)
async def admin_reply(ticket_id: UUID, data: MessageCreate, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    row = await ticket_for(session, ticket_id, agent, True)
    body = clean_text(data.body)
    if not body:
        raise HTTPException(422, "Message cannot be empty.")
    msg, created = await persist_message(session, row, agent, "admin", data.client_message_id, body)
    if created:
        previous_status = row.status
        row.updated_at = datetime.now(UTC)
        row.status = "Waiting for Customer"
        if previous_status != row.status:
            session.add(StatusEvent(ticket_id=row.id, actor_id=agent, from_status=previous_status, to_status=row.status))
        await queue_event(session, row, "support.ticket.reply.v1")
        session.add(AuditLog(ticket_id=row.id, actor_id=agent, action="reply.sent", details={"message_id": str(msg.id)}))
    result = MessageView.model_validate(msg)
    await session.commit()
    await publish_best_effort(str(ticket_id), {"type": "message", "message": result.model_dump(mode="json")})
    return result

@admin.get("/metrics")
async def support_metrics(_agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    total = await session.scalar(select(func.count()).select_from(Ticket)) or 0
    active = await session.scalar(select(func.count()).select_from(Ticket).where(Ticket.status.in_(["Open", "In Progress", "Waiting for Customer"]))) or 0
    pending = await session.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "Open")) or 0
    satisfaction = await session.scalar(select(func.avg(Ticket.satisfaction)).where(Ticket.satisfaction.is_not(None)))
    first_response = select(Message.ticket_id.label("ticket_id"), func.min(Message.created_at).label("answered_at")).where(Message.author_role == "admin", Message.internal.is_(False)).group_by(Message.ticket_id).subquery()
    response = await session.scalar(select(func.avg(func.extract("epoch", first_response.c.answered_at - Ticket.created_at))).join(first_response, first_response.c.ticket_id == Ticket.id))
    resolution = await session.scalar(select(func.avg(func.extract("epoch", Ticket.resolved_at - Ticket.created_at))).where(Ticket.resolved_at.is_not(None)))
    return {"total_tickets": total, "active_tickets": active, "open_tickets": pending, "average_satisfaction": round(float(satisfaction), 2) if satisfaction is not None else None, "average_response_seconds": round(float(response), 1) if response is not None else None, "average_resolution_seconds": round(float(resolution), 1) if resolution is not None else None}

@admin.get("/tickets/{ticket_id}/attachments")
async def admin_attachments(ticket_id: UUID, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    await ticket_for(session, ticket_id, agent, True)
    rows = (await session.execute(select(Attachment.id, Attachment.message_id, Attachment.filename, Attachment.size).join(Message, Message.id == Attachment.message_id).where(Message.ticket_id == ticket_id, Message.internal.is_(False)))).all()
    return {"items": [{"id": str(row.id), "message_id": str(row.message_id), "filename": row.filename, "size": row.size} for row in rows]}

@admin.get("/agents")
async def list_agents(_agent: AgentId):
    values = {v.strip() for v in (settings.admin_user_ids + "," + settings.support_agent_user_ids).split(",") if v.strip()}
    return {"items": sorted(values)}

@admin.get("/tickets/{ticket_id}/audit")
async def ticket_audit(ticket_id: UUID, agent: AgentId, session: Annotated[AsyncSession, Depends(get_db)]):
    await ticket_for(session, ticket_id, agent, True)
    rows = (await session.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.created_at.desc()).limit(100))).all()
    return {"items": [{"id": str(row.id), "actor_id": str(row.actor_id), "action": row.action, "details": row.details, "created_at": row.created_at.isoformat()} for row in rows]}

@router.websocket("/ws/support/tickets/{ticket_id}")
async def ticket_socket(websocket: WebSocket, ticket_id: UUID):
    try: user_id = await websocket_user(websocket)
    except HTTPException as exc:
        logger.info("Support WebSocket denied by session or origin check (status %s).", exc.status_code)
        await websocket.close(code=4401 if exc.status_code == 401 else 4403)
        return
    is_agent = str(user_id).lower() in {v.strip().lower() for v in (settings.admin_user_ids + "," + settings.support_agent_user_ids).split(",") if v.strip()}
    async with SessionLocal() as session:
        try: await ticket_for(session, ticket_id, user_id, is_agent)
        except HTTPException: await websocket.close(code=4404); return
    await websocket.accept()
    async def sender():
        try:
            async with aclosing(listen(str(ticket_id))) as events:
                async for payload in events:
                    await websocket.send_text(payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Support WebSocket subscriber failed (%s).", type(exc).__name__)
            with suppress(Exception): await websocket.close(code=1011, reason="Realtime updates unavailable")
    send_task = asyncio.create_task(sender())
    checked_at = asyncio.get_running_loop().time()
    try:
        while True:
            delay = max(0, 30 - (asyncio.get_running_loop().time() - checked_at))
            if delay == 0:
                try:
                    await websocket_user(websocket)
                except HTTPException as exc:
                    await websocket.close(code=4401 if exc.status_code in (401, 403) else 1011)
                    break
                checked_at = asyncio.get_running_loop().time()
                delay = 30
            try:
                frame = await asyncio.wait_for(websocket.receive_text(), timeout=delay)
            except TimeoutError:
                continue
            if len(frame.encode()) > 32768:
                await websocket.close(code=1009)
                break
            try:
                data = json.loads(frame)
            except ValueError:
                await websocket.send_json({"type": "error", "message": "Invalid message format."})
                continue
            if not isinstance(data, dict):
                await websocket.send_json({"type": "error", "message": "Invalid message format."})
                continue
            if data.get("type") in {"typing", "read"}:
                try:
                    await rate_limit(user_id, "presence")
                except HTTPException:
                    continue
            if data.get("type") == "typing":
                await publish_best_effort(str(ticket_id), {"type": "typing", "user_id": str(user_id), "active": bool(data.get("active"))})
            elif data.get("type") == "read":
                async with SessionLocal() as session:
                    await session.execute(update(Message).where(Message.ticket_id == ticket_id, Message.author_id != user_id, Message.internal.is_(False), Message.read_at.is_(None)).values(read_at=datetime.now(UTC))); await session.commit()
                await publish_best_effort(str(ticket_id), {"type": "read", "user_id": str(user_id), "at": datetime.now(UTC).isoformat()})
            elif data.get("type") == "message":
                try: message = MessageCreate.model_validate(data)
                except Exception: await websocket.send_json({"type": "error", "message": "Invalid message format."}); continue
                async with SessionLocal() as session:
                    await rate_limit(user_id, "message")
                    row = await ticket_for(session, ticket_id, user_id, is_agent)
                    body = clean_text(message.body)
                    if not body: await websocket.send_json({"type": "error", "message": "Message cannot be empty."}); continue
                    previous_status = row.status
                    msg, created = await persist_message(session, row, user_id, "admin" if is_agent else "customer", message.client_message_id, body)
                    if not created:
                        result = {"id": str(msg.id), "ticket_id": str(ticket_id), "author_id": str(user_id), "author_role": msg.author_role, "client_message_id": str(msg.client_message_id), "body": msg.body, "internal": False, "read_at": None, "created_at": msg.created_at.isoformat()}
                        await publish_best_effort(str(ticket_id), {"type": "message", "message": result})
                        await websocket.send_json({"type": "ack", "client_message_id": str(message.client_message_id), "message_id": str(msg.id)})
                        await session.commit()
                        continue
                    row.updated_at = datetime.now(UTC)
                    if is_agent:
                        row.status = "Waiting for Customer"
                        await queue_event(session, row, "support.ticket.reply.v1")
                    elif previous_status in ("Resolved", "Closed"):
                        row.status = "Open"
                        await queue_event(session, row, "support.ticket.reopened.v1")
                    else:
                        row.status = "In Progress"
                    if not is_agent:
                        await queue_event(session, row, "support.ticket.customer_reply.v1", staff=True)
                    if previous_status != row.status: session.add(StatusEvent(ticket_id=row.id, actor_id=user_id, from_status=previous_status, to_status=row.status))
                    await session.commit(); await session.refresh(msg)
                    result = {"id": str(msg.id), "ticket_id": str(ticket_id), "author_id": str(user_id), "author_role": msg.author_role, "client_message_id": str(msg.client_message_id), "body": body, "internal": False, "read_at": None, "created_at": msg.created_at.isoformat()}
                    await publish_best_effort(str(ticket_id), {"type": "message", "message": result})
                    await websocket.send_json({"type": "ack", "client_message_id": str(message.client_message_id), "message_id": str(msg.id)})
            else: await websocket.send_json({"type": "error", "message": "Unsupported chat event."})
    except WebSocketDisconnect: pass
    finally:
        send_task.cancel()
        with suppress(asyncio.CancelledError):
            await send_task
