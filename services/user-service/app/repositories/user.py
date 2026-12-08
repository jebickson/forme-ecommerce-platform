import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserOutboxEvent
from app.schemas import UserRegister, UserUpdate


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, data: UserRegister, hashed_password: str) -> User:
        user = User(
            email=data.email,
            hashed_password=hashed_password,
            first_name=data.first_name,
            last_name=data.last_name,
        )
        self.session.add(user)
        await self.session.flush()  # sends INSERT but doesn't commit yet
        await self.session.refresh(user)  # loads generated fields (id, created_at)
        event_id = uuid.uuid4()
        self.session.add(
            UserOutboxEvent(
                id=event_id,
                event_key=f"user.registered:{user.id}",
                event_type="account.registered.v1",
                payload={
                    "event_id": str(event_id),
                    "event_type": "account.registered.v1",
                    "user_id": str(user.id),
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "occurred_at": datetime.now(UTC).isoformat(),
                },
            )
        )
        return user

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(User).where(User.email == email)
        )
        return result.scalar_one_or_none()

    async def active_ids(self, user_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        if not user_ids:
            return set()
        return set(await self.session.scalars(
            select(User.id).where(User.id.in_(user_ids), User.is_active.is_(True))
        ))

    async def list_users(
        self,
        *,
        query: str | None,
        offset: int,
        limit: int,
    ) -> tuple[list[User], int]:
        statement = select(User)
        filters = []
        if query:
            pattern = f"%{query.strip()}%"
            filters.append(
                or_(
                    User.email.ilike(pattern),
                    User.first_name.ilike(pattern),
                    User.last_name.ilike(pattern),
                )
            )
        if filters:
            statement = statement.where(*filters)
        total = await self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        users = await self.session.scalars(
            statement.order_by(User.created_at.desc()).offset(offset).limit(limit)
        )
        return list(users.all()), total or 0

    async def count_users(self) -> int:
        return (
            await self.session.scalar(select(func.count()).select_from(User)) or 0
        )

    async def registration_analytics(self, start_date: date, end_date: date) -> dict[str, int]:
        timezone = ZoneInfo("Asia/Kolkata")
        start = datetime.combine(start_date, time.min, timezone).astimezone(UTC)
        end = datetime.combine(end_date + timedelta(days=1), time.min, timezone).astimezone(UTC)
        length = (end_date - start_date).days + 1
        previous_start = (datetime.combine(start_date, time.min, timezone) - timedelta(days=length)).astimezone(UTC)
        current_count = await self.session.scalar(select(func.count(User.id)).where(User.created_at >= start, User.created_at < end))
        previous_count = await self.session.scalar(select(func.count(User.id)).where(User.created_at >= previous_start, User.created_at < start))
        total = await self.session.scalar(select(func.count(User.id)).where(User.created_at < end))
        previous_total = await self.session.scalar(select(func.count(User.id)).where(User.created_at < start))
        return {"total_customers": int(total or 0), "previous_total_customers": int(previous_total or 0),
                "new_customers": int(current_count or 0), "previous_new_customers": int(previous_count or 0)}

    async def update(self, user: User, data: UserUpdate) -> User:
        update_data = data.model_dump(exclude_none=True)
        for field, value in update_data.items():
            setattr(user, field, value)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        await self.session.delete(user)
        await self.session.flush()

    async def exists_by_email(self, email: str) -> bool:
        result = await self.session.execute(
            select(User.id).where(User.email == email)
        )
        return result.scalar_one_or_none() is not None
