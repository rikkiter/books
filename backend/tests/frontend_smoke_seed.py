"""Test-only browser credentials, strictly limited to the ephemeral smoke database.

Consumed in memory by Playwright. Never run against a development/production database.
"""

import asyncio
import base64
import io
import json

from PIL import Image
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.infrastructure.database import database
from app.models.auth import User
from app.service.auth import AuthService


class IsolatedYandex:
    async def identity(self, token: str) -> tuple[str, str]:
        return "frontend-smoke-administrator", "Проверка frontend"


async def main() -> None:
    settings = Settings()
    if make_url(settings.database_url).database != "listai_smoke":
        raise RuntimeError("This fixture only runs against listai_smoke")
    engine, sessions = database(settings)
    try:
        async with sessions() as db:
            pair = await AuthService(db, settings, IsolatedYandex()).login("test-only", "web")
            async with db.begin():
                user = await db.scalar(select(User).where(User.id == pair.user.id))
                user.role = "admin"
            buffer = io.BytesIO()
            Image.new("RGB", (24, 32), "#c5d3b9").save(buffer, "PNG")
            print(
                json.dumps(
                    {
                        "access": pair.access_token,
                        "refresh": pair.refresh_token,
                        "image": base64.b64encode(buffer.getvalue()).decode(),
                    }
                )
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
