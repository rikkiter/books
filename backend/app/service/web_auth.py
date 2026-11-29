"""Browser sessions, anonymous login contexts and session-bound CSRF protection."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessError
from app.infrastructure.rate_limit import RateLimiter
from app.infrastructure.yandex import YandexClient
from app.models.auth import Session, User, WebLoginContext
from app.models.base import now
from app.repository.auth import AuthRepository
from app.schemas.auth import TokenPair, WebCsrfResponse, WebSession
from app.service.auth import AuthService, digest

LOGIN_TTL_SECONDS = 600


def csrf_failed() -> BusinessError:
    return BusinessError("CSRF_FAILED", "Не удалось проверить CSRF-токен.", 403)


class WebSecurity:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def require_configured(self) -> None:
        if len(self.settings.csrf_secret.get_secret_value()) < 32:
            raise BusinessError("INTERNAL_ERROR", "Веб-авторизация не настроена.", 500)

    def origin(
        self,
        origin: str | None,
        fetch_site: str | None = None,
        optional: bool = False,
    ) -> None:
        if (
            origin != self.settings.web_origin
            and not (optional and origin is None)
            or fetch_site is not None
            and fetch_site.lower() == "cross-site"
        ):
            raise BusinessError("ORIGIN_NOT_ALLOWED", "Недопустимый источник запроса.", 403)

    def signature(self, value: str) -> str:
        self.require_configured()
        secret = self.settings.csrf_secret.get_secret_value()
        return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()

    def issue(self, context: str, ttl: int | None = None) -> str:
        lifetime = self.settings.csrf_ttl_seconds if ttl is None else ttl
        value = f"{int(now().timestamp()) + lifetime}.{secrets.token_hex(16)}"
        return f"{value}.{self.signature(context + ':' + value)}"

    def valid(self, token: str | None, context: str) -> bool:
        if not token or not 32 <= len(token) <= 2048:
            return False
        try:
            expiry, nonce, signature = token.split(".")
            return (
                int(expiry) > now().timestamp()
                and len(nonce) == 32
                and hmac.compare_digest(signature, self.signature(f"{context}:{expiry}.{nonce}"))
            )
        except (ValueError, TypeError):
            return False

    def verify(self, token: str | None, context: str) -> None:
        if not self.valid(token, context):
            raise csrf_failed()


@dataclass(frozen=True)
class BrowserCookies:
    access: str | None = field(default=None, repr=False)
    refresh: str | None = field(default=None, repr=False)
    login: str | None = field(default=None, repr=False)


@dataclass
class CsrfResult:
    body: WebCsrfResponse
    login_cookie: str | None = field(default=None, repr=False)


@dataclass
class WebAuthResult:
    body: WebSession
    pair: TokenPair = field(repr=False)


class WebAuthService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        yandex: YandexClient,
        limiter: RateLimiter,
    ) -> None:
        self.db = db
        self.settings = settings
        self.repo = AuthRepository(db)
        self.auth = AuthService(db, settings, yandex)
        self.security = WebSecurity(settings)
        self.limiter = limiter

    @staticmethod
    def cookie_digest(value: str | None) -> str | None:
        return digest(value) if value and len(value) <= 8192 else None

    @staticmethod
    def binding(context: Session | WebLoginContext) -> str:
        if isinstance(context, Session):
            return f"session:{context.id}"
        return f"login:{context.digest}"

    async def session(
        self,
        cookies: BrowserCookies,
        *,
        allow_used: bool = False,
        lock: bool = False,
    ) -> Session | None:
        return await self.repo.web_session(
            self.cookie_digest(cookies.access),
            self.cookie_digest(cookies.refresh),
            allow_used,
            lock,
        )

    async def login_context(
        self,
        cookies: BrowserCookies,
        *,
        lock: bool = False,
    ) -> Session | WebLoginContext:
        session = await self.session(cookies, lock=lock)
        if session is not None:
            return session
        hashed = self.cookie_digest(cookies.login)
        context = await self.repo.login_context(hashed, lock=lock) if hashed else None
        if context is None:
            raise csrf_failed()
        return context

    async def csrf(
        self,
        cookies: BrowserCookies,
        origin: str | None,
        fetch_site: str | None,
    ) -> CsrfResult:
        self.security.origin(origin, fetch_site, optional=True)
        self.security.require_configured()
        async with self.db.begin():
            session = await self.session(cookies)
            login_cookie = None
            lifetime = self.settings.csrf_ttl_seconds
            if session:
                context = session
            else:
                hashed = self.cookie_digest(cookies.login)
                context = await self.repo.login_context(hashed) if hashed else None
                if context is None or (context.expires_at - now()).total_seconds() < 1:
                    login_cookie = secrets.token_urlsafe(48)
                    context = WebLoginContext(
                        digest=digest(login_cookie),
                        expires_at=now() + timedelta(seconds=LOGIN_TTL_SECONDS),
                    )
                    await self.repo.add(context)
                lifetime = min(
                    lifetime, int(context.expires_at.timestamp()) - int(now().timestamp())
                )
            token = self.security.issue(self.binding(context), lifetime)
            return CsrfResult(WebCsrfResponse(csrf_token=token, expires_in=lifetime), login_cookie)

    def response(self, session: Session, pair: TokenPair) -> WebAuthResult:
        return WebAuthResult(
            WebSession(
                user=pair.user,
                csrf_token=self.security.issue(self.binding(session)),
                csrf_expires_in=self.settings.csrf_ttl_seconds,
                expires_in=pair.expires_in,
                refresh_expires_in=pair.refresh_expires_in,
            ),
            pair,
        )

    async def login(
        self,
        token: str,
        cookies: BrowserCookies,
        csrf: str | None,
        origin: str | None,
        ip: str,
    ) -> WebAuthResult:
        self.security.origin(origin)
        self.security.require_configured()
        # Authenticate the browser before contacting Redis or the identity provider.
        async with self.db.begin():
            context = await self.login_context(cookies)
            self.security.verify(csrf, self.binding(context))
        await self.limiter.check("yandex", ip, self.settings.rate_yandex)
        provider_id, name = await self.auth.yandex.identity(token)
        async with self.db.begin():
            # Recheck under a lock after external I/O. A concurrent login/logout may
            # have consumed the anonymous context or revoked the previous session.
            context = await self.login_context(cookies, lock=True)
            self.security.verify(csrf, self.binding(context))
            if isinstance(context, Session):
                context.revoked_at = now()
            else:
                context.used_at = now()
            user = await self.repo.find_or_create(provider_id, name)
            session = Session(user_id=user.id, transport="web")
            await self.repo.add(session)
            return self.response(session, await self.auth.pair(session, user))

    async def authenticate(
        self,
        access: str,
        csrf: str | None,
        origin: str | None,
        mutating: bool,
    ) -> User:
        async with self.db.begin():
            session = await self.repo.web_session(self.cookie_digest(access), None)
            if session is None:
                raise BusinessError("UNAUTHENTICATED", "Нет действующей сессии.", 401)
            if mutating:
                self.security.origin(origin)
                self.security.verify(csrf, self.binding(session))
            return await self.repo.user(session.user_id)

    async def refresh(
        self,
        cookies: BrowserCookies,
        csrf: str | None,
        origin: str | None,
        ip: str,
    ) -> WebAuthResult:
        self.security.origin(origin)
        self.security.require_configured()
        async with self.db.begin():
            hashed = self.cookie_digest(cookies.refresh)
            record = await self.repo.refresh(hashed) if hashed else None
            if record is None:
                raise self.auth.invalid_refresh()
            old, session = record
            if session.transport != "web" or session.revoked_at:
                raise self.auth.invalid_refresh()
            # Bind to the actual refresh's session, never to a different access-cookie.
            self.security.verify(csrf, self.binding(session))
            if old.used_at or old.expires_at <= now():
                raise self.auth.invalid_refresh()
            await self.limiter.check("refresh", ip, self.settings.rate_refresh)
            old.used_at = now()
            user = await self.repo.user(session.user_id)
            return self.response(session, await self.auth.pair(session, user))

    async def logout(
        self,
        cookies: BrowserCookies,
        csrf: str | None,
        origin: str | None,
    ) -> None:
        self.security.origin(origin)
        async with self.db.begin():
            session = await self.session(cookies, allow_used=True, lock=True)
            if session is not None:
                self.security.verify(csrf, self.binding(session))
                session.revoked_at = now()
