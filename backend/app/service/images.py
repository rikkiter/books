import io
import logging
import uuid
import warnings
from uuid import UUID

import anyio
from PIL import Image as PillowImage
from PIL import UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessError, missing, require_admin
from app.infrastructure.storage import ImageStorage
from app.models.auth import User
from app.models.base import now
from app.models.catalog import Image
from app.repository.catalog import CatalogRepository
from app.schemas.catalog import ImageView
from app.service.catalog import CatalogService

MAX_IMAGE_BYTES = 10485760
PillowImage.MAX_IMAGE_PIXELS = 25_000_000
logger = logging.getLogger(__name__)


def validate_image(data: bytes) -> str:
    if len(data) > MAX_IMAGE_BYTES:
        raise BusinessError("UPLOAD_TOO_LARGE", "Файл больше 10 MiB.", 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", PillowImage.DecompressionBombWarning)
            with PillowImage.open(io.BytesIO(data)) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("format")
                media_type = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[
                    image.format
                ]
                image.verify()
            with PillowImage.open(io.BytesIO(data)) as image:
                image.load()
        return media_type
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        PillowImage.DecompressionBombError,
        PillowImage.DecompressionBombWarning,
    ) as exc:
        raise BusinessError(
            "UNSUPPORTED_MEDIA_TYPE", "Нужен корректный JPEG, PNG или WebP.", 415
        ) from exc


class ImagesService:
    def __init__(self, db: AsyncSession, storage: ImageStorage) -> None:
        self.db = db
        self.repo = CatalogRepository(db)
        self.storage = storage

    async def upload(self, data: bytes, purpose: str, user: User) -> ImageView:
        if purpose == "point_photo":
            require_admin(user)
        media_type = await anyio.to_thread.run_sync(validate_image, data)
        key = uuid.uuid4().hex
        try:
            await self.storage.put(key, data, media_type)
            async with self.db.begin():
                image = Image(
                    owner_id=user.id,
                    purpose=purpose,
                    object_key=key,
                    media_type=media_type,
                    size_bytes=len(data),
                    uploaded_at=now(),
                )
                await self.repo.save(image)
                result = CatalogService.image_view(image)
            return result
        except BaseException:
            # Upload or commit can fail after the object was written. Clean up under
            # cancellation shielding, without replacing the original error.
            with anyio.CancelScope(shield=True):
                try:
                    await self.storage.remove(key)
                except Exception:
                    logger.error("Image cleanup failed for object %s", key)
            raise

    async def get(self, id: UUID, user: User | None) -> tuple[bytes, str]:
        async with self.db.begin():
            image = await self.repo.image(id)
            if image is None:
                raise missing()
            public = image.purpose != "shelf_photo" and await self.repo.image_public(id)
            if not public and not (user and (user.id == image.owner_id or user.role == "admin")):
                raise missing()
            key, media_type = image.object_key, image.media_type
        return await self.storage.get(key), media_type
