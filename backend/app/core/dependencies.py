from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request

from app.core.errors import BusinessError, require_admin
from app.models.auth import User
from app.service.auth import AuthService
from app.service.catalog import CatalogService
from app.service.images import ImagesService
from app.service.reports import ReportsService
from app.service.web_auth import WebAuthService


@dataclass
class Context:
    auth: AuthService
    catalog: CatalogService
    images: ImagesService
    reports: ReportsService
    web: WebAuthService


async def context(request: Request) -> AsyncIterator[Context]:
    state = request.app.state
    async with state.sessions() as db:
        yield Context(
            AuthService(db, state.settings, state.yandex),
            CatalogService(db, state.cursors),
            ImagesService(db, state.storage),
            ReportsService(db, state.settings, state.limiter, state.cursors),
            WebAuthService(db, state.settings, state.yandex, state.limiter),
        )


Ctx = Annotated[Context, Depends(context)]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(min_length=1, max_length=2048)]


async def optional_user(request: Request, ctx: Ctx) -> User | None:
    header = request.headers.get("Authorization")
    if header is None:
        token = request.cookies.get("__Host-listai_access")
        if not token:
            return None
        return await ctx.web.authenticate(
            token,
            request.headers.get("x-csrf-token"),
            request.headers.get("origin"),
            request.method in {"POST", "PUT", "PATCH", "DELETE"},
        )
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 8192:
        raise BusinessError("UNAUTHENTICATED", "Некорректный Bearer-токен.", 401)
    return await ctx.auth.authenticate(token)


async def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise BusinessError("UNAUTHENTICATED", "Требуется вход.", 401)
    return user


async def admin(user: Annotated[User, Depends(current_user)]) -> User:
    require_admin(user)
    return user


CurrentUser = Annotated[User, Depends(current_user)]
OptionalUser = Annotated[User | None, Depends(optional_user)]
Admin = Annotated[User, Depends(admin)]
