from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BusinessError,
    invalid_reference,
    missing,
    require_admin,
    version_conflict,
)
from app.models.auth import User
from app.models.base import now
from app.models.catalog import Book, Image, Inventory, Point
from app.repository.catalog import CatalogRepository
from app.schemas.catalog import (
    BookAtPoint,
    BookCreate,
    BookPlacement,
    BookUpdate,
    BookView,
    ImageView,
    PointCreate,
    PointUpdate,
    PointView,
)
from app.schemas.common import InventoryState, InventoryUpdate, Page, ReportInventoryUpdate
from app.service.pagination import CursorCodec, list_scope


class CatalogService:
    def __init__(self, db: AsyncSession, cursors: CursorCodec) -> None:
        self.db = db
        self.repo = CatalogRepository(db)
        self.cursors = cursors

    @staticmethod
    def image_view(image: Image) -> ImageView:
        return ImageView(
            id=image.id,
            purpose=image.purpose,
            url=f"/api/v1/images/{image.id}",
            media_type=image.media_type,
            size_bytes=image.size_bytes,
            uploaded_at=image.uploaded_at,
        )

    async def book_view(self, book: Book) -> BookView:
        return BookView(
            id=book.id,
            version=book.version,
            title=book.title,
            author=book.author,
            photo=self.image_view(await self.repo.image(book.photo_id)),
            created_at=book.created_at,
            updated_at=book.updated_at,
        )

    async def point_view(self, point: Point) -> PointView:
        image = await self.repo.image(point.photo_id) if point.photo_id else None
        return PointView(
            id=point.id,
            version=point.version,
            name=point.name,
            address=point.address,
            location_description=point.location_description,
            opening_hours=point.opening_hours,
            status=point.status,
            landmark=point.landmark,
            photo=self.image_view(image) if image else None,
            created_at=point.created_at,
            updated_at=point.updated_at,
        )

    async def require_book(self, id: UUID, lock: bool = False, reference: bool = False) -> Book:
        book = await self.repo.book(id, lock)
        if book is None:
            raise invalid_reference() if reference else missing()
        return book

    async def require_point(self, id: UUID, lock: bool = False, reference: bool = False) -> Point:
        point = await self.repo.point(id, lock)
        if point is None:
            raise invalid_reference() if reference else missing()
        return point

    async def image_reference(self, id: UUID, purpose: str, user: User) -> Image:
        image = await self.repo.image(id)
        if image is None:
            raise invalid_reference()
        if not (
            image.owner_id == user.id or user.role == "admin" or await self.repo.image_public(id)
        ):
            raise invalid_reference()
        if image.purpose != purpose:
            raise BusinessError("INVALID_IMAGE_PURPOSE", "Неверное назначение изображения.")
        return image

    async def get_book(self, id: UUID) -> BookView:
        async with self.db.begin():
            return await self.book_view(await self.require_book(id))

    async def get_point(self, id: UUID) -> PointView:
        async with self.db.begin():
            return await self.point_view(await self.require_point(id))

    async def list_catalog(
        self, kind: str, limit: int, cursor: str | None, status: str | None = None
    ) -> Page[PointView] | Page[BookView]:
        scope = list_scope(f"/{kind}", {"status": status} if kind == "points" else {})
        after = self.cursors.decode(cursor, scope, dated=True)
        async with self.db.begin():
            rows = (
                await self.repo.points(limit, after, status)
                if kind == "points"
                else await self.repo.books(limit, after)
            )
            view = self.point_view if kind == "points" else self.book_view
            items = [await view(row) for row in rows[:limit]]
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.encode(
                    scope, [last.created_at.isoformat(), str(last.id)]
                )
            return Page(items=items, next_cursor=next_cursor)

    async def stock_view(
        self, stock: Inventory, placement: bool = False
    ) -> BookPlacement | BookAtPoint:
        values = {
            "stock": InventoryState.model_validate(stock),
            "possible_absence": await self.repo.absence(stock.point_id, stock.book_id),
        }
        if placement:
            return BookPlacement(
                point=await self.point_view(await self.require_point(stock.point_id)), **values
            )
        return BookAtPoint(
            book=await self.book_view(await self.require_book(stock.book_id)), **values
        )

    async def get_stock(self, point_id: UUID, book_id: UUID) -> BookAtPoint:
        async with self.db.begin():
            await self.require_point(point_id)
            await self.require_book(book_id)
            stock = await self.repo.stock(point_id, book_id)
            if stock is None:
                raise missing()
            return await self.stock_view(stock)

    async def list_inventory(
        self,
        path: str,
        limit: int,
        cursor: str | None,
        point_id: UUID | None = None,
        book_id: UUID | None = None,
        available: bool = True,
    ) -> Page[BookAtPoint] | Page[BookPlacement]:
        scope = list_scope(path, {"available_only": available})
        after = self.cursors.decode(cursor, scope)
        async with self.db.begin():
            if point_id:
                await self.require_point(point_id)
            else:
                await self.require_book(book_id)
            rows = await self.repo.inventory(limit, after, point_id, book_id, available)
            items = [
                await self.stock_view(row, placement=book_id is not None) for row in rows[:limit]
            ]
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.encode(
                    scope,
                    [str(last.book_id if point_id else last.point_id)],
                )
            return Page(items=items, next_cursor=next_cursor)

    async def save_point(
        self, data: PointCreate | PointUpdate, user: User, id: UUID | None = None
    ) -> PointView:
        require_admin(user)
        async with self.db.begin():
            point = await self.require_point(id, lock=True) if id else Point()
            if id and point.version != data.expected_version:
                raise version_conflict()
            if data.photo_id:
                await self.image_reference(data.photo_id, "point_photo", user)
            for key, value in data.model_dump(exclude={"expected_version"}).items():
                setattr(point, key, value)
            if id:
                point.version += 1
                point.updated_at = now()
            await self.repo.save(point)
            return await self.point_view(point)

    async def save_book(
        self, data: BookCreate | BookUpdate, user: User, id: UUID | None = None
    ) -> BookView:
        require_admin(user)
        async with self.db.begin():
            book = await self.require_book(id, lock=True) if id else Book()
            if id and book.version != data.expected_version:
                raise version_conflict()
            await self.image_reference(data.photo_id, "book_photo", user)
            for key, value in data.model_dump(exclude={"expected_version"}).items():
                setattr(book, key, value)
            if id:
                book.version += 1
                book.updated_at = now()
            await self.repo.save(book)
            return await self.book_view(book)

    async def delete_book(self, id: UUID, expected_version: int, user: User) -> None:
        require_admin(user)
        async with self.db.begin():
            book = await self.require_book(id, lock=True)
            if book.version != expected_version:
                raise version_conflict()
            if await self.repo.positive_stock(id):
                raise BusinessError("BOOK_IN_USE", "На точках есть положительные остатки.", 409)
            book.deleted_at = book.updated_at = now()
            book.version += 1

    async def update_stock(
        self, point_id: UUID, book_id: UUID, data: InventoryUpdate | ReportInventoryUpdate
    ) -> tuple[InventoryState, bool]:
        # Caller owns transaction and locks books in UUID order. Book lock also protects
        # absent inventory rows and serializes against soft deletion.
        stock = await self.repo.stock(point_id, book_id)
        if (stock.version if stock else 0) != data.expected_version:
            raise version_conflict()
        created = stock is None
        if created:
            stock = Inventory(point_id=point_id, book_id=book_id, version=0)
        stock.version += 1
        stock.quantity = data.quantity
        stock.last_verified_at = now()
        await self.repo.save(stock)
        return InventoryState.model_validate(stock), created

    async def verify(
        self, point_id: UUID, book_id: UUID, data: InventoryUpdate, user: User
    ) -> tuple[InventoryState, bool]:
        require_admin(user)
        async with self.db.begin():
            await self.require_point(point_id)
            await self.require_book(book_id, lock=True)
            return await self.update_stock(point_id, book_id, data)
