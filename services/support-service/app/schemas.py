from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

Category = Literal["order", "payment", "delivery", "return", "refund", "product", "general"]
Status = Literal["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"]
Priority = Literal["Low", "Medium", "High", "Urgent"]

class TicketCreate(BaseModel):
    category: Category
    subject: str = Field(min_length=4, max_length=160)
    message: str = Field(min_length=1, max_length=5000)
    order_id: UUID | None = None
    client_request_id: UUID | None = None

class MessageCreate(BaseModel):
    client_message_id: UUID
    body: str = Field(min_length=1, max_length=5000)

class TicketUpdate(BaseModel):
    status: Status | None = None
    priority: Priority | None = None
    assigned_to: UUID | None = None
    note: str | None = Field(default=None, max_length=5000)

class RatingInput(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)

class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    author_id: UUID
    author_role: str
    client_message_id: UUID
    body: str
    internal: bool
    read_at: datetime | None
    created_at: datetime

class StatusEventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    actor_id: UUID
    from_status: str | None
    to_status: str
    note: str | None
    created_at: datetime

class TicketView(BaseModel):
    id: UUID
    reference: str
    customer_id: UUID
    category: str
    subject: str
    order_id: UUID | None
    status: str
    priority: str
    assigned_to: UUID | None
    satisfaction: int | None
    created_at: datetime
    updated_at: datetime
    unread_count: int = 0
    messages: list[MessageView] = []
    status_history: list[StatusEventView] = []

class TicketPage(BaseModel):
    items: list[TicketView]
    total: int
    offset: int
    limit: int

class FAQItem(BaseModel): question: str; answer: str
