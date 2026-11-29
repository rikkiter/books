import os
import sys

import anyio
import pytest

from tests.integration.conftest import TEST_DATABASE, login

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_first_admin_command_requires_an_existing_yandex_identity(api):
    client, _ = api
    header, _ = await login(client, "cli-test-user")
    assert (await client.get("me", headers=header)).json()["role"] == "user"
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE}
    result = await anyio.run_process(
        [sys.executable, "-m", "app.cli", "grant-admin", "--yandex-id", "cli-test-user"],
        env=env,
    )
    assert result.returncode == 0
    assert (await client.get("me", headers=header)).json()["role"] == "admin"
    result = await anyio.run_process(
        [sys.executable, "-m", "app.cli", "grant-admin", "--yandex-id", "unknown"],
        env=env,
        check=False,
    )
    assert result.returncode != 0
