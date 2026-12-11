import httpx
import pytest
from fastapi import HTTPException

from app.dependencies import ResilientClient, verify_session


@pytest.mark.asyncio
@pytest.mark.parametrize(("remote_status", "expected"), [(204, None), (401, 401), (403, 401), (503, 503)])
async def test_session_check_honors_user_service_verdict(monkeypatch, remote_status, expected):
    async_client = ResilientClient

    def reply(request):
        assert request.url.path == "/auth/session"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(remote_status)

    monkeypatch.setattr(
        "app.dependencies.ResilientClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(reply), **kwargs),
    )
    if expected is None:
        await verify_session("test-token")
    else:
        with pytest.raises(HTTPException) as error:
            await verify_session("test-token")
        assert error.value.status_code == expected
