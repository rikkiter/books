import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from http.cookies import SimpleCookie

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.models.auth import AccessToken, Session
from app.models.base import now
from tests.integration.conftest import login

pytestmark = [pytest.mark.anyio, pytest.mark.integration]
ORIGIN = "https://test"
ACCESS = "__Host-listai_access"
REFRESH = "__Secure-listai_refresh"
LOGIN = "__Host-listai_login"
REFRESH_PATH = "/api/v1/auth/web"


@asynccontextmanager
async def browser_client(api):
    mobile, app = api
    app.state.settings.web_origin = ORIGIN
    app.state.settings.csrf_secret = SecretStr(
        "isolated-web-test-secret-with-at-least-32-characters"
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=f"{ORIGIN}/api/v1/",
        event_hooks=mobile.event_hooks,
    ) as browser:
        yield browser


@pytest.fixture
async def web(api):
    async with browser_client(api) as browser:
        yield browser, api[1]


def protected(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


async def web_login(browser, name="web-reader"):
    csrf = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    response = await browser.post(
        "auth/web/yandex", json={"access_token": name}, headers=protected(csrf)
    )
    assert response.status_code == 200, response.text
    return response


def cookies_header(browser) -> str:
    return "; ".join(f"{cookie.name}={cookie.value}" for cookie in browser.cookies.jar)


def assert_cookie(response, name, path, max_age):
    headers = response.headers.get_list("set-cookie")
    matching = [header for header in headers if header.startswith(f"{name}=")]
    assert len(matching) == 1
    cookie = SimpleCookie()
    cookie.load(matching[0])
    value = cookie[name]
    assert value["path"] == path
    assert value["secure"] and value["httponly"]
    assert value["samesite"].lower() == "lax"
    assert not value["domain"]
    assert value["max-age"] == str(max_age)


def assert_unchanged(response, browser, before):
    assert not response.headers.get_list("set-cookie")
    assert cookies_header(browser) == before
    assert response.headers["cache-control"] == "no-store"


async def test_anonymous_csrf_and_web_login_cookie_contract(web, api):
    browser, app = web
    response = await browser.get("auth/web/csrf")
    assert response.status_code == 200 and response.json()["expires_in"] == 600
    assert set(response.json()) == {"csrf_token", "expires_in"}
    assert_cookie(response, LOGIN, "/", 600)
    context_cookie = browser.cookies.get(LOGIN)
    again = await browser.get("auth/web/csrf")
    assert again.status_code == 200
    assert browser.cookies.get(LOGIN) == context_cookie
    assert not again.headers.get_list("set-cookie")
    mobile_headers, pair = await login(api[0], "shared-user")
    response = await browser.post(
        "auth/web/yandex",
        json={"access_token": "shared-user"},
        headers=protected(response.json()["csrf_token"]),
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "user",
        "csrf_token",
        "csrf_expires_in",
        "expires_in",
        "refresh_expires_in",
    }
    assert body["user"] == pair["user"]
    assert len(response.headers.get_list("set-cookie")) == 3
    assert_cookie(response, ACCESS, "/", body["expires_in"])
    assert_cookie(response, REFRESH, REFRESH_PATH, body["refresh_expires_in"])
    assert_cookie(response, LOGIN, "/", 0)
    assert browser.cookies.get(LOGIN) is None
    assert (await browser.get("me")).json() == pair["user"]
    assert (await api[0].get("me", headers=mobile_headers)).status_code == 200
    for name in (ACCESS, REFRESH):
        assert browser.cookies.get(name) not in response.text
    async with app.state.sessions() as db:
        assert set(await db.scalars(select(Session.transport))) == {"mobile", "web"}


@pytest.mark.parametrize(
    "origin",
    [None, "null", "https://foreign.test", "https://test.evil", "http://test", "https://test:444"],
)
async def test_origin_and_login_csrf_fail_without_setting_cookies(web, origin):
    browser, _ = web
    csrf = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    before = cookies_header(browser)
    headers = {"X-CSRF-Token": csrf}
    if origin is not None:
        headers["Origin"] = origin
    response = await browser.post(
        "auth/web/yandex", json={"access_token": "reader"}, headers=headers
    )
    assert response.status_code == 403 and response.json()["code"] == "ORIGIN_NOT_ALLOWED"
    assert_unchanged(response, browser, before)


async def test_csrf_source_foreign_context_forgery_and_bearer_bypass(web, api):
    browser, _ = web
    for headers in (
        {"Origin": "https://foreign.test"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        response = await browser.get("auth/web/csrf", headers=headers)
        assert response.status_code == 403 and not response.headers.get_list("set-cookie")
    csrf = (await browser.get("auth/web/csrf")).json()["csrf_token"]
    async with browser_client(api) as other:
        foreign = (await other.get("auth/web/csrf")).json()["csrf_token"]
    mobile_headers, _ = await login(api[0])
    before = cookies_header(browser)
    for candidate in (None, "forged" * 10, foreign, csrf + "x", "é" * 50):
        headers = {"Origin": ORIGIN, **mobile_headers}
        if candidate is not None:
            headers["X-CSRF-Token"] = candidate
        if candidate and not candidate.isascii():
            # Header bytes can be malformed even when ordinary clients emit ASCII.
            headers = [(key.encode(), value.encode()) for key, value in headers.items()]
        response = await browser.post(
            "auth/web/yandex", json={"access_token": "reader"}, headers=headers
        )
        assert response.status_code == 403 and response.json()["code"] == "CSRF_FAILED"
        assert_unchanged(response, browser, before)


async def test_refresh_with_expired_access_preserves_existing_csrf_and_cookies_on_race(web):
    browser, app = web
    initial = (await web_login(browser)).json()
    old_cookies = cookies_header(browser)
    async with app.state.sessions() as db, db.begin():
        for access in await db.scalars(select(AccessToken)):
            access.expires_at = now() - timedelta(seconds=1)
    browser.cookies.delete(ACCESS)
    csrf = await browser.get("auth/web/csrf")
    assert csrf.status_code == 200 and not csrf.headers.get_list("set-cookie")
    response = await browser.post("auth/web/refresh", headers=protected(csrf.json()["csrf_token"]))
    assert response.status_code == 200
    assert len(response.headers.get_list("set-cookie")) == 2
    assert_cookie(response, ACCESS, "/", response.json()["expires_in"])
    assert_cookie(response, REFRESH, REFRESH_PATH, response.json()["refresh_expires_in"])
    assert (await browser.get("me")).status_code == 200
    # Old CSRF remains bound to the same session after rotating refresh.
    again = await browser.post("auth/web/refresh", headers=protected(initial["csrf_token"]))
    assert again.status_code == 200
    before = cookies_header(browser)
    stale = await browser.post(
        "auth/web/refresh",
        headers={
            **protected(initial["csrf_token"]),
            "Cookie": old_cookies,
        },
    )
    assert stale.status_code == 401
    assert_unchanged(stale, browser, before)
    assert (await browser.get("me")).status_code == 200


async def test_concurrent_refresh_has_one_winner_and_loser_does_not_clear_cookies(web):
    browser, _ = web
    initial = (await web_login(browser)).json()
    headers = {**protected(initial["csrf_token"]), "Cookie": cookies_header(browser)}
    responses = await asyncio.gather(
        *(browser.post("auth/web/refresh", headers=headers) for _ in range(2))
    )
    assert sorted(response.status_code for response in responses) == [200, 401]
    assert not next(
        response for response in responses if response.status_code == 401
    ).headers.get_list("set-cookie")
    assert (await browser.get("me")).status_code == 200


async def test_logout_used_refresh_expired_access_and_other_devices(web, api):
    browser, app = web
    initial = (await web_login(browser, "same-reader")).json()
    original = cookies_header(browser)
    _, mobile_pair = await login(api[0], "same-reader")
    async with browser_client(api) as other:
        await web_login(other, "same-reader")
        await browser.post("auth/web/refresh", headers=protected(initial["csrf_token"]))
        async with app.state.sessions() as db, db.begin():
            for access in await db.scalars(select(AccessToken)):
                access.expires_at = now() - timedelta(seconds=1)
        browser.cookies.delete(ACCESS)
        before = cookies_header(browser)
        denied = await browser.post("auth/web/logout", headers={"Origin": ORIGIN})
        assert denied.status_code == 403
        assert_unchanged(denied, browser, before)
        response = await browser.post(
            "auth/web/logout",
            headers={
                **protected(initial["csrf_token"]),
                "Cookie": original,
            },
        )
        assert response.status_code == 204
        for name, path in ((ACCESS, "/"), (REFRESH, REFRESH_PATH), (LOGIN, "/")):
            assert_cookie(response, name, path, 0)
        assert (await browser.get("me")).status_code == 401
        assert (
            await browser.post("auth/web/logout", headers={"Origin": ORIGIN})
        ).status_code == 204
        # These devices keep their own sessions; only their access tokens were expired above.
        assert (
            await other.post(
                "auth/web/refresh",
                headers=protected((await other.get("auth/web/csrf")).json()["csrf_token"]),
            )
        ).status_code == 200
        assert (
            await api[0].post("auth/refresh", json={"refresh_token": mobile_pair["refresh_token"]})
        ).status_code == 200


async def test_bearer_precedence_and_mobile_endpoints_do_not_change_cookie_auth(web, api):
    browser, _ = web
    initial = await web_login(browser, "cookie-user")
    mobile_headers, pair = await login(api[0], "mobile-user")
    assert (await browser.get("me", headers=mobile_headers)).json()["id"] == pair["user"]["id"]
    for authorization in ("Bearer invalid", "Basic invalid", ""):
        response = await browser.get("me", headers={"Authorization": authorization})
        assert response.status_code == 401
    response = await browser.post("auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert response.status_code == 200 and not response.headers.get_list("set-cookie")
    response = await browser.post(
        "auth/logout", json={"refresh_token": response.json()["refresh_token"]}
    )
    assert response.status_code == 204 and not response.headers.get_list("set-cookie")
    assert (await browser.get("me")).json() == initial.json()["user"]


async def test_relogin_revokes_only_browser_session_and_login_errors_keep_cookies(web, api):
    browser, _ = web
    initial = (await web_login(browser, "reader")).json()
    old_access = browser.cookies.get(ACCESS)
    async with browser_client(api) as other:
        await web_login(other, "reader")
        before = cookies_header(browser)
        response = await browser.post(
            "auth/web/yandex",
            json={"access_token": "invalid"},
            headers=protected(initial["csrf_token"]),
        )
        assert response.status_code == 400
        assert_unchanged(response, browser, before)
        response = await browser.post(
            "auth/web/yandex",
            json={"access_token": "another-user"},
            headers=protected(initial["csrf_token"]),
        )
        assert response.status_code == 200
        assert (
            await browser.get("me", headers={"Cookie": f"{ACCESS}={old_access}"})
        ).status_code == 401
        assert (await other.get("me")).status_code == 200
