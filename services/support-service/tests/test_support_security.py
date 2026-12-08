import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from sqlalchemy import UniqueConstraint
from app.auth import admin_user, allowed_ids, websocket_user
from app.config import settings
from app.models import Message, OutboxEvent, StatusEvent, Ticket
from app.outbox import event_message
from app import routers
from app.routers import clean_text, ticket_for
from app.schemas import MessageCreate, StatusEventView, TicketCreate, TicketUpdate


def test_amqp_message_id_uses_the_payload_event_id_for_legacy_rows():
    event_id = str(uuid.uuid4())
    event_type = "support.ticket.reply.v1"
    row = OutboxEvent(id=uuid.uuid4(), event_type=event_type, payload={"event_id": event_id})
    assert event_message(row).message_id == event_id
    assert event_message(row).type == event_type

def test_user_text_is_plain_text_and_controls_are_removed():
    assert clean_text("<script>alert(1)</script>Hello &amp; welcome") == "alert(1)Hello & welcome"
    assert clean_text("safe" + chr(0) + "message") == "safemessage"

def test_customer_ticket_input_is_bounded_and_category_is_validated():
    ticket = TicketCreate(category="order", subject="Order status", message="Where is my order?")
    assert ticket.category == "order"
    with pytest.raises(ValueError): TicketCreate(category="password", subject="Question", message="Help")
    with pytest.raises(ValueError): TicketCreate(category="general", subject="Hi", message="Help")

def test_message_identifier_and_status_are_validated():
    client_id = uuid.uuid4()
    assert MessageCreate(client_message_id=client_id, body="Hi").client_message_id == client_id
    with pytest.raises(ValueError): TicketUpdate(status="Paid")

def test_ticket_status_history_serializes_orm_rows():
    event = SimpleNamespace(actor_id=uuid.uuid4(), from_status=None, to_status="Open", note="Request created.", created_at=datetime.now(UTC))
    assert StatusEventView.model_validate(event).to_status == "Open"

def test_ticket_create_accepts_optional_uuid_order_and_rejects_invalid_order_id():
    assert TicketCreate(category="general", subject="Need help", message="Please contact me.").order_id is None
    order_id = uuid.uuid4()
    assert TicketCreate(category="order", subject="Order help", message="Please check this.", order_id=order_id).order_id == order_id
    with pytest.raises(ValueError): TicketCreate(category="order", subject="Order help", message="Please check this.", order_id="not-a-uuid")

@pytest.mark.asyncio
@pytest.mark.parametrize("linked_order", [None, uuid.uuid4()])
async def test_create_ticket_returns_serializable_ticket_with_or_without_order(monkeypatch, linked_order):
    user_id = uuid.uuid4()
    class Rows:
        def __init__(self, values): self.values = values
        def all(self): return self.values
    class Session:
        def __init__(self): self.rows = []; self.committed = False
        def add_all(self, values): self.rows.extend(values)
        def add(self, value):
            if isinstance(value, StatusEvent): value.created_at = datetime.now(UTC)
            self.rows.append(value)
        async def flush(self):
            for value in self.rows:
                if hasattr(value, "reference"):
                    value.created_at = value.updated_at = datetime.now(UTC); value.status = value.status or "Open"; value.priority = value.priority or "Medium"
        async def refresh(self, _value): return None
        async def commit(self): self.committed = True
        async def scalar(self, _query): return 0
        async def scalars(self, query):
            entity = query.column_descriptions[0].get("entity")
            model = Ticket if entity is Ticket else StatusEvent
            return Rows([value for value in self.rows if isinstance(value, model)])
    verified_orders = []
    async def allow_ticket(_user_id, _action): return None
    async def verify_order(order_id, _token, customer_id): verified_orders.append((order_id, customer_id))
    async def no_broadcast(*_args): return None
    monkeypatch.setattr(routers, "rate_limit", allow_ticket)
    monkeypatch.setattr(routers, "verify_owned_order", verify_order)
    monkeypatch.setattr(routers, "publish", no_broadcast)
    session = Session()
    request = SimpleNamespace(cookies={}, headers={})
    ticket = await routers.create_ticket(TicketCreate(category="general", subject="Need support", message="Please help me." , order_id=linked_order), request, user_id, session)
    assert session.committed
    assert ticket.customer_id == user_id and ticket.status == "Open"
    assert ticket.status_history[0].to_status == "Open"
    assert verified_orders == ([(linked_order, user_id)] if linked_order else [])
    customer_page = await routers.list_tickets(user_id, session, offset=0, limit=20)
    admin_page = await routers.admin_list_tickets(user_id, session, q=None, status=None, priority=None, offset=0, limit=25)
    assert customer_page.items[0].reference == ticket.reference
    assert admin_page.items[0].reference == ticket.reference

