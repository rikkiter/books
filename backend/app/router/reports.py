from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Request

from app.core.dependencies import Admin, Ctx, CurrentUser, Cursor, Limit
from app.schemas.common import Page, ReportType
from app.schemas.reports import ReportCreate, ReportProcess, ReportView

router = APIRouter()
IdempotencyKey = Annotated[UUID, Header(alias="Idempotency-Key")]


@router.post(
    "/reports",
    response_model=ReportView,
    response_model_exclude_unset=True,
    status_code=201,
    operation_id="createReport",
)
async def create(body: ReportCreate, user: CurrentUser, ctx: Ctx, key: IdempotencyKey):
    return await ctx.reports.create(body, user, key)


@router.get(
    "/admin/reports",
    response_model=Page[ReportView],
    response_model_exclude_unset=True,
    operation_id="listReports",
)
async def reports(
    user: Admin,
    ctx: Ctx,
    limit: Limit = 20,
    cursor: Cursor = None,
    status: Literal["pending", "processed"] = "pending",
    type: ReportType | None = None,
    point_id: UUID | None = None,
    book_id: UUID | None = None,
):
    return await ctx.reports.list(
        limit,
        cursor,
        {
            "status": status,
            "type": type,
            "point_id": point_id,
            "book_id": book_id,
        },
        user,
    )


@router.get(
    "/admin/reports/{report_id}",
    response_model=ReportView,
    response_model_exclude_unset=True,
    operation_id="getReport",
)
async def report(report_id: UUID, user: Admin, ctx: Ctx):
    return await ctx.reports.get(report_id, user)


@router.post(
    "/admin/reports/{report_id}/process",
    response_model=ReportView,
    response_model_exclude_unset=True,
    operation_id="processReport",
)
async def process(
    report_id: UUID,
    body: ReportProcess,
    user: Admin,
    ctx: Ctx,
    key: IdempotencyKey,
    request: Request,
):
    return await ctx.reports.process(report_id, body, user, key, request.url.path)
