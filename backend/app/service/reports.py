import hashlib
import json
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BusinessError,
    invalid_reference,
    missing,
    require_admin,
    version_conflict,
)
from app.infrastructure.rate_limit import RateLimiter
from app.models.auth import User
from app.models.base import now
from app.models.reports import Idempotency, Report
from app.repository.idempotency import IdempotencyRepository
from app.repository.reports import ReportsRepository
from app.schemas.common import Page
from app.schemas.reports import Confirmed, ReportCreate, ReportProcess, ReportView
from app.service.catalog import CatalogService
from app.service.pagination import CursorCodec, list_scope


class ReportsService:
    def __init__(
        self, db: AsyncSession, settings: Settings, limiter: RateLimiter, cursors: CursorCodec
    ) -> None:
        self.db = db
        self.settings = settings
        self.limiter = limiter
        self.cursors = cursors
        self.repo = ReportsRepository(db)
        self.catalog = CatalogService(db, cursors)
        self.idempotency = IdempotencyRepository(db)

    @staticmethod
    def view(report: Report) -> dict:
        return ReportView.model_validate(report).model_dump(mode="json", exclude_unset=True)

    async def replay(
        self, user: User, scope: str, key: UUID, body: ReportCreate | ReportProcess
    ) -> tuple[dict | None, str]:
        fingerprint = hashlib.sha256(
            json.dumps(
                body.model_dump(mode="json", exclude_unset=True),
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        record = await self.idempotency.get_locked(user.id, scope, key)
        if record and record.request_hash != fingerprint:
            raise BusinessError("IDEMPOTENCY_CONFLICT", "Ключ уже использован с другим телом.", 409)
        return (record.response if record else None), fingerprint

    async def remember(
        self, user: User, scope: str, key: UUID, fingerprint: str, result: dict
    ) -> None:
        await self.idempotency.save(
            Idempotency(
                user_id=user.id,
                scope=scope,
                key=key,
                request_hash=fingerprint,
                response=result,
                expires_at=now() + timedelta(seconds=self.settings.idempotency_ttl_seconds),
            )
        )

    async def create(self, body: ReportCreate, user: User, key: UUID) -> dict:
        scope = "POST /api/v1/reports"
        async with self.db.begin():
            replay, fingerprint = await self.replay(user, scope, key, body)
            if replay is not None:
                return replay
            await self.limiter.check("reports", str(user.id), self.settings.rate_reports)
            submission = body.model_dump(mode="json", exclude_unset=True)
            point_id = submission.get("point_id")
            book_id = submission.get("book_id")
            point = (
                await self.catalog.require_point(UUID(point_id), reference=True)
                if point_id
                else None
            )
            book = (
                await self.catalog.require_book(
                    UUID(book_id),
                    lock=True,
                    reference=True,
                )
                if book_id
                else None
            )
            if body.type in {"book_taken", "book_missing"}:
                if await self.catalog.repo.stock(point.id, book.id) is None:
                    raise invalid_reference()
            if body.type in {"new_book", "shelf_photo"}:
                purpose = "book_photo" if body.type == "new_book" else "shelf_photo"
                await self.catalog.image_reference(body.photo_id, purpose, user)
            report = Report(
                type=body.type,
                submitted_by=user.id,
                submitted_at=now(),
                point_id=point.id if point else None,
                book_id=book.id if book else None,
                submission=submission,
                book_snapshot={"id": str(book.id), "title": book.title, "author": book.author}
                if book
                else None,
                point_snapshot={"id": str(point.id), "name": point.name, "address": point.address}
                if point
                else None,
                resolution=None,
            )
            await self.repo.save(report)
            result = self.view(report)
            await self.remember(user, scope, key, fingerprint, result)
            return result

    async def get(self, id: UUID, user: User) -> dict:
        require_admin(user)
        async with self.db.begin():
            report = await self.repo.get(id)
            if report is None:
                raise missing()
            return self.view(report)

    async def list(
        self, limit: int, cursor: str | None, filters: dict[str, str | UUID | None], user: User
    ) -> Page[ReportView]:
        require_admin(user)
        scope = list_scope("/admin/reports", filters)
        after = self.cursors.decode(cursor, scope, dated=True)
        async with self.db.begin():
            rows = await self.repo.list(limit, after, filters)
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.encode(
                    scope, [last.submitted_at.isoformat(), str(last.id)]
                )
            return Page(items=[self.view(row) for row in rows[:limit]], next_cursor=next_cursor)

    async def process(
        self, id: UUID, body: ReportProcess, user: User, key: UUID, path: str
    ) -> dict:
        require_admin(user)
        scope = f"POST {path}"
        async with self.db.begin():
            replay, fingerprint = await self.replay(user, scope, key, body)
            if replay is not None:
                return replay
            report = await self.repo.get(id, lock=True)
            if report is None:
                raise missing()
            if report.status != "pending":
                raise BusinessError("REPORT_ALREADY_PROCESSED", "Сообщение уже обработано.", 409)
            if report.version != body.expected_version:
                raise version_conflict()
            updates = []
            catalog_book_id = None
            if isinstance(body, Confirmed):
                catalog_book_id = body.catalog_book_id
                self.validate_resolution(report, body)
                ids = {item.book_id for item in body.inventory_updates}
                if catalog_book_id:
                    ids.add(catalog_book_id)
                # Same lock order for all multi-book updates; no deadlock between reports.
                for book_id in sorted(ids):
                    await self.catalog.require_book(book_id, lock=True, reference=True)
                for update in body.inventory_updates:
                    stock, _ = await self.catalog.update_stock(
                        report.point_id, update.book_id, update
                    )
                    updates.append(stock.model_dump(mode="json"))
            report.status = "processed"
            report.version += 1
            report.resolution = {
                "decision": body.decision,
                "note": body.note,
                "catalog_book_id": str(catalog_book_id) if catalog_book_id else None,
                "inventory_updates": updates,
                "processed_at": now().isoformat(),
                "processed_by": str(user.id),
            }
            await self.repo.save(report)
            result = self.view(report)
            await self.remember(user, scope, key, fingerprint, result)
            return result

    @staticmethod
    def validate_resolution(report: Report, body: Confirmed) -> None:
        if (report.type == "new_book") != (body.catalog_book_id is not None):
            raise BusinessError(
                "VALIDATION_ERROR",
                "catalog_book_id обязателен только для new_book.",
            )
        if report.point_id is None and body.inventory_updates:
            raise BusinessError("VALIDATION_ERROR", "Сообщение без точки не меняет наличие.")
        ids = [update.book_id for update in body.inventory_updates]
        if len(ids) != len(set(ids)):
            raise BusinessError("VALIDATION_ERROR", "book_id в inventory_updates не повторяются.")
