from datetime import datetime
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reports import Report


class ReportsRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, id: UUID, lock: bool = False) -> Report | None:
        query = select(Report).where(Report.id == id)
        return await self.db.scalar(query.with_for_update() if lock else query)

    async def save(self, report: Report) -> None:
        self.db.add(report)
        await self.db.flush()

    async def list(
        self, limit: int, after: tuple[datetime, UUID] | None, filters: dict[str, str | UUID | None]
    ) -> list[Report]:
        query = select(Report)
        for field, value in filters.items():
            if value is not None:
                query = query.where(getattr(Report, field) == value)
        if after:
            query = query.where(tuple_(Report.submitted_at, Report.id) > tuple_(*after))
        return list(
            await self.db.scalars(
                query.order_by(Report.submitted_at, Report.id).limit(limit + 1),
            )
        )
