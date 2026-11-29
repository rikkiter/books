import argparse
import asyncio

from sqlalchemy import select

from app.core.config import Settings
from app.infrastructure.database import database
from app.models.auth import User


async def grant_admin(provider_id: str) -> None:
    engine, sessions = database(Settings())
    try:
        async with sessions() as db, db.begin():
            user = await db.scalar(
                select(User)
                .where(
                    User.provider == "yandex",
                    User.provider_user_id == provider_id,
                )
                .with_for_update()
            )
            if user is None:
                raise SystemExit("Пользователь не найден: сначала войдите через Яндекс ID.")
            user.role = "admin"
            print(f"Права администратора назначены пользователю {user.id}")
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Администрирование Листай")
    commands = parser.add_subparsers(dest="command", required=True)
    grant = commands.add_parser("grant-admin")
    grant.add_argument("--yandex-id", required=True, help="Проверенный строковый id из Яндекс ID")
    args = parser.parse_args()
    asyncio.run(grant_admin(args.yandex_id))


if __name__ == "__main__":
    main()
