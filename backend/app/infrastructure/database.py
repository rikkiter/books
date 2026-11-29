from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


def database(settings: Settings) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    # SQL exceptions must not disclose the short-lived PKCE verifier or other parameters.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)
