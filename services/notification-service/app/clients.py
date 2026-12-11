import uuid

import httpx
from shop_resilience import ResilientClient

from app.config import settings
from app.schemas import UserContact
from pydantic import TypeAdapter


class UserContactClient:
    def __init__(self) -> None:
        self._client = ResilientClient(
            dependency="user-service",
            base_url=settings.user_service_url.rstrip("/"),
            timeout=httpx.Timeout(
                settings.request_read_timeout,
                connect=settings.request_connect_timeout,
            ),
        )

    async def get_contact(self, user_id: uuid.UUID, *, active_only: bool = False) -> UserContact | None:
        try:
            response = await self._client.get(
                f"/internal/users/{user_id}/contact",
                params={"active_only": "true"} if active_only else None,
                headers={
                    "X-Internal-Service-Token": (
                        settings.user_service_token.get_secret_value()
                    )
                },
            )
        except httpx.HTTPError as error:
            raise RuntimeError("User Service is unavailable.") from error
        if response.status_code == 404:
            return None
        if response.status_code >= 500:
            raise RuntimeError("User Service is unavailable.")
        if response.status_code != 200:
            raise RuntimeError("User contact lookup was rejected.")
        return UserContact.model_validate(response.json())

    async def close(self) -> None:
        await self._client.aclose()

    async def inventory_recipients(self) -> set[uuid.UUID]:
        response = await self._client.get(
            "/internal/users/inventory-recipients",
            headers={"X-Internal-Service-Token": settings.user_service_token.get_secret_value()},
        )
        response.raise_for_status()
        return TypeAdapter(set[uuid.UUID]).validate_python(response.json()["items"])

    async def support_recipients(
        self, assigned_to: uuid.UUID | None, exclude: uuid.UUID | None = None
    ) -> set[uuid.UUID]:
        response = await self._client.get(
            "/internal/users/support-recipients",
            params={key: str(value) for key, value in {
                "assigned_to": assigned_to, "exclude": exclude,
            }.items() if value is not None},
            headers={"X-Internal-Service-Token": settings.user_service_token.get_secret_value()},
        )
        response.raise_for_status()
        return TypeAdapter(set[uuid.UUID]).validate_python(response.json()["items"])


    async def get_reset_delivery(self, reset_id: uuid.UUID) -> dict | None:
        token = settings.password_reset_mail_token.get_secret_value()
        if not token:
            raise RuntimeError("Password reset email authentication is not configured.")
        response = await self._client.get(
            f"/internal/password-resets/{reset_id}/delivery",
            headers={"X-Password-Reset-Mail-Token": token},
        )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RuntimeError("Password reset email details are unavailable.")
        return response.json()
