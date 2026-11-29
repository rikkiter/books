from app.models.auth import User


class BusinessError(Exception):
    def __init__(
        self, code: str, message: str, status: int = 422, retry_after: int | None = None
    ) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after
        super().__init__(message)


def missing() -> BusinessError:
    return BusinessError("NOT_FOUND", "Ресурс не найден или недоступен.", 404)


def invalid_reference() -> BusinessError:
    return BusinessError("INVALID_REFERENCE", "Связанный ресурс не существует или недоступен.")


def version_conflict() -> BusinessError:
    return BusinessError(
        "VERSION_CONFLICT", "Версия изменилась. Получите актуальное состояние.", 409
    )


def require_admin(user: User) -> None:
    if user.role != "admin":
        raise BusinessError("FORBIDDEN", "Требуются права администратора.", 403)
