import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.core.errors import BusinessError


def error_response(scope, code, message, status, details=None, retry_after=None):
    body = {
        "code": code,
        "message": message,
        "request_id": scope.get("request_id", uuid.uuid4().hex),
    }
    if details is not None:
        body["details"] = details
    headers = {"Cache-Control": "no-store"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(body, status_code=status, headers=headers)


async def business_error(request: Request, exc: BusinessError):
    return error_response(
        request.scope, exc.code, exc.message, exc.status, retry_after=exc.retry_after
    )


async def validation_error(request: Request, exc: RequestValidationError):
    if any(error["type"] == "json_invalid" for error in exc.errors()):
        return error_response(request.scope, "BAD_REQUEST", "Некорректный JSON.", 400)
    details = [
        {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
        for error in exc.errors()
    ]
    return error_response(request.scope, "VALIDATION_ERROR", "Ошибка полей запроса.", 422, details)


async def http_error(request: Request, exc: HTTPException):
    code = {400: "BAD_REQUEST", 404: "NOT_FOUND", 413: "UPLOAD_TOO_LARGE"}.get(
        exc.status_code,
        "BAD_REQUEST",
    )
    return error_response(request.scope, code, "Некорректный запрос или путь.", exc.status_code)


async def unexpected_error(request: Request, exc: Exception):
    return error_response(request.scope, "INTERNAL_ERROR", "Внутренняя ошибка.", 500)


class RequestPolicy:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        scope["request_id"] = uuid.uuid4().hex
        path = scope["path"]
        headers = dict(scope["headers"])
        content_type = headers.get(b"content-type", b"").decode().split(";", 1)[0].strip().lower()
        if (
            scope["method"] in {"POST", "PUT"}
            and path.startswith("/api/v1/")
            and path
            not in {
                "/api/v1/auth/web/refresh",
                "/api/v1/auth/web/logout",
                "/api/v1/auth/web/oauth/start",
            }
        ):
            expected = "multipart/form-data" if path == "/api/v1/images" else "application/json"
            if content_type != expected:
                return await error_response(
                    scope,
                    "UNSUPPORTED_MEDIA_TYPE",
                    "Неподдерживаемый формат тела.",
                    415,
                )(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            # Bound multipart framing too; the actual 10 MiB file limit is checked separately.
            if path == "/api/v1/images" and received > 12 * 1024 * 1024:
                raise BusinessError("UPLOAD_TOO_LARGE", "Слишком большой запрос.", 413)
            return message

        async def response_send(message):
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers.append((b"x-request-id", scope["request_id"].encode()))
                if (
                    path.startswith(("/api/v1/auth/", "/api/v1/admin/", "/api/v1/images"))
                    or path == "/api/v1/me"
                ):
                    response_headers = [
                        (k, v) for k, v in response_headers if k.lower() != b"cache-control"
                    ]
                    response_headers.append((b"cache-control", b"no-store"))
                message["headers"] = response_headers
            await send(message)

        await self.app(scope, limited_receive, response_send)
