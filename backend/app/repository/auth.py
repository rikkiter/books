from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import (
    AccessToken,
    RefreshToken,
    Session,
    User,
    WebLoginContext,
    WebOAuthAttempt,
)
from app.models.base import Base, now


class AuthRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def find_or_create(self, provider_id: str, name: str) -> User:
        await self.db.execute(
            insert(User)
            .values(
                provider="yandex",
                provider_user_id=provider_id,
                display_name=name,
                role="user",
            )
            .on_conflict_do_nothing(index_elements=["provider", "provider_user_id"])
        )
        return await self.db.scalar(
            select(User).where(
                User.provider == "yandex",
                User.provider_user_id == provider_id,
            )
        )

    async def access_user(self, digest: str, transport: str = "mobile") -> User | None:
        return await self.db.scalar(
            select(User)
            .join(Session)
            .join(AccessToken)
            .where(
                AccessToken.digest == digest,
                AccessToken.expires_at > now(),
                Session.revoked_at.is_(None),
                Session.transport == transport,
            )
        )

    async def web_session(
        self,
        access: str | None,
        refresh: str | None,
        allow_used: bool = False,
        lock: bool = False,
    ) -> Session | None:
        if access:
            query = (
                select(Session)
                .join(AccessToken)
                .where(
                    AccessToken.digest == access,
                    AccessToken.expires_at > now(),
                    Session.revoked_at.is_(None),
                    Session.transport == "web",
                )
                .execution_options(populate_existing=True)
            )
            session = await self.db.scalar(query.with_for_update(of=Session) if lock else query)
            if session:
                return session
        if refresh:
            query = (
                select(Session)
                .join(RefreshToken)
                .where(
                    RefreshToken.digest == refresh,
                    Session.revoked_at.is_(None),
                    Session.transport == "web",
                    RefreshToken.expires_at > now(),
                )
                .execution_options(populate_existing=True)
            )
            if not allow_used:
                query = query.where(RefreshToken.used_at.is_(None))
            return await self.db.scalar(query.with_for_update(of=Session) if lock else query)
        return None

    async def refresh(self, digest: str) -> tuple[RefreshToken, Session] | None:
        token = await self.db.get(RefreshToken, digest)
        if token is None:
            return None
        session = await self.db.scalar(
            select(Session)
            .where(
                Session.id == token.session_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        # Refresh again after waiting for the session lock: a concurrent rotation may have used it.
        await self.db.refresh(token)
        return token, session

    async def session(self, id: UUID, lock: bool = False) -> Session | None:
        query = select(Session).where(Session.id == id).execution_options(populate_existing=True)
        return await self.db.scalar(query.with_for_update() if lock else query)

    async def login_context(self, digest: str, lock: bool = False) -> WebLoginContext | None:
        query = (
            select(WebLoginContext)
            .where(
                WebLoginContext.digest == digest,
                WebLoginContext.expires_at > now(),
                WebLoginContext.used_at.is_(None),
            )
            .execution_options(populate_existing=True)
        )
        return await self.db.scalar(query.with_for_update() if lock else query)

    async def add(self, *records: Base) -> None:
        self.db.add_all(records)
        await self.db.flush()

    async def oauth_attempt(self, digest: str) -> WebOAuthAttempt | None:
        return await self.db.scalar(
            select(WebOAuthAttempt)
            .where(WebOAuthAttempt.digest == digest, WebOAuthAttempt.expires_at > now())
            .execution_options(populate_existing=True)
            .with_for_update()
        )

    async def expire_oauth_attempts(self, binding: str) -> None:
        await self.db.execute(
            update(WebOAuthAttempt)
            .where(WebOAuthAttempt.binding == binding, WebOAuthAttempt.expires_at > now())
            .values(expires_at=now())
        )

    async def user(self, user_id: UUID) -> User:
        return await self.db.get(User, user_id)
