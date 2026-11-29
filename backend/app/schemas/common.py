from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
Title = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
Author = Annotated[str, Field(min_length=1, max_length=300, pattern=r"\S")]
Text = Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")]
Note = Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]
Version = Annotated[int, Field(ge=1, strict=True)]
Quantity = Annotated[int, Field(ge=0, strict=True)]
Purpose = Literal["book_photo", "point_photo", "shelf_photo"]
PointStatus = Literal["active", "temporarily_closed"]
ReportType = Literal["book_taken", "book_brought", "book_missing", "new_book", "shelf_photo"]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Page[T](Schema):
    items: list[T]
    next_cursor: str | None


class InventoryState(Schema):
    point_id: UUID
    book_id: UUID
    quantity: Quantity
    version: Version
    last_verified_at: datetime


class InventoryUpdate(Schema):
    expected_version: Quantity
    quantity: Quantity


class ReportInventoryUpdate(InventoryUpdate):
    book_id: UUID
