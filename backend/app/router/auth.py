from fastapi import APIRouter, Request, Response

from app.core.dependencies import Ctx, CurrentUser
from app.schemas.auth import RefreshTokenRequest, TokenPair, UserView, YandexLoginRequest

router = APIRouter()


@router.post("/auth/yandex", response_model=TokenPair, operation_id="loginWithYandex")
async def login(body: YandexLoginRequest, request: Request, ctx: Ctx):
    await request.app.state.limiter.check(
        "yandex",
        request.client.host if request.client else "unknown",
        request.app.state.settings.rate_yandex,
    )
    return await ctx.auth.login(body.access_token)


@router.post("/auth/refresh", response_model=TokenPair, operation_id="refreshSession")
async def refresh(body: RefreshTokenRequest, request: Request, ctx: Ctx):
    await request.app.state.limiter.check(
        "refresh",
        request.client.host if request.client else "unknown",
        request.app.state.settings.rate_refresh,
    )
    return await ctx.auth.refresh(body.refresh_token)


@router.post("/auth/logout", status_code=204, operation_id="logoutSession")
async def logout(body: RefreshTokenRequest, ctx: Ctx):
    await ctx.auth.logout(body.refresh_token)
    return Response(status_code=204)


@router.get("/me", response_model=UserView, operation_id="getCurrentUser")
async def me(user: CurrentUser):
    return UserView.model_validate(user)
