import base64
import hashlib
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import BusinessError
from app.infrastructure.yandex import YandexClient
from app.models.auth import WebLoginContext
from app.models.base import now
from app.service.auth import digest
from app.service.web_auth import BrowserCookies, WebAuthService
from tests.unit.test_services import Database

pytestmark = pytest.mark.anyio


async def test_start_binds_one_time_state_and_s256_verifier_to_browser():
    settings = Settings(
        _env_file=None,
        yandex_client_ids=["web"],
        yandex_web_client_id="web",
        csrf_secret="isolated-oauth-test-secret-at-least-32-characters",
    )
    limiter = SimpleNamespace(check=AsyncMock())
    service = WebAuthService(Database(), settings, None, limiter)
    context = WebLoginContext(digest=digest("browser"), expires_at=now() + timedelta(seconds=5))
    service.repo = SimpleNamespace(
        login_context=AsyncMock(return_value=context),
        web_session=AsyncMock(return_value=None),
        add=AsyncMock(),
        expire_oauth_attempts=AsyncMock(),
    )
    token = service.security.issue(service.binding(context))
    result = await service.oauth_start(
        BrowserCookies(login="browser"), token, settings.web_origin, "127.0.0.1"
    )
    query = parse_qs(urlsplit(result.body.authorization_url).query)
    record = service.repo.add.call_args.args[0]
    assert record.digest == digest(query["state"][0]) == result.body.attempt_id
    assert query["response_type"] == ["code"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == [
        base64.urlsafe_b64encode(hashlib.sha256(record.verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    ]
    assert record.binding == service.binding(context)
    assert 43 <= len(record.verifier) <= 128
    assert record.verifier not in result.body.model_dump_json()
    assert result.login_cookie == "browser" and result.body.expires_in == 600
    assert (context.expires_at - now()).total_seconds() > 590
    service.repo.expire_oauth_attempts.assert_awaited_once_with(service.binding(context))
    limiter.check.assert_awaited_once_with("yandex", "127.0.0.1", 20)


async def test_exchange_uses_pkce_body_and_checks_exact_web_client():
    def handle(request):
        if request.url == "https://oauth.yandex.ru/token":
            assert request.method == "POST"
            assert "authorization" not in request.headers
            assert parse_qs(request.content.decode()) == {
                "grant_type": ["authorization_code"],
                "code": ["one-time-code"],
                "client_id": ["web"],
                "code_verifier": ["verifier"],
            }
            return httpx.Response(
                200, json={"access_token": "provider-token", "token_type": "bearer"}
            )
        assert request.headers["Authorization"] == "OAuth provider-token"
        return httpx.Response(200, json={"id": "123", "client_id": "mobile"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        with pytest.raises(BusinessError) as error:
            await YandexClient(http, ["web", "mobile"]).oauth_identity(
                "one-time-code", "verifier", "web"
            )
        assert error.value.code == "PROVIDER_CLIENT_MISMATCH"


@pytest.mark.parametrize(
    "status,data,expected",
    [
        (400, {"error": "invalid_grant"}, "INVALID_OAUTH_CODE"),
        (400, {"error": "invalid_client"}, "IDENTITY_PROVIDER_UNAVAILABLE"),
        (503, {}, "IDENTITY_PROVIDER_UNAVAILABLE"),
        (200, [], "IDENTITY_PROVIDER_UNAVAILABLE"),
        (200, {"access_token": "token", "token_type": 123}, "IDENTITY_PROVIDER_UNAVAILABLE"),
        (200, {"access_token": "", "token_type": "bearer"}, "IDENTITY_PROVIDER_UNAVAILABLE"),
    ],
)
async def test_bad_token_exchange_fails_closed(status, data, expected):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=data))
    ) as http:
        with pytest.raises(BusinessError) as error:
            await YandexClient(http, ["web"]).oauth_identity("code", "verifier", "web")
        assert error.value.code == expected


async def test_token_exchange_timeout_is_unavailable():
    def timeout(request):
        raise httpx.ReadTimeout("provider timeout")

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
        with pytest.raises(BusinessError) as error:
            await YandexClient(http, ["web"]).oauth_identity("code", "verifier", "web")
        assert error.value.code == "IDENTITY_PROVIDER_UNAVAILABLE"
