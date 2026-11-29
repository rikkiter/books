import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import select

from app.infrastructure.rate_limit import RateLimiter
from app.models.auth import AccessToken, RefreshToken
from app.models.base import now
from app.models.reports import Idempotency
from tests.integration.conftest import login, upload

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


def report_headers(user, key=None):
    return {**user, "Idempotency-Key": str(key or uuid4())}


def stock_url(world, index=0):
    return f"admin/points/{world['point']['id']}/books/{world['books'][index]['id']}"


async def report(world, type="book_missing", index=0):
    response = await world["client"].post(
        "reports",
        headers=report_headers(world["reader"]),
        json={
            "type": type,
            "point_id": world["point"]["id"],
            "book_id": world["books"][index]["id"],
        },
    )
    assert response.status_code == 201
    return response.json()


async def test_sessions_rotation_logout_and_expiry(api):
    client, app = api
    header, first = await login(client)
    response = await client.post("auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert response.status_code == 200
    second = response.json()
    assert second["user"] == first["user"]
    assert (
        await client.post(
            "auth/refresh",
            json={
                "refresh_token": first["refresh_token"],
            },
        )
    ).json()["code"] == "INVALID_REFRESH_TOKEN"
    # An old rotated refresh still identifies the session for logout.
    for _ in range(2):
        assert (
            await client.post(
                "auth/logout",
                json={
                    "refresh_token": first["refresh_token"],
                },
            )
        ).status_code == 204
    assert (await client.get("me", headers=header)).status_code == 401
    assert (
        await client.get(
            "me",
            headers={
                "Authorization": f"Bearer {second['access_token']}",
            },
        )
    ).status_code == 401
    assert (
        await client.post(
            "auth/refresh",
            json={
                "refresh_token": second["refresh_token"],
            },
        )
    ).status_code == 401
    assert (await client.post("auth/logout", json={"refresh_token": "unknown"})).status_code == 204
    header, pair = await login(client, "another")
    async with app.state.sessions() as db, db.begin():
        for token in await db.scalars(select(AccessToken)):
            token.expires_at = now() - timedelta(seconds=1)
        for token in await db.scalars(select(RefreshToken)):
            token.expires_at = now() - timedelta(seconds=1)
    assert (await client.get("me", headers=header)).status_code == 401
    assert (
        await client.post("auth/refresh", json={"refresh_token": pair["refresh_token"]})
    ).status_code == 401


async def test_simultaneous_first_login_and_refresh(api):
    client, _ = api
    pairs = await asyncio.gather(*(login(client, "same-user") for _ in range(5)))
    assert len({pair["user"]["id"] for _, pair in pairs}) == 1
    refresh = pairs[0][1]["refresh_token"]
    responses = await asyncio.gather(
        *(
            client.post(
                "auth/refresh",
                json={
                    "refresh_token": refresh,
                },
            )
            for _ in range(2)
        )
    )
    assert sorted(response.status_code for response in responses) == [200, 401]


async def test_access_validation_and_public_empty_catalog(api):
    client, _ = api
    assert (await client.get("points")).json() == {"items": [], "next_cursor": None}
    assert (await client.get("books")).status_code == 200
    assert (await client.get("me")).status_code == 401
    headers, _ = await login(client)
    assert (await client.get("me", headers=headers)).json()["role"] == "user"
    assert (await client.get("admin/reports", headers=headers)).status_code == 403
    assert (await client.post("auth/yandex", json={"access_token": "invalid"})).status_code == 400
    assert (
        await client.post("auth/yandex", json={"access_token": "reader", "role": "admin"})
    ).status_code == 422
    assert (
        await client.post("auth/yandex", content="{", headers={"Content-Type": "application/json"})
    ).status_code == 400
    assert (await client.post("auth/yandex", content="bad")).status_code == 415
    assert (await client.get("points?limit=101")).status_code == 422
    assert (await client.get("points?cursor=invalid")).json()["code"] == "INVALID_CURSOR"
    assert (await client.get("books/not-uuid")).status_code == 422


async def test_independent_rate_groups_and_untrusted_forwarded_ip(api):
    client, app = api
    app.state.settings.rate_yandex = 1
    header, pair = await login(client)
    denied = await client.post(
        "auth/yandex", json={"access_token": "other"}, headers={"X-Forwarded-For": "203.0.113.99"}
    )
    assert denied.status_code == 429 and denied.headers["Retry-After"].isdigit()
    app.state.settings.rate_refresh = 1
    response = await client.post("auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert response.status_code == 200
    assert (
        await client.post("auth/refresh", json={"refresh_token": response.json()["refresh_token"]})
    ).status_code == 429
    app.state.settings.rate_images = 1
    await upload(client, header)
    assert (
        await client.post(
            "images", headers=header, data={"purpose": "book_photo"}, files={"file": ("x", b"bad")}
        )
    ).status_code == 429


async def test_point_photo_publication_and_unpublication(world):
    client, admin = world["client"], world["admin"]
    image = await upload(client, admin, "point_photo")
    url = f"images/{image['id']}"
    assert (await client.get(url)).status_code == 404
    point_url = f"admin/points/{world['point']['id']}"
    body = {**world["point_body"], "photo_id": image["id"], "landmark": None, "expected_version": 1}
    assert (await client.put(point_url, headers=admin, json=body)).status_code == 200
    assert (await client.get(url)).status_code == 200
    body = {**world["point_body"], "expected_version": 2}
    assert (await client.put(point_url, headers=admin, json=body)).status_code == 200
    assert (await client.get(url)).status_code == 404


async def test_catalog_versions_placements_and_soft_delete(world):
    client, admin = world["client"], world["admin"]
    point_id, book = world["point"]["id"], world["books"][0]
    url = stock_url(world)
    created = await client.put(url, headers=admin, json={"expected_version": 0, "quantity": 3})
    assert created.status_code == 201
    original = created.json()
    assert (await client.get(f"points/{point_id}/books")).json()["items"][0]["stock"] == original
    assert len((await client.get(f"books/{book['id']}/points")).json()["items"]) == 1
    updated = await client.put(
        f"admin/books/{book['id']}",
        headers=admin,
        json={
            "expected_version": 1,
            "title": "Новое название",
            "author": book["author"],
            "photo_id": book["photo"]["id"],
        },
    )
    assert updated.json()["version"] == 2
    assert (await client.get(f"books/{book['id']}")).json() == updated.json()
    assert (await client.get(f"points/{point_id}/books/{book['id']}")).json()["stock"] == original
    assert (
        await client.delete(f"admin/books/{book['id']}?expected_version=2", headers=admin)
    ).json()["code"] == "BOOK_IN_USE"
    body = {**world["point_body"], "expected_version": 1, "status": "temporarily_closed"}
    assert (await client.put(f"admin/points/{point_id}", headers=admin, json=body)).json()[
        "version"
    ] == 2
    assert (
        await client.put(f"admin/points/{point_id}", headers=admin, json=body)
    ).status_code == 409
    assert (await client.get(f"points/{point_id}")).json()["status"] == "temporarily_closed"
    assert (await client.get("points?status=temporarily_closed")).json()["items"][0][
        "id"
    ] == point_id
    history = await report(world, "book_taken")
    assert history["book_snapshot"]["title"] == "Новое название"
    zero = await client.put(url, headers=admin, json={"expected_version": 1, "quantity": 0})
    assert zero.json()["version"] == 2
    assert (await client.get(f"points/{point_id}/books")).json()["items"] == []
    assert (
        len((await client.get(f"books/{book['id']}/points?available_only=false")).json()["items"])
        == 1
    )
    assert (
        len((await client.get(f"admin/points/{point_id}/books", headers=admin)).json()["items"])
        == 1
    )
    assert (
        await client.put(url, headers=admin, json={"expected_version": 0, "quantity": 1})
    ).status_code == 409
    assert (
        await client.delete(f"admin/books/{book['id']}?expected_version=2", headers=admin)
    ).status_code == 204
    assert (await client.get(f"books/{book['id']}")).status_code == 404
    assert (await client.get(f"points/{point_id}/books/{book['id']}")).status_code == 404
    assert (
        await client.put(url, headers=admin, json={"expected_version": 2, "quantity": 1})
    ).status_code == 404
    assert (await client.get(f"admin/reports/{history['id']}", headers=admin)).json()[
        "book_snapshot"
    ] == history["book_snapshot"]


async def test_absence_idempotency_and_processing(world):
    client, admin, reader = world["client"], world["admin"], world["reader"]
    stock = (
        await client.put(
            stock_url(world),
            headers=admin,
            json={
                "expected_version": 0,
                "quantity": 3,
            },
        )
    ).json()
    body = {
        "type": "book_missing",
        "point_id": world["point"]["id"],
        "book_id": world["books"][0]["id"],
    }
    headers = report_headers(reader)
    responses = await asyncio.gather(
        *(client.post("reports", headers=headers, json=body) for _ in range(3))
    )
    assert all(response.status_code == 201 for response in responses)
    first = responses[0].json()
    assert all(response.json() == first for response in responses)
    assert (
        await client.post("reports", headers=headers, json={**body, "type": "book_taken"})
    ).json()["code"] == "IDEMPOTENCY_CONFLICT"
    second = await report(world)
    path = f"points/{world['point']['id']}/books/{world['books'][0]['id']}"
    card = (await client.get(path)).json()
    assert card["stock"] == stock
    assert card["possible_absence"]["pending_reports_count"] == 2
    process = {
        "decision": "confirmed",
        "expected_version": 1,
        "inventory_updates": [
            {
                "book_id": world["books"][0]["id"],
                "expected_version": 1,
                "quantity": 0,
            }
        ],
    }
    key = report_headers(admin)
    url = f"admin/reports/{first['id']}/process"
    handled = await client.post(url, headers=key, json=process)
    assert handled.status_code == 200
    assert (await client.post(url, headers=key, json=process)).json() == handled.json()
    assert (await client.post(url, headers=report_headers(admin), json=process)).json()[
        "code"
    ] == "REPORT_ALREADY_PROCESSED"
    card = (await client.get(path)).json()
    assert card["stock"]["quantity"] == 0 and card["stock"]["version"] == 2
    assert card["possible_absence"]["pending_reports_count"] == 1
    assert (
        await client.post(
            f"admin/reports/{second['id']}/process",
            headers=report_headers(admin),
            json={
                "decision": "dismissed",
                "expected_version": 1,
                "note": "Дубликат",
            },
        )
    ).status_code == 200
    assert (await client.get(path)).json()["possible_absence"] == {
        "pending_reports_count": 0,
        "last_reported_at": None,
    }


async def test_atomic_rollback_and_concurrent_versions(world):
    client, admin = world["client"], world["admin"]
    for index in range(2):
        assert (
            await client.put(
                stock_url(world, index),
                headers=admin,
                json={
                    "expected_version": 0,
                    "quantity": 5,
                },
            )
        ).status_code == 201
    pending = await report(world, "book_taken")
    url = f"admin/reports/{pending['id']}/process"
    body = {
        "decision": "confirmed",
        "expected_version": 1,
        "inventory_updates": [
            {"book_id": world["books"][0]["id"], "quantity": 1, "expected_version": 1},
            {"book_id": world["books"][1]["id"], "quantity": 0, "expected_version": 99},
        ],
    }
    assert (await client.post(url, headers=report_headers(admin), json=body)).status_code == 409
    assert (await client.get(f"admin/reports/{pending['id']}", headers=admin)).json()[
        "status"
    ] == "pending"
    rows = (await client.get(f"admin/points/{world['point']['id']}/books", headers=admin)).json()[
        "items"
    ]
    assert all(row["stock"]["quantity"] == 5 and row["stock"]["version"] == 1 for row in rows)
    responses = await asyncio.gather(
        *(
            client.put(
                stock_url(world),
                headers=admin,
                json={
                    "expected_version": 1,
                    "quantity": quantity,
                },
            )
            for quantity in (2, 3)
        )
    )
    assert sorted(response.status_code for response in responses) == [200, 409]


async def test_quantity_has_no_undocumented_int32_limit(world):
    value = 10**30
    response = await world["client"].put(
        stock_url(world),
        headers=world["admin"],
        json={
            "expected_version": 0,
            "quantity": value,
        },
    )
    assert response.status_code == 201 and response.json()["quantity"] == value
    response = await world["client"].get(
        f"points/{world['point']['id']}/books/{world['books'][0]['id']}",
    )
    assert response.json()["stock"]["quantity"] == value


async def test_images_private_public_and_shelf_never_public(world):
    client, admin, reader = world["client"], world["admin"], world["reader"]
    other, _ = await login(client, "other-reader")
    book = await upload(client, reader)
    shelf = await upload(client, reader, "shelf_photo")
    for image in (book, shelf):
        url = f"images/{image['id']}"
        assert (await client.get(url)).status_code == 404
        assert (await client.get(url, headers=other)).status_code == 404
        assert (await client.get(url, headers=reader)).status_code == 200
        assert (await client.get(url, headers=admin)).status_code == 200
    assert (await client.get(f"images/{world['books'][0]['photo']['id']}")).status_code == 200
    assert (
        await client.get(
            f"images/{world['books'][0]['photo']['id']}",
            headers={"Authorization": "Bearer invalid"},
        )
    ).status_code == 401
    assert (
        await client.post(
            "images", headers=reader, data={"purpose": "point_photo"}, files={"file": ("x", b"bad")}
        )
    ).status_code == 403
    assert (
        await client.post(
            "admin/books",
            headers=admin,
            json={
                "title": "Книга",
                "author": "Автор",
                "photo_id": shelf["id"],
            },
        )
    ).json()["code"] == "INVALID_IMAGE_PURPOSE"
    created = await client.post(
        "admin/books",
        headers=admin,
        json={
            "title": "Книга",
            "author": "Автор",
            "photo_id": book["id"],
        },
    )
    assert created.status_code == 201
    assert (await client.get(f"images/{book['id']}")).status_code == 200
    for data, code in ((b"not an image", 415), (b"x" * 10485761, 413)):
        assert (
            await client.post(
                "images",
                headers=reader,
                data={"purpose": "book_photo"},
                files={"file": ("x.jpg", data, "image/jpeg")},
            )
        ).status_code == code


async def test_new_book_shelf_photo_and_reference_rules(world):
    client, admin, reader = world["client"], world["admin"], world["reader"]
    brought = await report(world, "book_brought")
    assert brought["status"] == "pending"
    assert (
        await client.post(
            "reports",
            headers=report_headers(reader),
            json={
                "type": "book_taken",
                "point_id": world["point"]["id"],
                "book_id": world["books"][0]["id"],
            },
        )
    ).json()["code"] == "INVALID_REFERENCE"
    image = await upload(client, reader)
    proposal = {
        "type": "new_book",
        "title": "Новая",
        "author": "Автор",
        "photo_id": image["id"],
        "point_id": world["point"]["id"],
    }
    response = await client.post("reports", headers=report_headers(reader), json=proposal)
    assert response.status_code == 201
    pending = response.json()
    assert pending["submission"] == proposal
    url = f"admin/reports/{pending['id']}/process"
    assert (
        await client.post(
            url,
            headers=report_headers(admin),
            json={
                "decision": "confirmed",
                "expected_version": 1,
            },
        )
    ).status_code == 422
    assert (
        await client.post(
            url,
            headers=report_headers(admin),
            json={
                "decision": "confirmed",
                "expected_version": 1,
                "catalog_book_id": world["books"][0]["id"],
                "inventory_updates": [
                    {"book_id": world["books"][0]["id"], "expected_version": 99, "quantity": 1}
                ],
            },
        )
    ).status_code == 409
    assert (
        await client.post(
            url,
            headers=report_headers(admin),
            json={
                "decision": "confirmed",
                "expected_version": 1,
                "catalog_book_id": world["books"][0]["id"],
            },
        )
    ).status_code == 200
    shelf = await upload(client, reader, "shelf_photo")
    pending = (
        await client.post(
            "reports",
            headers=report_headers(reader),
            json={
                "type": "shelf_photo",
                "point_id": world["point"]["id"],
                "photo_id": shelf["id"],
            },
        )
    ).json()
    assert (
        await client.post(
            f"admin/reports/{pending['id']}/process",
            headers=report_headers(admin),
            json={
                "decision": "confirmed",
                "expected_version": 1,
                "inventory_updates": [
                    {
                        "book_id": world["books"][0]["id"],
                        "expected_version": 0,
                        "quantity": 1,
                    }
                ],
            },
        )
    ).status_code == 200
    assert (await client.get(f"images/{shelf['id']}")).status_code == 404


async def test_pagination_and_filter_binding(world):
    client, admin = world["client"], world["admin"]
    first = (await client.get("books?limit=1")).json()
    assert first["next_cursor"]
    second = (await client.get("books", params={"limit": 1, "cursor": first["next_cursor"]})).json()
    assert first["items"][0]["id"] != second["items"][0]["id"] and second["next_cursor"] is None
    assert (await client.get("points", params={"cursor": first["next_cursor"]})).status_code == 400
    for _ in range(3):
        await report(world, "book_brought")
    first = (await client.get("admin/reports?limit=1", headers=admin)).json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    assert (
        await client.get(
            "admin/reports",
            headers=admin,
            params={
                "cursor": first["next_cursor"],
                "status": "processed",
            },
        )
    ).status_code == 400


async def test_rate_limiter_atomic_failure_and_replay(world):
    client, app, reader = world["client"], world["app"], world["reader"]
    app.state.settings.rate_reports = 1
    body = {
        "type": "book_brought",
        "point_id": world["point"]["id"],
        "book_id": world["books"][0]["id"],
    }
    headers = report_headers(reader)
    first = await client.post("reports", headers=headers, json=body)
    assert first.status_code == 201
    assert (await client.post("reports", headers=headers, json=body)).json() == first.json()
    limited = await client.post("reports", headers=report_headers(reader), json=body)
    assert limited.status_code == 429 and 1 <= int(limited.headers["Retry-After"]) <= 60
    # Independent group, user and IP keys; registration is atomic between workers.
    redis = app.state.limiter.redis
    group = str(uuid4())

    async def attempt():
        try:
            await app.state.limiter.check(group, "id", 3)
            return 200
        except Exception as exc:
            return exc.status

    results = await asyncio.gather(*(attempt() for _ in range(10)))
    assert results.count(200) == 3 and results.count(429) == 7
    assert await redis.ttl(f"rate:{group}:id") > 0
    original = app.state.limiter
    broken_redis = Redis.from_url("redis://127.0.0.1:1", socket_connect_timeout=0.1)
    broken = RateLimiter(broken_redis, 60)
    app.state.limiter = broken
    # ReportsService receives the limiter when constructing the request context.
    assert (await client.post("reports", headers=headers, json=body)).json() == first.json()
    assert (await client.post("reports", headers=report_headers(reader), json=body)).json()[
        "code"
    ] == "RATE_LIMITER_UNAVAILABLE"
    assert (await client.post("auth/yandex", json={"access_token": "x"})).status_code == 503
    assert (await client.post("auth/refresh", json={"refresh_token": "unknown"})).status_code == 503
    assert (
        await client.post(
            "images",
            headers=reader,
            data={"purpose": "book_photo"},
            files={"file": ("x.png", b"bad")},
        )
    ).status_code == 503
    assert (await client.get("books")).status_code == 200
    assert (await client.post("auth/logout", json={"refresh_token": "unknown"})).status_code == 204
    app.state.limiter = original
    await broken_redis.aclose()
    # Successful responses survive deletion of all Redis state.
    await redis.flushdb()
    assert (await client.post("reports", headers=headers, json=body)).json() == first.json()
    async with app.state.sessions() as db, db.begin():
        stored = await db.scalar(
            select(Idempotency).where(Idempotency.key == UUID(headers["Idempotency-Key"]))
        )
        stored.expires_at = now() - timedelta(seconds=1)
    assert (await client.post("reports", headers=headers, json=body)).json()["id"] != first.json()[
        "id"
    ]


async def test_sliding_window_uses_oldest_attempt_and_evicts_expired(api):
    _, app = api
    limiter = app.state.limiter
    group = str(uuid4())
    key = f"rate:{group}:reader"
    seconds, micros = await limiter.redis.time()
    timestamp = seconds * 1000 + micros // 1000
    await limiter.redis.zadd(key, {"old": timestamp - 55000, "recent": timestamp - 1000})
    from app.core.errors import BusinessError

    with pytest.raises(BusinessError) as error:
        await limiter.check(group, "reader", 2)
    assert error.value.code == "RATE_LIMITED"
    assert 1 <= error.value.retry_after <= 5
    await limiter.redis.zadd(key, {"old": timestamp - 60001})
    await limiter.check(group, "reader", 2)
    assert await limiter.redis.zcard(key) == 2
    assert await limiter.redis.zscore(key, "old") is None
    assert await limiter.redis.ttl(key) > 0
