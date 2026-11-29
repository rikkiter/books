import os
import re
import subprocess
from pathlib import Path

import httpx
import pytest
import yaml
from asgi_lifespan import LifespanManager
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import text

from app.core.config import Settings
from app.infrastructure.yandex import YandexClient
from app.main import create_app

# Endpoints always stay on loopback with dedicated test credentials/database.
# An offset isolates concurrent test runs without accepting a developer's DATABASE_URL.
TEST_PORT_OFFSET = int(os.getenv("LISTAI_TEST_PORT_OFFSET", "0"))
if not 0 <= TEST_PORT_OFFSET <= 1000:
    raise ValueError("LISTAI_TEST_PORT_OFFSET must be between 0 and 1000")
TEST_DATABASE = (
    f"postgresql+asyncpg://listai_test:listai_test@127.0.0.1:{55432 + TEST_PORT_OFFSET}/listai_test"
)
SPEC = yaml.safe_load((Path(__file__).resolve().parents[3] / "docs/openapi.yaml").read_text())


@pytest.fixture(scope="session")
def migrated():
    if os.getenv("RUN_INTEGRATION") != "1":
        pytest.skip("Use RUN_INTEGRATION=1 with compose.test.yaml")
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE}
    subprocess.run(["alembic", "upgrade", "head"], check=True, env=env)


@pytest.fixture
async def api(migrated):
    config = Settings(
        _env_file=None,
        database_url=TEST_DATABASE,
        redis_url=f"redis://127.0.0.1:{56379 + TEST_PORT_OFFSET}/0",
        minio_endpoint=f"127.0.0.1:{59000 + TEST_PORT_OFFSET}",
        minio_access_key="listai-test",
        minio_secret_key="listai-test-password",
        minio_bucket="listai-test",
        yandex_client_ids=["test-mobile"],
        rate_yandex=1000,
        rate_refresh=1000,
        rate_images=1000,
        rate_reports=1000,
    )
    app = create_app(config)
    spec = SPEC

    async def validate_response(response):
        await response.aread()
        path = response.request.url.path.removeprefix("/api/v1")
        for template, methods in spec["paths"].items():
            if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path):
                operation = methods.get(response.request.method.lower())
                if operation is None:
                    continue
                responses = operation["responses"]
                assert str(response.status_code) in responses or response.status_code >= 500, (
                    path,
                    response.status_code,
                    response.text,
                )
                declared = responses.get(str(response.status_code), responses.get("default"))
                if "$ref" in declared:
                    declared = spec["components"]["responses"][declared["$ref"].rsplit("/", 1)[-1]]
                if response.status_code == 204:
                    assert not response.content
                elif response.headers.get("content-type", "").startswith("application/json"):
                    schema = declared["content"]["application/json"]["schema"]
                    Draft202012Validator(
                        {"components": spec["components"], **schema},
                        format_checker=FormatChecker(),
                    ).validate(response.json())
                return

    def yandex(request):
        token = request.headers["Authorization"].removeprefix("OAuth ")
        if token == "invalid":
            return httpx.Response(401)
        return httpx.Response(
            200,
            json={
                "id": token,
                "client_id": "test-mobile",
                "display_name": token,
            },
        )

    async with LifespanManager(app):
        async with app.state.sessions() as db, db.begin():
            await db.execute(
                text(
                    "TRUNCATE users, sessions, access_tokens, refresh_tokens, images, books, "
                    "points, inventory, reports, idempotency, web_login_contexts, "
                    "web_oauth_attempts CASCADE",
                )
            )
        await app.state.limiter.redis.flushdb()
        async with httpx.AsyncClient(transport=httpx.MockTransport(yandex)) as provider:
            app.state.yandex = YandexClient(provider, config.yandex_client_ids)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test/api/v1/",
                event_hooks={"response": [validate_response]},
            ) as client:
                yield client, app


async def login(client, name="reader"):
    response = await client.post("auth/yandex", json={"access_token": name})
    assert response.status_code == 200, response.text
    pair = response.json()
    return {"Authorization": f"Bearer {pair['access_token']}"}, pair


async def upload(client, headers, purpose="book_photo"):
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buffer, "PNG")
    response = await client.post(
        "images",
        headers=headers,
        data={"purpose": purpose},
        files={"file": ("../untrusted.jpg", buffer.getvalue(), "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["media_type"] == "image/png"
    return response.json()


@pytest.fixture
async def world(api):
    client, app = api
    admin, pair = await login(client, "administrator")
    async with app.state.sessions() as db, db.begin():
        await db.execute(
            text("UPDATE users SET role='admin' WHERE id=:id"), {"id": pair["user"]["id"]}
        )
    reader, _ = await login(client)
    point_body = {
        "name": "Тестовая точка",
        "address": "Тестовый адрес",
        "location_description": "Шкаф",
        "opening_hours": "Ежедневно",
        "status": "active",
        "landmark": "У входа",
        "photo_id": None,
    }
    point = (await client.post("admin/points", json=point_body, headers=admin)).json()
    books = []
    for title in ("Первая", "Вторая"):
        image = await upload(client, admin)
        response = await client.post(
            "admin/books",
            json={
                "title": title,
                "author": "Автор",
                "photo_id": image["id"],
            },
            headers=admin,
        )
        assert response.status_code == 201
        books.append(response.json())
    yield {
        "client": client,
        "app": app,
        "admin": admin,
        "reader": reader,
        "point": point,
        "point_body": point_body,
        "books": books,
    }
