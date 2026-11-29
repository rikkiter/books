from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import TypeAdapter, ValidationError
from starlette.datastructures import UploadFile

from app.core.dependencies import Ctx, CurrentUser, OptionalUser
from app.core.errors import BusinessError
from app.schemas.catalog import ImageView
from app.schemas.common import Purpose
from app.service.images import MAX_IMAGE_BYTES

router = APIRouter()


@router.post("/images", response_model=ImageView, status_code=201, operation_id="uploadImage")
async def upload(request: Request, user: CurrentUser, ctx: Ctx):
    await request.app.state.limiter.check(
        "images", str(user.id), request.app.state.settings.rate_images
    )
    async with request.form(max_files=1, max_fields=1, max_part_size=1024) as form:
        if set(form) != {"purpose", "file"} or len(form.multi_items()) != 2:
            raise BusinessError("VALIDATION_ERROR", "Нужны только purpose и один file.")
        try:
            purpose = TypeAdapter(Purpose).validate_python(form["purpose"])
        except ValidationError as exc:
            raise BusinessError("VALIDATION_ERROR", "Некорректное назначение файла.") from exc
        file = form["file"]
        if not isinstance(file, UploadFile):
            raise BusinessError("VALIDATION_ERROR", "Поле file должно содержать файл.")
        data = await file.read(MAX_IMAGE_BYTES + 1)
        return await ctx.images.upload(data, purpose, user)


@router.get("/images/{image_id}", operation_id="getImage")
async def get_image(image_id: UUID, user: OptionalUser, ctx: Ctx):
    data, media_type = await ctx.images.get(image_id, user)
    return Response(data, media_type=media_type, headers={"Cache-Control": "no-store"})
