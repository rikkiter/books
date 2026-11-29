import io
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from PIL import Image
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import BusinessError
from app.schemas.catalog import PointCreate
from app.schemas.common import InventoryUpdate
from app.schemas.reports import Confirmed
from app.service.auth import AuthService, digest
from app.service.images import ImagesService, validate_image
from app.service.pagination import CursorCodec
from app.service.reports import ReportsService


def png():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(buffer, "PNG")
    return buffer.getvalue()


class Database:
    @asynccontextmanager
    async def begin(self):
        yield


@pytest.mark.anyio
async def test_login_issues_random_tokens_and_stores_only_digests():
    user = SimpleNamespace(id=uuid4(), role="user", display_name="Читатель")
    service = AuthService(
        Database(),
        Settings(),
        SimpleNamespace(
            identity=AsyncMock(return_value=("external-id", "Читатель")),
        ),
    )

    async def assign_session(*records):
        if len(records) == 1:
            records[0].id = uuid4()

    service.repo = SimpleNamespace(
        find_or_create=AsyncMock(return_value=user),
        add=AsyncMock(side_effect=assign_session),
    )
    result = await service.login("provider-token")
    access, refresh = service.repo.add.call_args.args
    assert access.digest == digest(result.access_token)
    assert refresh.digest == digest(result.refresh_token)
    assert result.access_token != result.refresh_token
    assert "provider-token" not in repr(access.__dict__) + repr(refresh.__dict__)
    assert result.user.role == "user"


@pytest.mark.anyio
async def test_image_cleanup_when_database_save_fails():
    storage = SimpleNamespace(put=AsyncMock(), remove=AsyncMock())
    service = ImagesService(Database(), storage)
    service.repo = SimpleNamespace(save=AsyncMock(side_effect=RuntimeError("database failed")))
    with pytest.raises(RuntimeError):
        await service.upload(png(), "book_photo", SimpleNamespace(id=uuid4(), role="user"))
    storage.remove.assert_awaited_once_with(storage.put.call_args.args[0])


@pytest.mark.parametrize(
    "data,code",
    [
        (b"fake-jpeg", "UNSUPPORTED_MEDIA_TYPE"),
        (b"x" * (10485760 + 1), "UPLOAD_TOO_LARGE"),
    ],
)
def test_image_validation(data, code):
    with pytest.raises(BusinessError) as error:
        validate_image(data)
    assert error.value.code == code


def test_actual_image_format_and_corrupt_image():
    assert validate_image(png()) == "image/png"
    with pytest.raises(BusinessError):
        validate_image(png()[:30])


def test_schema_business_constraints():
    for quantity in (-1, 1.2, True, "3"):
        with pytest.raises(ValidationError):
            InventoryUpdate(expected_version=0, quantity=quantity)
    with pytest.raises(ValidationError):
        PointCreate(
            name="Точка",
            address="Адрес",
            location_description="Шкаф",
            opening_hours="Всегда",
            status="active",
            landmark=None,
            photo_id=None,
        )


def test_cursor_is_bound_to_filters_path_and_signature():
    codec = CursorCodec("secret")
    id = uuid4()
    cursor = codec.encode("/points:active", [str(id)])
    assert codec.decode(cursor, "/points:active") == (id,)
    for candidate, scope in (
        (cursor, "/books"),
        (cursor[:-5] + "AAAAA", "/points:active"),
        ("invalid", "/points:active"),
    ):
        with pytest.raises(BusinessError) as error:
            codec.decode(candidate, scope)
        assert error.value.code == "INVALID_CURSOR"


def test_processing_requires_catalog_reference_only_for_new_books():
    book = uuid4()
    body = Confirmed(decision="confirmed", expected_version=1, catalog_book_id=book)
    ReportsService.validate_resolution(SimpleNamespace(type="new_book", point_id=None), body)
    with pytest.raises(BusinessError):
        ReportsService.validate_resolution(
            SimpleNamespace(type="book_taken", point_id=uuid4()), body
        )
    duplicate = Confirmed(
        decision="confirmed",
        expected_version=1,
        inventory_updates=[
            {"book_id": book, "expected_version": 1, "quantity": 3},
            {"book_id": book, "expected_version": 1, "quantity": 3},
        ],
    )
    with pytest.raises(BusinessError):
        ReportsService.validate_resolution(
            SimpleNamespace(type="shelf_photo", point_id=uuid4()),
            duplicate,
        )
