from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import (
    Author,
    InventoryState,
    Name,
    Note,
    ReportInventoryUpdate,
    Schema,
    Title,
    Version,
)


class BookTaken(Schema):
    type: Literal["book_taken"]
    point_id: UUID
    book_id: UUID


class BookBrought(Schema):
    type: Literal["book_brought"]
    point_id: UUID
    book_id: UUID


class BookMissing(Schema):
    type: Literal["book_missing"]
    point_id: UUID
    book_id: UUID


class NewBook(Schema):
    type: Literal["new_book"]
    title: Title
    author: Author
    photo_id: UUID
    point_id: UUID


class ShelfPhoto(Schema):
    type: Literal["shelf_photo"]
    point_id: UUID
    photo_id: UUID


ReportCreate = Annotated[
    BookTaken | BookBrought | BookMissing | NewBook | ShelfPhoto,
    Field(discriminator="type"),
]


class Confirmed(Schema):
    decision: Literal["confirmed"]
    expected_version: Version
    note: Note = Field(default=None)
    catalog_book_id: UUID = Field(default=None)
    inventory_updates: list[ReportInventoryUpdate] = Field(default_factory=list, max_length=100)


class Dismissed(Schema):
    decision: Literal["dismissed"]
    expected_version: Version
    note: Note


ReportProcess = Annotated[Confirmed | Dismissed, Field(discriminator="decision")]


class Resolution(Schema):
    decision: Literal["confirmed", "dismissed"]
    note: Note | None
    catalog_book_id: UUID | None
    inventory_updates: list[InventoryState]
    processed_at: datetime
    processed_by: UUID


class BookSnapshot(Schema):
    id: UUID
    title: Title
    author: Author


class PointSnapshot(Schema):
    id: UUID
    name: Name
    address: Title


class ReportView(Schema):
    id: UUID
    version: Version
    status: Literal["pending", "processed"]
    submitted_by: UUID
    submitted_at: datetime
    submission: ReportCreate
    book_snapshot: BookSnapshot | None
    point_snapshot: PointSnapshot | None
    resolution: Resolution | None
