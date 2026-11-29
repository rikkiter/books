from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.infrastructure.storage import ImageStorage
from app.models.catalog import Image
from tests.integration.conftest import login, upload
from tests.integration.test_scenarios import report_headers

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_missing_provider_configuration_and_provider_network_failure(api):
    client, app = api
    app.state.yandex.client_ids = []
    response = await client.post("auth/yandex", json={"access_token": "token"})
    assert (
        response.status_code == 503 and response.json()["code"] == "IDENTITY_PROVIDER_UNAVAILABLE"
    )
    app.state.yandex.client_ids = ["test-mobile"]
    app.state.yandex.http.get = AsyncMock(side_effect=httpx.ConnectError("unavailable"))
    assert (await client.post("auth/yandex", json={"access_token": "token"})).status_code == 503
    assert (await client.get("points")).status_code == 200


async def test_storage_failure_does_not_publish_metadata(world):
    client, app = world["client"], world["app"]
    original = app.state.storage
    broken = ImageStorage(app.state.settings.model_copy(update={"minio_endpoint": "127.0.0.1:1"}))
    app.state.storage = broken
    async with app.state.sessions() as db:
        before = await db.scalar(select(func.count()).select_from(Image))
    response = await client.get(f"images/{world['books'][0]['photo']['id']}")
    assert response.status_code == 500 and response.json()["code"] == "INTERNAL_ERROR"
    response = await client.post(
        "images",
        headers=world["reader"],
        data={"purpose": "book_photo"},
        files={"file": ("bad.png", b"not an image")},
    )
    assert response.status_code == 415
    # A valid file reaches MinIO, fails, and leaves no PostgreSQL metadata.
    import io

    from PIL import Image as PillowImage

    buffer = io.BytesIO()
    PillowImage.new("RGB", (4, 4)).save(buffer, "PNG")
    response = await client.post(
        "images",
        headers=world["reader"],
        data={"purpose": "book_photo"},
        files={"file": ("photo.png", buffer.getvalue())},
    )
    assert response.status_code == 500
    async with app.state.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Image)) == before
    app.state.storage = original
    await broken.close()


async def test_new_book_on_point_and_failed_key_can_be_reused(world):
    client, admin, reader = world["client"], world["admin"], world["reader"]
    image = await upload(client, reader)
    proposal = {
        "type": "new_book",
        "title": "Новая книга",
        "author": "Автор",
        "photo_id": image["id"],
        "point_id": world["point"]["id"],
    }
    headers = report_headers(reader)
    response = await client.post(
        "reports", headers=headers, json={**proposal, "point_id": str(uuid4())}
    )
    assert response.status_code == 422
    response = await client.post("reports", headers=headers, json=proposal)
    assert response.status_code == 201
    pending = response.json()
    book = world["books"][0]
    response = await client.post(
        f"admin/reports/{pending['id']}/process",
        headers=report_headers(admin),
        json={
            "decision": "confirmed",
            "expected_version": 1,
            "catalog_book_id": book["id"],
            "inventory_updates": [{"book_id": book["id"], "expected_version": 0, "quantity": 1}],
        },
    )
    assert response.status_code == 200
    assert response.json()["resolution"]["catalog_book_id"] == book["id"]
    card = (await client.get(f"points/{world['point']['id']}/books/{book['id']}")).json()
    assert card["stock"]["quantity"] == 1
    # Different users have independent idempotency scopes even for the same UUID.
    other, _ = await login(client, "another-reader")
    response = await client.post(
        "reports",
        headers=report_headers(other, UUID(headers["Idempotency-Key"])),
        json={
            "type": "book_brought",
            "point_id": world["point"]["id"],
            "book_id": book["id"],
        },
    )
    assert response.status_code == 201 and response.json()["id"] != pending["id"]
