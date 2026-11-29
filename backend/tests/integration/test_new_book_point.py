from uuid import uuid4

import pytest

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.mark.parametrize("point", [None, "omitted"])
async def test_new_book_without_point_is_rejected(world, point):
    body = {"type": "new_book", "title": "Книга", "author": "Автор", "photo_id": str(uuid4())}
    if point != "omitted":
        body["point_id"] = point
    response = await world["client"].post(
        "reports", json=body, headers={**world["reader"], "Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
