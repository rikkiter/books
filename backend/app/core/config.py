from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://listai:listai@localhost:5432/listai"
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: SecretStr = SecretStr("local-listai")
    minio_secret_key: SecretStr = SecretStr("local-development-only")
    minio_secure: bool = False
    minio_bucket: str = "listai-images"
    yandex_client_ids: list[str] = []
    yandex_web_client_id: str = Field(
        "",
        validation_alias=AliasChoices(
            "YANDEX_WEB_CLIENT_ID", "VITE_YANDEX_CLIENT_ID", "yandex_web_client_id"
        ),
    )
    web_origin: str = "https://listai-dev.duckdns.org"
    csrf_secret: SecretStr = SecretStr("")
    csrf_ttl_seconds: int = Field(600, ge=1)
    external_timeout_seconds: float = Field(10, gt=0)
    access_ttl_seconds: int = Field(900, ge=1)
    refresh_ttl_seconds: int = Field(2592000, ge=1)
    idempotency_ttl_seconds: int = Field(86400, ge=86400)
    cursor_secret: SecretStr = SecretStr("local-development-cursor-secret-change-me")
    rate_window_seconds: int = Field(60, ge=1)
    rate_yandex: int = Field(20, ge=1)
    rate_refresh: int = Field(60, ge=1)
    rate_images: int = Field(10, ge=1)
    rate_reports: int = Field(20, ge=1)

    @field_validator("web_origin")
    @classmethod
    def exact_https_origin(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or any(character.isspace() for character in value)
        ):
            raise ValueError("WEB_ORIGIN должен быть точным HTTPS-origin без пути и параметров.")
        _ = parsed.port
        return value

    @field_validator("csrf_secret")
    @classmethod
    def strong_csrf_secret(cls, value: SecretStr) -> SecretStr:
        # An unset secret disables web authentication, without blocking the mobile API.
        if value.get_secret_value() and len(value.get_secret_value()) < 32:
            raise ValueError("CSRF_SECRET должен содержать не менее 32 символов.")
        return value
