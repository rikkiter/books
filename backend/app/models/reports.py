import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Entity


class Report(Entity, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint("status IN ('pending', 'processed')", name="status"),
        CheckConstraint(
            "type IN ('book_taken','book_brought','book_missing','new_book','shelf_photo')",
            name="type",
        ),
        CheckConstraint("(status = 'pending') = (resolution IS NULL)", name="resolution"),
        Index("ix_reports_order", "status", "submitted_at", "id"),
        Index("ix_reports_absence", "point_id", "book_id", "status", "type"),
    )
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    type: Mapped[str] = mapped_column(String(20))
    submitted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    point_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("points.id"))
    book_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("books.id"))
    submission: Mapped[dict] = mapped_column(JSONB)
    book_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    point_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    resolution: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class Idempotency(Base):
    __tablename__ = "idempotency"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    scope: Mapped[str] = mapped_column(String(255), primary_key=True)
    key: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
