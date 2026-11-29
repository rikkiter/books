from fastapi import APIRouter, Request, Response

from app.core.dependencies import Ctx
from app.schemas.auth import TokenPair, WebCsrfResponse, WebSession, YandexLoginRequest
from app.service.web_auth import LOGIN_TTL_SECONDS, BrowserCookies

router = APIRouter()
ACCESS = "__Host-listai_access"
REFRESH = "__Secure-listai_refresh"
LOGIN = "__Host-listai_login"
REFRESH_PATH = "/api/v1/auth/web"


def browser_cookies(request: Request) -> BrowserCookies:
    return BrowserCookies(
        access=request.cookies.get(ACCESS),
        refresh=request.cookies.get(REFRESH),
        login=request.cookies.get(LOGIN),
    )


def set_cookie(response: Response, name: str, value: str, path: str, ttl: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=ttl,
        path=path,
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear(response: Response, name: str, path: str = "/") -> None:
    response.delete_cookie(name, path=path, secure=True, httponly=True, samesite="lax")


def set_session_cookies(response: Response, pair: TokenPair) -> None:
    set_cookie(response, ACCESS, pair.access_token, "/", pair.expires_in)
    set_cookie(response, REFRESH, pair.refresh_token, REFRESH_PATH, pair.refresh_expires_in)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/auth/web/csrf", response_model=WebCsrfResponse, operation_id="getWebCsrfToken")
async def csrf(request: Request, response: Response, ctx: Ctx) -> WebCsrfResponse:
    result = await ctx.web.csrf(
        browser_cookies(request),
        request.headers.get("origin"),
        request.headers.get("sec-fetch-site"),
    )
    if result.login_cookie is not None:
        set_cookie(response, LOGIN, result.login_cookie, "/", LOGIN_TTL_SECONDS)
    return result.body


@router.post("/auth/web/yandex", response_model=WebSession, operation_id="loginWebWithYandex")
async def login(
    body: YandexLoginRequest,
    request: Request,
    response: Response,
    ctx: Ctx,
) -> WebSession:
    result = await ctx.web.login(
        body.access_token,
        browser_cookies(request),
        request.headers.get("x-csrf-token"),
        request.headers.get("origin"),
        client_ip(request),
    )
    set_session_cookies(response, result.pair)
    clear(response, LOGIN)
    return result.body


@router.post("/auth/web/refresh", response_model=WebSession, operation_id="refreshWebSession")
async def refresh(request: Request, response: Response, ctx: Ctx) -> WebSession:
    result = await ctx.web.refresh(
        browser_cookies(request),
        request.headers.get("x-csrf-token"),
        request.headers.get("origin"),
        client_ip(request),
    )
    set_session_cookies(response, result.pair)
    return result.body


@router.post("/auth/web/logout", status_code=204, operation_id="logoutWebSession")
async def logout(request: Request, ctx: Ctx) -> Response:
    await ctx.web.logout(
        browser_cookies(request),
        request.headers.get("x-csrf-token"),
        request.headers.get("origin"),
    )
    response = Response(status_code=204)
    for name, path in ((ACCESS, "/"), (REFRESH, REFRESH_PATH), (LOGIN, "/")):
        clear(response, name, path)
    return response
