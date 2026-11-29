import asyncio
from uuid import uuid4

import pytest

from tests.integration.conftest import upload
from tests.integration.test_scenarios import report, report_headers, stock_url

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_first_inventory_write_and_delete_are_serialized(world):
    client, admin = world["client"], world["admin"]
    responses = await asyncio.gather(
        *(
            client.put(
                stock_url(world),
                headers=admin,
                json={
                    "expected_version": 0,
                    "quantity": count,
                },
            )
            for count in (1, 2)
        )
    )
    assert sorted(response.status_code for response in responses) == [201, 409]
    # A different book is either deleted before the writer, or the positive stock
    # prevents its deletion. A visible positive row can never reference a deleted book.
    book_id = world["books"][1]["id"]
    written, deleted = await asyncio.gather(
        client.put(stock_url(world, 1), headers=admin, json={"expected_version": 0, "quantity": 1}),
        client.delete(f"admin/books/{book_id}?expected_version=1", headers=admin),
    )
    assert (written.status_code, deleted.status_code) in {(201, 409), (404, 204)}


async def test_process_same_report_concurrently(world):
    client, admin = world["client"], world["admin"]
    pending = await report(world, "book_brought")
    url = f"admin/reports/{pending['id']}/process"
    body = {
        "decision": "confirmed",
        "expected_version": 1,
        "inventory_updates": [
            {
                "book_id": world["books"][0]["id"],
                "expected_version": 0,
                "quantity": 1,
            }
        ],
    }
    key = report_headers(admin)
    responses = await asyncio.gather(*(client.post(url, headers=key, json=body) for _ in range(4)))
    assert all(response.status_code == 200 for response in responses)
    assert all(response.json() == responses[0].json() for response in responses)
    assert responses[0].json()["resolution"]["inventory_updates"][0]["version"] == 1


async def test_photo_report_multi_book_validation_rolls_back(world):
    client, admin, reader = world["client"], world["admin"], world["reader"]
    image = await upload(client, reader, "shelf_photo")
    pending = (
        await client.post(
            "reports",
            headers=report_headers(reader),
            json={
                "type": "shelf_photo",
                "point_id": world["point"]["id"],
                "photo_id": image["id"],
            },
        )
    ).json()
    url = f"admin/reports/{pending['id']}/process"
    update = {"book_id": world["books"][0]["id"], "expected_version": 0, "quantity": 2}
    for updates, expected_code in (
        ([update, update], "VALIDATION_ERROR"),
        (
            [
                update,
                {
                    "book_id": str(uuid4()),
                    "expected_version": 0,
                    "quantity": 1,
                },
            ],
            "INVALID_REFERENCE",
        ),
    ):
        response = await client.post(
            url,
            headers=report_headers(admin),
            json={
                "decision": "confirmed",
                "expected_version": 1,
                "inventory_updates": updates,
            },
        )
        assert response.status_code == 422 and response.json()["code"] == expected_code
    assert (await client.get(f"admin/points/{world['point']['id']}/books", headers=admin)).json()[
        "items"
    ] == []
    assert (await client.get(f"admin/reports/{pending['id']}", headers=admin)).json()[
        "status"
    ] == "pending"
