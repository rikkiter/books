import hashlib
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import now
from app.models.reports import Idempotency


class IdempotencyRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_locked(self, user_id: UUID, scope: str, key: UUID) -> Idempotency | None:
        # Transaction-scoped lock also serializes simultaneous first use of a key.
        identity = f"{user_id}:{scope}:{key}".encode()
        lock_id = int.from_bytes(hashlib.sha256(identity).digest()[:8], signed=True)
        await self.db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": lock_id})
        record = await self.db.scalar(
            select(Idempotency).where(
                Idempotency.user_id == user_id,
                Idempotency.scope == scope,
                Idempotency.key == key,
            )
        )
        if record and record.expires_at <= now():
            await self.db.delete(record)
            await self.db.flush()
            return None
        return record

    async def save(self, record: Idempotency) -> None:
        self.db.add(record)
        await self.db.flush()
