import hashlib
import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessError
from app.infrastructure.yandex import YandexClient
from app.models.auth import AccessToken, RefreshToken, Session, User
from app.models.base import now
from app.repository.auth import AuthRepository
from app.schemas.auth import TokenPair, UserView


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings, yandex: YandexClient) -> None:
        self.db = db
        self.settings = settings
        self.yandex = yandex
        self.repo = AuthRepository(db)

    async def pair(self, session: Session, user: User) -> TokenPair:
        access, refresh = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
        await self.repo.add(
            AccessToken(
                digest=digest(access),
                session_id=session.id,
                expires_at=now() + timedelta(seconds=self.settings.access_ttl_seconds),
            ),
            RefreshToken(
                digest=digest(refresh),
                session_id=session.id,
                expires_at=now() + timedelta(seconds=self.settings.refresh_ttl_seconds),
            ),
        )
        return TokenPair(
            access_token=access,
            refresh_token=refresh,
            token_type="Bearer",
            expires_in=self.settings.access_ttl_seconds,
            refresh_expires_in=self.settings.refresh_ttl_seconds,
            user=UserView.model_validate(user),
        )

    async def login(
        self, token: str, transport: str = "mobile", previous_session: UUID | None = None
    ) -> TokenPair:
        provider_id, name = await self.yandex.identity(token)
        async with self.db.begin():
            user = await self.repo.find_or_create(provider_id, name)
            if previous_session:
                previous = await self.repo.session(previous_session, lock=True)
                if previous and previous.transport == "web":
                    previous.revoked_at = previous.revoked_at or now()
            session = Session(user_id=user.id, transport=transport)
            await self.repo.add(session)
            return await self.pair(session, user)

    async def authenticate(self, token: str, transport: str = "mobile") -> User:
        async with self.db.begin():
            user = await self.repo.access_user(digest(token), transport)
            if user is None:
                raise BusinessError("UNAUTHENTICATED", "Нет действующей сессии.", 401)
            return user

    async def refresh(self, token: str, transport: str = "mobile") -> TokenPair:
        async with self.db.begin():
            result = await self.repo.refresh(digest(token))
            if result is None:
                raise self.invalid_refresh()
            old, session = result
            if (
                old.used_at
                or old.expires_at <= now()
                or session.revoked_at
                or session.transport != transport
            ):
                raise self.invalid_refresh()
            old.used_at = now()
            user = await self.repo.user(session.user_id)
            return await self.pair(session, user)

    async def logout(self, token: str, transport: str = "mobile") -> None:
        async with self.db.begin():
            result = await self.repo.refresh(digest(token))
            if result and result[1].transport == transport:
                _, session = result
                session.revoked_at = session.revoked_at or now()

    @staticmethod
    def invalid_refresh() -> BusinessError:
        return BusinessError("INVALID_REFRESH_TOKEN", "Refresh token недействителен.", 401)
