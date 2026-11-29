import base64
import hashlib
import hmac
import json
from datetime import datetime
from uuid import UUID

from app.core.errors import BusinessError


class CursorCodec:
    def __init__(self, secret: str) -> None:
        self.secret = secret.encode()

    def encode(self, scope: str, position: list[str]) -> str:
        body = json.dumps([scope, position], separators=(",", ":")).encode()
        signed = hmac.digest(self.secret, body, hashlib.sha256) + body
        return base64.urlsafe_b64encode(signed).decode().rstrip("=")

    def decode(
        self, cursor: str | None, scope: str, dated: bool = False
    ) -> tuple[datetime, UUID] | tuple[UUID] | None:
        if cursor is None:
            return None
        try:
            signed = base64.b64decode(
                cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True
            )
            signature, body = signed[:32], signed[32:]
            if not hmac.compare_digest(signature, hmac.digest(self.secret, body, hashlib.sha256)):
                raise ValueError
            stored_scope, position = json.loads(body)
            if stored_scope != scope:
                raise ValueError
            if dated:
                date = datetime.fromisoformat(position[0])
                if date.tzinfo is None or len(position) != 2:
                    raise ValueError
                return date, UUID(position[1])
            if len(position) != 1:
                raise ValueError
            return (UUID(position[0]),)
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            raise BusinessError(
                "INVALID_CURSOR", "Курсор недействителен для этого списка.", 400
            ) from exc


def list_scope(path: str, filters: dict) -> str:
    return path + ":" + json.dumps(filters, sort_keys=True, default=str, separators=(",", ":"))
