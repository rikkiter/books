import io

import anyio
import urllib3
from minio import Minio
from minio.error import S3Error

from app.core.config import Settings
from app.core.errors import BusinessError


class ImageStorage:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.minio_bucket
        self.http = urllib3.PoolManager(
            timeout=urllib3.Timeout(total=settings.external_timeout_seconds),
            retries=False,
        )
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key.get_secret_value(),
            secret_key=settings.minio_secret_key.get_secret_value(),
            secure=settings.minio_secure,
            http_client=self.http,
        )

    def _put(self, key: str, data: bytes, media_type: str) -> None:
        if not self.client.bucket_exists(self.bucket):
            try:
                self.client.make_bucket(self.bucket)
            except S3Error as exc:
                if exc.code not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                    raise
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), media_type)

    async def put(self, key: str, data: bytes, media_type: str) -> None:
        try:
            await anyio.to_thread.run_sync(self._put, key, data, media_type)
        except (S3Error, urllib3.exceptions.HTTPError, OSError) as exc:
            raise BusinessError("INTERNAL_ERROR", "Хранилище изображений недоступно.", 500) from exc

    def _get(self, key: str) -> bytes:
        response = self.client.get_object(self.bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    async def get(self, key: str) -> bytes:
        try:
            return await anyio.to_thread.run_sync(self._get, key)
        except (S3Error, urllib3.exceptions.HTTPError, OSError) as exc:
            raise BusinessError("INTERNAL_ERROR", "Не удалось получить изображение.", 500) from exc

    async def remove(self, key: str) -> None:
        await anyio.to_thread.run_sync(self.client.remove_object, self.bucket, key)

    async def close(self) -> None:
        await anyio.to_thread.run_sync(self.http.clear)
