import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from redis.exceptions import RedisError
from sqlalchemy import select

from app.infrastructure.yandex import YandexClient
from app.models.auth import Session, User, WebOAuthAttempt
from app.models.base import now
from tests.integration.conftest import login
from tests.integration.test_web_auth_contract import (
    ACCESS,
    LOGIN,
    ORIGIN,
    REFRESH,
    assert_cookie,
    browser_client,
    cookies_header,
    protected,
    web_login,
)

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
async def oauth(api):
    _, app = api
    settings = app.state.settings
    settings.yandex_web_client_id = "test-web"
    settings.yandex_client_ids.append("test-web")
    calls = []

    def handle(request):
        calls.append(request)
        if request.url == "https://oauth.yandex.ru/token":
            form = parse_qs(request.content.decode())
            assert form["client_id"] == ["test-web"]
            assert 43 <= len(form["code_verifier"][0]) <= 128
            assert "client_secret" not in form
            if form["code"] == ["invalid"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if form["code"] == ["unavailable"]:
                return httpx.Response(503)
            return httpx.Response(
                200, json={"access_token": "private-provider-token", "token_type": "bearer"}
            )
        token = request.headers["Authorization"].removeprefix("OAuth ")
        return httpx.Response(
            200,
            json={
                "id": "oauth-reader" if token == "private-provider-token" else token,
                "client_id": "test-web" if token == "private-provider-token" else "test-mobile",
                "display_name": "Читатель",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as provider:
        app.state.yandex = YandexClient(provider, settings.yandex_client_ids)
        async with browser_client(api) as browser:
            yield browser, app, calls


async def start(browser):
    token = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    response = await browser.post("auth/web/oauth/start", headers=protected(token))
    assert response.status_code == 200, response.text
    result = response.json()
    url = urlsplit(result["authorization_url"])
    assert (url.scheme, url.netloc, url.path) == ("https", "oauth.yandex.ru", "/authorize")
    query = parse_qs(url.query)
    assert query["redirect_uri"] == [f"{ORIGIN}/api/v1/auth/web/oauth/callback"]
    return query["state"][0], result, response


def callback_result(response):
    assert response.status_code == 303, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    location = urlsplit(response.headers["location"])
    assert (location.scheme, location.netloc, location.path) == (
        "https",
        "test",
        "/auth/yandex/complete",
    )
    assert "private-provider-token" not in response.text + response.headers["location"]
    return {key: value[0] for key, value in parse_qs(location.query).items()}


async def test_oauth_cookie_session_and_one_time_callback(oauth):
    browser, app, calls = oauth
    state, result, response = await start(browser)
    assert_cookie(response, LOGIN, "/", 600)
    async with app.state.sessions() as db:
        attempt = await db.get(WebOAuthAttempt, result["attempt_id"])
        assert attempt.digest != state and attempt.used_at is None and attempt.verifier
    response = await browser.get(
        "auth/web/oauth/callback", params={"state": state, "code": "valid"}
    )
    assert callback_result(response) == {"result": "success", "attempt": result["attempt_id"]}
    assert_cookie(response, ACCESS, "/", 900)
    assert_cookie(response, REFRESH, "/api/v1/auth/web", 2592000)
    assert_cookie(response, LOGIN, "/", 0)
    assert (await browser.get("me")).json()["role"] == "user"
    async with app.state.sessions() as db:
        attempt = await db.get(WebOAuthAttempt, result["attempt_id"])
        assert attempt.used_at and attempt.verifier == ""
    before = cookies_header(browser)
    response = await browser.get(
        "auth/web/oauth/callback", params={"state": state, "code": "valid"}
    )
    assert callback_result(response)["result"] == "error"
    assert not response.headers.get_list("set-cookie") and cookies_header(browser) == before
    assert len(calls) == 2  # One exchange, one /info. Replays never contact Yandex.


@pytest.mark.parametrize(
    "kind", ["missing", "tampered", "expired", "denied", "invalid", "unavailable", "duplicate"]
)
async def test_callback_failures_preserve_existing_session(oauth, kind):
    browser, app, calls = oauth
    await web_login(browser)
    state, result, _ = await start(browser)
    before = cookies_header(browser)
    params = {"state": state, "code": "valid"}
    if kind == "missing":
        params.pop("state")
    elif kind == "tampered":
        params["state"] = "x" * 64
    elif kind == "expired":
        async with app.state.sessions() as db, db.begin():
            attempt = await db.get(WebOAuthAttempt, result["attempt_id"])
            attempt.expires_at = now() - timedelta(seconds=1)
    elif kind == "denied":
        params = {"state": state, "error": "access_denied"}
    elif kind in {"invalid", "unavailable"}:
        params["code"] = kind
    elif kind == "duplicate":
        params = [("state", state), ("state", state), ("code", "valid")]
    response = await browser.get("auth/web/oauth/callback", params=params)
    outcome = callback_result(response)
    assert outcome["result"] == "error"
    assert not response.headers.get_list("set-cookie") and cookies_header(browser) == before
    assert (await browser.get("me")).status_code == 200
    assert len(calls) == (2 if kind in {"invalid", "unavailable"} else 1)


async def test_other_browser_cannot_consume_state_and_logout_invalidates_attempt(oauth, api):
    browser, _, calls = oauth
    state, _, _ = await start(browser)
    async with browser_client(api) as other:
        await other.get("auth/web/csrf")
        response = await other.get(
            "auth/web/oauth/callback", params={"state": state, "code": "valid"}
        )
        assert callback_result(response)["result"] == "error"
    assert not calls
    assert (
        callback_result(
            await browser.get("auth/web/oauth/callback", params={"state": state, "code": "valid"})
        )["result"]
        == "success"
    )
    token = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    state, _, _ = await start(browser)
    await browser.post("auth/web/logout", headers=protected(token))
    calls.clear()
    response = await browser.get(
        "auth/web/oauth/callback", params={"state": state, "code": "valid"}
    )
    assert callback_result(response)["result"] == "error" and not calls
    assert (await browser.get("me")).status_code == 401


async def test_concurrent_callback_exchanges_only_once(oauth):
    browser, app, calls = oauth
    state, _, _ = await start(browser)
    headers = {"Cookie": cookies_header(browser)}
    responses = await asyncio.gather(
        *(
            browser.get(
                "auth/web/oauth/callback", params={"state": state, "code": "valid"}, headers=headers
            )
            for _ in range(2)
        )
    )
    assert sorted(callback_result(r)["result"] for r in responses) == ["error", "success"]
    assert len(calls) == 2
    async with app.state.sessions() as db:
        assert len(list(await db.scalars(select(Session)))) == 1


async def test_new_attempt_invalidates_exchange_already_in_progress(oauth, monkeypatch):
    browser, app, _ = oauth
    state, _, _ = await start(browser)
    entered, resume = asyncio.Event(), asyncio.Event()
    original = app.state.yandex.oauth_identity

    async def paused(*args):
        entered.set()
        await resume.wait()
        return await original(*args)

    monkeypatch.setattr(app.state.yandex, "oauth_identity", paused)
    task = asyncio.create_task(
        browser.get("auth/web/oauth/callback", params={"state": state, "code": "valid"})
    )
    await asyncio.wait_for(entered.wait(), timeout=5)
    fresh, _, _ = await start(browser)
    resume.set()
    assert callback_result(await task)["result"] == "error"
    assert (await browser.get("me")).status_code == 401
    assert (
        callback_result(
            await browser.get("auth/web/oauth/callback", params={"state": fresh, "code": "valid"})
        )["result"]
        == "success"
    )


async def test_start_requires_origin_csrf_configuration_and_shared_limiter(oauth, api):
    browser, app, _ = oauth
    token = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    for headers in ({}, {"Origin": ORIGIN}, protected("forged")):
        response = await browser.post("auth/web/oauth/start", headers=headers)
        assert response.status_code == 403 and not response.headers.get_list("set-cookie")
    app.state.settings.yandex_web_client_id = ""
    response = await browser.post("auth/web/oauth/start", headers=protected(token))
    assert (
        response.status_code == 503 and response.json()["code"] == "IDENTITY_PROVIDER_UNAVAILABLE"
    )
    app.state.settings.yandex_web_client_id = "test-web"
    app.state.settings.rate_yandex = 1
    await start(browser)
    response = await browser.post("auth/web/oauth/start", headers=protected(token))
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0
    response = await api[0].post("auth/yandex", json={"access_token": "mobile"})
    assert response.status_code == 429


async def test_callback_works_without_redis_but_new_start_fails_closed(oauth, monkeypatch):
    browser, app, _ = oauth
    state, _, _ = await start(browser)
    token = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    monkeypatch.setattr(app.state.limiter.redis, "eval", AsyncMock(side_effect=RedisError()))
    response = await browser.post("auth/web/oauth/start", headers=protected(token))
    assert response.status_code == 503 and response.json()["code"] == "RATE_LIMITER_UNAVAILABLE"
    response = await browser.get(
        "auth/web/oauth/callback", params={"state": state, "code": "valid"}
    )
    assert callback_result(response)["result"] == "success"


async def test_oauth_preserves_identity_role_and_other_device_sessions(oauth, api):
    from uuid import UUID

    browser, app, _ = oauth
    mobile, pair = await login(api[0], "oauth-reader")
    async with app.state.sessions() as db, db.begin():
        user = await db.get(User, UUID(pair["user"]["id"]))
        user.role = "admin"
    await web_login(browser, "previous-reader")
    previous = cookies_header(browser)
    state, _, _ = await start(browser)
    response = await browser.get(
        "auth/web/oauth/callback", params={"state": state, "code": "valid"}
    )
    assert callback_result(response)["result"] == "success"
    user = (await browser.get("me")).json()
    assert user["id"] == pair["user"]["id"] and user["role"] == "admin"
    assert (await api[0].get("me", headers=mobile)).status_code == 200
    assert (await browser.get("me", headers={"Cookie": previous})).status_code == 401
