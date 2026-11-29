import httpx

from app.core.errors import BusinessError


class YandexClient:
    def __init__(self, http: httpx.AsyncClient, client_ids: list[str]) -> None:
        self.http = http
        self.client_ids = client_ids

    async def identity(self, token: str, expected_client_id: str | None = None) -> tuple[str, str]:
        unavailable = BusinessError(
            "IDENTITY_PROVIDER_UNAVAILABLE", "Не удалось проверить вход через Яндекс ID.", 503
        )
        if not self.client_ids:
            raise unavailable
        # SDK JWT is not an OAuth token in this contract.
        if token.count(".") == 2:
            raise BusinessError("INVALID_PROVIDER_TOKEN", "Нужен OAuth-токен Яндекса.", 400)
        try:
            response = await self.http.get(
                "https://login.yandex.ru/info",
                params={"format": "json"},
                headers={"Authorization": f"OAuth {token}"},
            )
            if response.status_code in (400, 401, 403):
                raise BusinessError("INVALID_PROVIDER_TOKEN", "Токен Яндекса недействителен.", 400)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
        except (httpx.HTTPError, ValueError) as exc:
            raise unavailable from exc
        provider_id = data.get("id")
        if not isinstance(provider_id, str) or not provider_id.strip() or len(provider_id) > 255:
            raise BusinessError("INVALID_PROVIDER_TOKEN", "Некорректный ID Яндекса.", 400)
        if data.get("client_id") not in self.client_ids or (
            expected_client_id is not None and data.get("client_id") != expected_client_id
        ):
            raise BusinessError("PROVIDER_CLIENT_MISMATCH", "Токен выдан другому приложению.", 400)
        name = data.get("display_name") or data.get("real_name") or data.get("login")
        name = name.strip() if isinstance(name, str) else ""
        return provider_id, (name or "Читатель")[:200]

    async def oauth_identity(self, code: str, verifier: str, client_id: str) -> tuple[str, str]:
        unavailable = BusinessError(
            "IDENTITY_PROVIDER_UNAVAILABLE", "Не удалось завершить вход через Яндекс ID.", 503
        )
        if not client_id or client_id not in self.client_ids:
            raise unavailable
        try:
            response = await self.http.post(
                "https://oauth.yandex.ru/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": client_id,
                    "code_verifier": verifier,
                },
            )
            if response.status_code == 400:
                error = response.json().get("error")
                if error in {"invalid_grant", "bad_verification_code"}:
                    raise BusinessError("INVALID_OAUTH_CODE", "Код входа недействителен.", 400)
                raise unavailable
            response.raise_for_status()
            data = response.json()
            token = data.get("access_token")
            if (
                not isinstance(token, str)
                or not 1 <= len(token) <= 8192
                or data.get("token_type", "").lower() != "bearer"
            ):
                raise ValueError
        except (httpx.HTTPError, ValueError, AttributeError, TypeError) as exc:
            raise unavailable from exc
        # No provider credentials are persisted or returned to JavaScript.
        return await self.identity(token, expected_client_id=client_id)
