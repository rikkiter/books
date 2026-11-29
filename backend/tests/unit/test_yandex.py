import httpx
import pytest

from app.core.errors import BusinessError
from app.infrastructure.yandex import YandexClient

pytestmark = pytest.mark.anyio


async def test_yandex_uses_header_and_string_identity_without_email():
    def handle(request):
        assert request.url == "https://login.yandex.ru/info?format=json"
        assert request.headers["Authorization"] == "OAuth sdk-token"
        return httpx.Response(
            200, json={"id": "000123", "client_id": "mobile", "login": "Читатель"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        assert await YandexClient(http, ["mobile"]).identity("sdk-token") == ("000123", "Читатель")


@pytest.mark.parametrize(
    "status,data,code",
    [
        (401, {}, "INVALID_PROVIDER_TOKEN"),
        (503, {}, "IDENTITY_PROVIDER_UNAVAILABLE"),
        (200, {"id": "1", "client_id": "foreign"}, "PROVIDER_CLIENT_MISMATCH"),
        (200, {"id": 123, "client_id": "mobile"}, "INVALID_PROVIDER_TOKEN"),
        (200, {"id": "", "client_id": "mobile"}, "INVALID_PROVIDER_TOKEN"),
        (200, [], "IDENTITY_PROVIDER_UNAVAILABLE"),
    ],
)
async def test_invalid_provider_responses(status, data, code):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, json=data),
        )
    ) as http:
        with pytest.raises(BusinessError) as error:
            await YandexClient(http, ["mobile"]).identity("sdk-token")
        assert error.value.code == code


async def test_missing_configuration_and_timeout_fail_closed():
    def timeout(request):
        raise httpx.ReadTimeout("timeout")

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
        for clients in ([], ["mobile"]):
            with pytest.raises(BusinessError) as error:
                await YandexClient(http, clients).identity("sdk-token")
            assert error.value.code == "IDENTITY_PROVIDER_UNAVAILABLE"
