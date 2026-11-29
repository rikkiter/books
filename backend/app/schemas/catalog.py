from datetime import datetime
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import (
    Author,
    InventoryState,
    Name,
    PointStatus,
    Purpose,
    Schema,
    Text,
    Title,
    Version,
)


class ImageView(Schema):
    id: UUID
    purpose: Purpose
    url: str
    media_type: str
    size_bytes: int
    uploaded_at: datetime


class PointCreate(Schema):
    name: Name
    address: Title
    location_description: Text
    opening_hours: Text
    status: PointStatus
    landmark: Text | None
    photo_id: UUID | None

    @model_validator(mode="after")
    def location_hint(self):
        if self.landmark is None and self.photo_id is None:
            raise ValueError("Укажите фотографию или ориентир.")
        return self


class PointUpdate(PointCreate):
    expected_version: Version


class PointView(Schema):
    id: UUID
    version: Version
    name: Name
    address: Title
    location_description: Text
    opening_hours: Text
    status: PointStatus
    landmark: Text | None
    photo: ImageView | None
    created_at: datetime
    updated_at: datetime


class BookCreate(Schema):
    title: Title
    author: Author
    photo_id: UUID


class BookUpdate(BookCreate):
    expected_version: Version


class BookView(Schema):
    id: UUID
    version: Version
    title: Title
    author: Author
    photo: ImageView
    created_at: datetime
    updated_at: datetime


class PossibleAbsence(Schema):
    pending_reports_count: int = Field(ge=0)
    last_reported_at: datetime | None


class BookAtPoint(Schema):
    book: BookView
    stock: InventoryState
    possible_absence: PossibleAbsence


class BookPlacement(Schema):
    point: PointView
    stock: InventoryState
    possible_absence: PossibleAbsence
