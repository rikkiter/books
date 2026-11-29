"""Browser sessions, anonymous login contexts and session-bound CSRF protection."""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessError
from app.infrastructure.rate_limit import RateLimiter
from app.infrastructure.yandex import YandexClient
from app.models.auth import Session, User, WebLoginContext, WebOAuthAttempt
from app.models.base import now
from app.repository.auth import AuthRepository
from app.schemas.auth import TokenPair, WebCsrfResponse, WebOAuthStart, WebSession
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


@dataclass
class OAuthStartResult:
    body: WebOAuthStart
    login_cookie: str | None = field(default=None, repr=False)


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
            return await self.establish_session(context, provider_id, name)

    async def establish_session(
        self, context: Session | WebLoginContext, provider_id: str, name: str
    ) -> WebAuthResult:
        # Called inside the service's transaction, shared by SDK and PKCE login.
        if isinstance(context, Session):
            context.revoked_at = now()
        else:
            context.used_at = now()
        user = await self.repo.find_or_create(provider_id, name)
        session = Session(user_id=user.id, transport="web")
        await self.repo.add(session)
        return self.response(session, await self.auth.pair(session, user))

    async def oauth_start(
        self, cookies: BrowserCookies, csrf: str | None, origin: str | None, ip: str
    ) -> OAuthStartResult:
        self.security.origin(origin)
        self.security.require_configured()
        client_id = self.settings.yandex_web_client_id
        if not client_id or client_id not in self.settings.yandex_client_ids:
            raise BusinessError(
                "IDENTITY_PROVIDER_UNAVAILABLE", "Резервный вход через Яндекс не настроен.", 503
            )
        async with self.db.begin():
            context = await self.login_context(cookies)
            self.security.verify(csrf, self.binding(context))
        await self.limiter.check("yandex", ip, self.settings.rate_yandex)
        state, verifier = secrets.token_urlsafe(48), secrets.token_urlsafe(64)
        async with self.db.begin():
            context = await self.login_context(cookies, lock=True)
            self.security.verify(csrf, self.binding(context))
            binding = self.binding(context)
            login_cookie = None
            if isinstance(context, WebLoginContext):
                # Give the user a full ten minutes even if the form was open
                # before clicking. Renew the same HttpOnly context cookie.
                context.expires_at = now() + timedelta(seconds=LOGIN_TTL_SECONDS)
                login_cookie = cookies.login
            await self.repo.expire_oauth_attempts(binding)
            await self.repo.add(
                WebOAuthAttempt(
                    digest=digest(state),
                    binding=binding,
                    verifier=verifier,
                    client_id=client_id,
                    expires_at=now() + timedelta(seconds=LOGIN_TTL_SECONDS),
                )
            )
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        query = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": f"{self.settings.web_origin}/api/v1/auth/web/oauth/callback",
                "state": state,
                "code_challenge": challenge.rstrip(b"=").decode(),
                "code_challenge_method": "S256",
            }
        )
        return OAuthStartResult(
            WebOAuthStart(
                authorization_url=f"https://oauth.yandex.ru/authorize?{query}",
                attempt_id=digest(state),
                expires_in=LOGIN_TTL_SECONDS,
            ),
            login_cookie,
        )

    async def oauth_callback(
        self, cookies: BrowserCookies, state: str | None, code: str | None, error: str | None
    ) -> WebAuthResult:
        self.security.require_configured()
        invalid = BusinessError(
            "OAUTH_STATE_INVALID", "Попытка входа истекла или недействительна.", 400
        )
        if not state or not 32 <= len(state) <= 128:
            raise invalid
        # Consistent lock order: browser context, then OAuth attempt. Claim the
        # code once before external I/O; a failed exchange requires a fresh start.
        async with self.db.begin():
            context = await self.login_context(cookies, lock=True)
            attempt = await self.repo.oauth_attempt(digest(state))
            if attempt is None or attempt.used_at or attempt.binding != self.binding(context):
                raise invalid
            attempt.used_at = now()
            client_id, verifier = attempt.client_id, attempt.verifier
            attempt.verifier = ""  # Erase the verifier once claimed, even on provider failure.
        if error is not None:
            raise BusinessError("OAUTH_ACCESS_DENIED", "Вход через Яндекс отменён.", 400)
        if not code or len(code) > 8192:
            raise BusinessError(
                "INVALID_OAUTH_CODE", "Код входа отсутствует или недействителен.", 400
            )
        if client_id != self.settings.yandex_web_client_id:
            raise invalid
        provider_id, name = await self.auth.yandex.oauth_identity(code, verifier, client_id)
        async with self.db.begin():
            context = await self.login_context(cookies, lock=True)
            attempt = await self.repo.oauth_attempt(digest(state))
            # A fresh start, SDK login or logout during external I/O wins.
            if attempt is None or attempt.binding != self.binding(context):
                raise invalid
            return await self.establish_session(context, provider_id, name)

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