@pytest.mark.asyncio
async def test_ticket_create_retry_returns_original_ticket_without_inserting_another(monkeypatch):
    customer_id, request_id = uuid.uuid4(), uuid.uuid4()
    existing = Ticket(id=uuid.uuid4(), reference="JBS-TEST-RETRY", customer_id=customer_id, client_request_id=request_id, category="general", subject="Need support", status="Open", priority="Medium", created_at=datetime.now(UTC), updated_at=datetime.now(UTC))
    event = SimpleNamespace(actor_id=customer_id, from_status=None, to_status="Open", note="Request created.", created_at=datetime.now(UTC))
    class Rows:
        def all(self): return [event]
    class Session:
        async def scalar(self, query): return existing if query.column_descriptions[0].get("entity") is Ticket else 0
        async def scalars(self, _query): return Rows()
        def add(self, _value): raise AssertionError("idempotent retry must not insert rows")
    async def allow_ticket(_user_id, _action): return None
    monkeypatch.setattr(routers, "rate_limit", allow_ticket)
    result = await routers.create_ticket(TicketCreate(category="general", subject="Need support", message="Please help me.", client_request_id=request_id), SimpleNamespace(cookies={}, headers={}), customer_id, Session())
    assert result.id == existing.id and result.reference == existing.reference

def test_message_client_identifier_has_a_database_uniqueness_constraint():
    assert any(isinstance(item, UniqueConstraint) and set(item.columns.keys()) == {"ticket_id", "author_id", "client_message_id"} for item in Message.__table__.constraints)

def test_customer_ticket_request_has_a_partial_unique_idempotency_index():
    index = next(item for item in Ticket.__table__.indexes if item.name == "uq_support_ticket_customer_request")
    assert index.unique and [column.name for column in index.columns] == ["customer_id", "client_request_id"]

@pytest.mark.asyncio
async def test_redis_publish_failure_does_not_turn_saved_write_into_request_failure(monkeypatch):
    async def fail_publish(*_args): raise ConnectionError("test Redis outage")
    monkeypatch.setattr(routers, "publish", fail_publish)
    await routers.publish_best_effort(str(uuid.uuid4()), {"type": "message"})

def test_agent_allowlist_parsing_is_normalized_and_ignores_empty_values():
    assert allowed_ids(" ABC , , def ") == {"abc", "def"}

@pytest.mark.asyncio
async def test_normal_customer_cannot_call_admin_support_endpoints(monkeypatch):
    customer_id = uuid.uuid4()
    monkeypatch.setattr(settings, "admin_user_ids", str(uuid.uuid4()))
    monkeypatch.setattr(settings, "support_agent_user_ids", "")
    with pytest.raises(HTTPException) as error: await admin_user(customer_id)
    assert error.value.status_code == 403

@pytest.mark.asyncio
async def test_customer_cannot_access_another_users_ticket():
    ticket_id, owner_id, customer_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    class Session:
        async def get(self, _model, _ticket_id): return SimpleNamespace(id=ticket_id, customer_id=owner_id)
    with pytest.raises(HTTPException) as error: await ticket_for(Session(), ticket_id, customer_id, False)
    assert error.value.status_code == 404

@pytest.mark.asyncio
async def test_websocket_rejects_disallowed_origin_before_authentication():
    socket = SimpleNamespace(headers={"origin": "https://attacker.example"}, cookies={})
    with pytest.raises(HTTPException) as error: await websocket_user(socket)
    assert error.value.status_code == 403

@pytest.mark.asyncio
async def test_websocket_requires_session_cookie_even_for_allowed_origin():
    socket = SimpleNamespace(headers={"origin": settings.allowed_origins.split(",")[0]}, cookies={})
    with pytest.raises(HTTPException) as error: await websocket_user(socket)
    assert error.value.status_code == 401
