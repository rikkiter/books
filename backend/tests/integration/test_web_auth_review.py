"""Regression checks for the browser/mobile authentication boundary."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import func, select

from app.infrastructure.rate_limit import RateLimiter
from app.models.auth import Session, WebLoginContext
from app.models.base import now
from app.service.auth import digest
from tests.integration.conftest import login, upload
from tests.integration.test_web_auth_contract import (
    ACCESS,
    LOGIN,
    ORIGIN,
    assert_unchanged,
    browser_client,
    cookies_header,
    protected,
    web_login,
)

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_anonymous_context_is_persisted_expires_and_is_consumed(api):
    _, app = api
    async with browser_client(api) as browser:
        first = (await browser.get("auth/web/csrf")).json()["csrf_token"]
        raw = browser.cookies.get(LOGIN)
        async with app.state.sessions() as db, db.begin():
            context = await db.get(WebLoginContext, digest(raw))
            assert context is not None and context.digest != raw
            context.expires_at = now() - timedelta(seconds=1)
        before = cookies_header(browser)
        expired = await browser.post(
            "auth/web/yandex", headers=protected(first), json={"access_token": "reader"}
        )
        assert expired.status_code == 403
        assert_unchanged(expired, browser, before)
        fresh = (await browser.get("auth/web/csrf")).json()["csrf_token"]
        assert browser.cookies.get(LOGIN) != raw
        old_cookies = cookies_header(browser)
        response = await browser.post(
            "auth/web/yandex", headers=protected(fresh), json={"access_token": "reader"}
        )
        assert response.status_code == 200
        replay = await browser.post(
            "auth/web/yandex",
            json={"access_token": "reader"},
            headers={**protected(fresh), "Cookie": old_cookies},
        )
        assert replay.status_code == 403 and not replay.headers.get_list("set-cookie")
        async with app.state.sessions() as db:
            assert await db.scalar(select(func.count()).select_from(Session)) == 1


async def test_web_and_mobile_share_login_and_refresh_limits(api):
    mobile, app = api
    async with browser_client(api) as browser:
        initial = (await web_login(browser)).json()
        _, mobile_pair = await login(mobile)
        await app.state.limiter.redis.flushdb()
        app.state.settings.rate_yandex = 1
        csrf = (await browser.get("auth/web/csrf")).json()["csrf_token"]
        denied = await browser.post(
            "auth/web/yandex",
            headers={"Origin": "https://other.test"},
            json={"access_token": "another-reader"},
        )
        assert denied.status_code == 403
        # The rejected CSRF/Origin attempt must not consume the shared login limit.
        signed_in = await browser.post(
            "auth/web/yandex", headers=protected(csrf), json={"access_token": "another-reader"}
        )
        assert signed_in.status_code == 200
        limited = await mobile.post("auth/yandex", json={"access_token": "mobile-reader"})
        assert limited.status_code == 429 and limited.headers["Retry-After"].isdigit()
        app.state.settings.rate_refresh = 1
        response = await browser.post(
            "auth/web/refresh", headers=protected(signed_in.json()["csrf_token"])
        )
        assert response.status_code == 200
        response = await mobile.post(
            "auth/refresh", json={"refresh_token": mobile_pair["refresh_token"]}
        )
        assert response.status_code == 429
        assert initial["user"]["id"] != signed_in.json()["user"]["id"]


async def test_csrf_and_logout_work_without_redis_and_failures_keep_cookies(api):
    _, app = api
    async with browser_client(api) as browser:
        initial = (await web_login(browser)).json()
        original = app.state.limiter
        disconnected = Redis.from_url("redis://127.0.0.1:1", socket_connect_timeout=0.1)
        app.state.limiter = RateLimiter(disconnected, 60)
        try:
            before = cookies_header(browser)
            csrf = await browser.get("auth/web/csrf")
            assert csrf.status_code == 200 and not csrf.headers.get_list("set-cookie")
            for path in ("auth/web/refresh", "auth/web/yandex"):
                response = await browser.post(
                    path,
                    headers=protected(initial["csrf_token"]),
                    **({"json": {"access_token": "reader"}} if path.endswith("yandex") else {}),
                )
                assert response.status_code == 503
                assert response.json()["code"] == "RATE_LIMITER_UNAVAILABLE"
                assert_unchanged(response, browser, before)
            response = await browser.post(
                "auth/web/logout", headers=protected(initial["csrf_token"])
            )
            assert response.status_code == 204
            assert (
                await browser.post("auth/web/logout", headers={"Origin": ORIGIN})
            ).status_code == 204
        finally:
            app.state.limiter = original
            await disconnected.aclose()


async def test_cookie_mutations_check_csrf_before_idempotent_replay_and_keep_bearer_support(
    world, api
):
    mobile, _ = api
    async with browser_client(api) as browser:
        session = (await web_login(browser, "reader")).json()
        key = str(uuid4())
        body = {
            "type": "book_brought",
            "point_id": world["point"]["id"],
            "book_id": world["books"][0]["id"],
        }
        headers = {**protected(session["csrf_token"]), "Idempotency-Key": key}
        first = await browser.post("reports", json=body, headers=headers)
        assert first.status_code == 201
        assert (await browser.post("reports", json=body, headers=headers)).json() == first.json()
        response = await browser.post(
            "reports", json=body, headers={"Origin": ORIGIN, "Idempotency-Key": key}
        )
        assert response.status_code == 403 and response.json()["code"] == "CSRF_FAILED"
        response = await browser.post(
            "reports",
            json=body,
            headers={
                **headers,
                "Origin": "https://other.test",
            },
        )
        assert response.status_code == 403 and response.json()["code"] == "ORIGIN_NOT_ALLOWED"
        # The valid mobile credential determines identity even with a web cookie and foreign Origin.
        bearer, pair = await login(mobile, "bearer-reader")
        response = await browser.post(
            "reports",
            json=body,
            headers={
                **bearer,
                "Origin": "https://other.test",
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert response.status_code == 201 and response.json()["submitted_by"] == pair["user"]["id"]
        image = await upload(browser, protected(session["csrf_token"]), "shelf_photo")
        assert (await browser.get(f"images/{image['id']}")).status_code == 200
        assert (await mobile.get(f"images/{image['id']}")).status_code == 404
        async with browser_client(api) as other:
            await web_login(other, "other-reader")
            assert (await other.get(f"images/{image['id']}")).status_code == 404
        admin = (await web_login(browser, "administrator")).json()
        assert admin["user"]["role"] == "admin"
        assert (await browser.get("admin/reports")).status_code == 200
        assert (await browser.post("admin/points", json=world["point_body"])).status_code == 403
        response = await browser.post(
            "admin/points", json=world["point_body"], headers=protected(admin["csrf_token"])
        )
        assert response.status_code == 201
        browser.cookies.delete(ACCESS)
        assert (
            await browser.post(
                "reports",
                json=body,
                headers={
                    **protected(admin["csrf_token"]),
                    "Idempotency-Key": str(uuid4()),
                },
            )
        ).status_code == 401


async def test_logout_during_provider_request_does_not_resurrect_a_session(api):
    _, app = api
    async with browser_client(api) as browser:
        session = (await web_login(browser)).json()
        started, finish = asyncio.Event(), asyncio.Event()
        original = app.state.yandex.http

        async def delayed(request):
            started.set()
            await finish.wait()
            return httpx.Response(200, json={"id": "late-reader", "client_id": "test-mobile"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(delayed)) as provider:
            app.state.yandex.http = provider
            attempt = asyncio.create_task(
                browser.post(
                    "auth/web/yandex",
                    headers=protected(session["csrf_token"]),
                    json={"access_token": "new-token"},
                )
            )
            try:
                await asyncio.wait_for(started.wait(), 5)
                response = await browser.post(
                    "auth/web/logout", headers=protected(session["csrf_token"])
                )
                assert response.status_code == 204
            finally:
                finish.set()
                app.state.yandex.http = original
            result = await attempt
            assert result.status_code == 403 and not result.headers.get_list("set-cookie")
        assert (await browser.get("me")).status_code == 401
        async with app.state.sessions() as db:
            assert (
                await db.scalar(
                    select(func.count()).select_from(Session).where(Session.revoked_at.is_(None))
                )
                == 0
            )


async def test_concurrent_anonymous_login_consumes_context_once(api):
    async with browser_client(api) as browser:
        csrf = (await browser.get("auth/web/csrf")).json()["csrf_token"]
        headers = {**protected(csrf), "Cookie": cookies_header(browser)}
        responses = await asyncio.gather(
            *(
                browser.post("auth/web/yandex", headers=headers, json={"access_token": "reader"})
                for _ in range(2)
            )
        )
        assert sorted(response.status_code for response in responses) == [200, 403]
        assert not next(
            response for response in responses if response.status_code == 403
        ).headers.get_list("set-cookie")
