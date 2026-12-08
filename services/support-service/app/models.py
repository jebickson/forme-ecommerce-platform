from datetime import datetime
from uuid import uuid4
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, Uuid, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase): pass

class Ticket(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_support_tickets_customer_updated", "customer_id", "updated_at"),
        Index("ix_support_tickets_status_priority", "status", "priority"),
        Index("uq_support_ticket_customer_request", "customer_id", "client_request_id", unique=True, postgresql_where=text("client_request_id IS NOT NULL")),
    )
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    customer_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    order_id: Mapped[object | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    client_request_id: Mapped[object | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Open")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="Medium")
    assigned_to: Mapped[object | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    satisfaction: Mapped[int | None] = mapped_column(Integer)
    satisfaction_comment: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    messages: Mapped[list["Message"]] = relationship(back_populates="ticket", cascade="all, delete-orphan")
    status_history: Mapped[list["StatusEvent"]] = relationship(back_populates="ticket", cascade="all, delete-orphan")

class StatusEvent(Base):
    __tablename__ = "support_status_events"
    __table_args__ = (Index("ix_support_status_ticket_created", "ticket_id", "created_at"),)
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[object] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ticket: Mapped[Ticket] = relationship(back_populates="status_history")

class Message(Base):
    __tablename__ = "support_messages"
    __table_args__ = (UniqueConstraint("ticket_id", "author_id", "client_message_id", name="uq_support_message_client_id"), Index("ix_support_messages_ticket_created", "ticket_id", "created_at"))
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[object] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    author_role: Mapped[str] = mapped_column(String(16), nullable=False)
    client_message_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    internal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ticket: Mapped[Ticket] = relationship(back_populates="messages")

class Attachment(Base):
    __tablename__ = "support_attachments"
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    message_id: Mapped[object] = mapped_column(ForeignKey("support_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    storage_name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(180), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)

class ReadState(Base):
    __tablename__ = "support_read_states"
    __table_args__ = (UniqueConstraint("ticket_id", "user_id", name="uq_support_read_state_user_ticket"),)
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[object] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class OutboxEvent(Base):
    __tablename__ = "support_outbox_events"
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class AuditLog(Base):
    __tablename__ = "support_audit_logs"
    __table_args__ = (Index("ix_support_audit_ticket_created", "ticket_id", "created_at"),)
    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    ticket_id: Mapped[object] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
