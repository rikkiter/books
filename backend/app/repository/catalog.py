from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Book, Image, Inventory, Point
from app.models.reports import Report


class CatalogRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def point(self, id: UUID, lock: bool = False) -> Point | None:
        query = select(Point).where(Point.id == id)
        return await self.db.scalar(query.with_for_update() if lock else query)

    async def book(self, id: UUID, lock: bool = False) -> Book | None:
        query = select(Book).where(Book.id == id, Book.deleted_at.is_(None))
        return await self.db.scalar(query.with_for_update() if lock else query)

    async def image(self, id: UUID) -> Image | None:
        return await self.db.get(Image, id)

    async def image_public(self, id: UUID) -> bool:
        return bool(
            await self.db.scalar(
                select(
                    select(Book.id).where(Book.photo_id == id, Book.deleted_at.is_(None)).exists()
                    | select(Point.id).where(Point.photo_id == id).exists()
                )
            )
        )

    async def stock(self, point_id: UUID, book_id: UUID) -> Inventory | None:
        return await self.db.get(Inventory, (point_id, book_id))

    async def positive_stock(self, book_id: UUID) -> bool:
        return bool(
            await self.db.scalar(
                select(Inventory.book_id)
                .where(
                    Inventory.book_id == book_id,
                    Inventory.quantity > 0,
                )
                .limit(1)
            )
        )

    async def absence(self, point_id: UUID, book_id: UUID) -> dict[str, int | datetime | None]:
        count, last = (
            await self.db.execute(
                select(func.count(), func.max(Report.submitted_at)).where(
                    Report.point_id == point_id,
                    Report.book_id == book_id,
                    Report.status == "pending",
                    Report.type == "book_missing",
                )
            )
        ).one()
        return {"pending_reports_count": count, "last_reported_at": last}

    async def points(
        self, limit: int, after: tuple[datetime, UUID] | None, status: str | None
    ) -> list[Point]:
        query = select(Point)
        if status:
            query = query.where(Point.status == status)
        if after:
            query = query.where(tuple_(Point.created_at, Point.id) > tuple_(*after))
        return list(
            await self.db.scalars(query.order_by(Point.created_at, Point.id).limit(limit + 1))
        )

    async def books(self, limit: int, after: tuple[datetime, UUID] | None) -> list[Book]:
        query = select(Book).where(Book.deleted_at.is_(None))
        if after:
            query = query.where(tuple_(Book.created_at, Book.id) > tuple_(*after))
        return list(
            await self.db.scalars(query.order_by(Book.created_at, Book.id).limit(limit + 1))
        )

    async def inventory(
        self,
        limit: int,
        after: tuple[UUID] | None,
        point_id: UUID | None = None,
        book_id: UUID | None = None,
        available: bool = True,
    ) -> list[Inventory]:
        query = select(Inventory).join(Book).where(Book.deleted_at.is_(None))
        column = Inventory.book_id if point_id else Inventory.point_id
        if point_id:
            query = query.where(Inventory.point_id == point_id)
        if book_id:
            query = query.where(Inventory.book_id == book_id)
        if available:
            query = query.where(Inventory.quantity > 0)
        if after:
            query = query.where(column > after[0])
        return list(await self.db.scalars(query.order_by(column).limit(limit + 1)))

    async def save(self, record: Point | Book | Image | Inventory) -> None:
        self.db.add(record)
        await self.db.flush()
