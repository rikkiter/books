import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Entity, IntegerQuantity, Versioned


class Image(Entity, Base):
    __tablename__ = "images"
    __table_args__ = (
        CheckConstraint("purpose IN ('book_photo', 'point_photo', 'shelf_photo')", name="purpose"),
        CheckConstraint("media_type IN ('image/jpeg', 'image/png', 'image/webp')", name="media"),
        CheckConstraint("size_bytes BETWEEN 1 AND 10485760", name="size"),
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    object_key: Mapped[str] = mapped_column(String(255), unique=True)
    media_type: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int]
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Point(Entity, Versioned, Base):
    __tablename__ = "points"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint("status IN ('active', 'temporarily_closed')", name="status"),
        CheckConstraint("landmark IS NOT NULL OR photo_id IS NOT NULL", name="landmark_or_photo"),
        Index("ix_points_created_id", "created_at", "id"),
    )
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(500))
    location_description: Mapped[str] = mapped_column(String(1000))
    opening_hours: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(30))
    landmark: Mapped[str | None] = mapped_column(String(1000))
    photo_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("images.id"), index=True)


class Book(Entity, Versioned, Base):
    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version"),
        Index("ix_books_created_id", "created_at", "id"),
    )
    title: Mapped[str] = mapped_column(String(500))
    author: Mapped[str] = mapped_column(String(300))
    photo_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("images.id"), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="quantity"),
        CheckConstraint("quantity = trunc(quantity)", name="quantity_integer"),
        CheckConstraint("version >= 1", name="version"),
        Index("ix_inventory_book_point", "book_id", "point_id"),
    )
    point_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("points.id"), primary_key=True)
    book_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("books.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(IntegerQuantity())
    version: Mapped[int]
    last_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
