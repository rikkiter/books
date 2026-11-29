from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import httpx
import yaml
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from sqlalchemy import text
from starlette.exceptions import HTTPException

from app.core.config import Settings
from app.core.errors import BusinessError
from app.core.http import (
    RequestPolicy,
    business_error,
    http_error,
    unexpected_error,
    validation_error,
)
from app.infrastructure.database import database
from app.infrastructure.rate_limit import RateLimiter
from app.infrastructure.storage import ImageStorage
from app.infrastructure.yandex import YandexClient
from app.router import auth, catalog, images, reports, web_auth
from app.service.pagination import CursorCodec


@lru_cache
def load_contract() -> dict:
    path = Path(__file__).resolve().parents[2] / "docs" / "openapi.yaml"
    return yaml.safe_load(path.read_text())


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or Settings()
        engine, sessions = database(config)
        redis = Redis.from_url(
            config.redis_url,
            socket_timeout=config.external_timeout_seconds,
            socket_connect_timeout=config.external_timeout_seconds,
        )
        storage = ImageStorage(config)
        async with httpx.AsyncClient(timeout=config.external_timeout_seconds) as http:
            app.state.settings = config
            app.state.engine = engine
            app.state.sessions = sessions
            app.state.limiter = RateLimiter(redis, config.rate_window_seconds)
            app.state.storage = storage
            app.state.yandex = YandexClient(http, config.yandex_client_ids)
            app.state.cursors = CursorCodec(config.cursor_secret.get_secret_value())
            try:
                yield
            finally:
                await redis.aclose()
                await storage.close()
                await engine.dispose()

    app = FastAPI(title="Листай", lifespan=lifespan)
    app.add_middleware(RequestPolicy)
    app.add_exception_handler(BusinessError, business_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, unexpected_error)
    for router in (auth.router, web_auth.router, catalog.router, images.router, reports.router):
        app.include_router(router, prefix="/api/v1")

    @app.get("/health", include_in_schema=False)
    async def health():
        async with app.state.sessions() as db:
            await db.execute(text("SELECT 1"))
        return {"status": "ok"}

    # Serve the reviewed contract rather than a lossy generated variant of it.
    app.openapi = load_contract
    return app


app = create_app()
