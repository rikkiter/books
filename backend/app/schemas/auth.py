from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import Name, Schema

Token = Annotated[str, Field(min_length=1, max_length=8192)]


class YandexLoginRequest(Schema):
    access_token: Token


class RefreshTokenRequest(Schema):
    refresh_token: Token


class UserView(Schema):
    id: UUID
    display_name: Name
    role: Literal["user", "admin"]


class TokenPair(Schema):
    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    refresh_expires_in: int
    user: UserView


class WebCsrfResponse(Schema):
    csrf_token: Annotated[str, Field(min_length=32, max_length=2048)]
    expires_in: Annotated[int, Field(ge=1)]


class WebSession(Schema):
    user: UserView
    csrf_token: Annotated[str, Field(min_length=32, max_length=2048)]
    csrf_expires_in: Annotated[int, Field(ge=1)]
    expires_in: Annotated[int, Field(ge=1)]
    refresh_expires_in: Annotated[int, Field(ge=1)]


class WebOAuthStart(Schema):
    authorization_url: str
    attempt_id: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    expires_in: Annotated[int, Field(ge=1)]
