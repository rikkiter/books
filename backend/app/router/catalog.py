from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.dependencies import Admin, Ctx, Cursor, Limit
from app.schemas.catalog import (
    BookAtPoint,
    BookCreate,
    BookPlacement,
    BookUpdate,
    BookView,
    PointCreate,
    PointUpdate,
    PointView,
)
from app.schemas.common import InventoryState, InventoryUpdate, Page, PointStatus

router = APIRouter()


@router.get("/points", response_model=Page[PointView], operation_id="listPoints")
async def points(
    ctx: Ctx, limit: Limit = 20, cursor: Cursor = None, status: PointStatus | None = None
):
    return await ctx.catalog.list_catalog("points", limit, cursor, status)


@router.get("/points/{point_id}", response_model=PointView, operation_id="getPoint")
async def point(point_id: UUID, ctx: Ctx):
    return await ctx.catalog.get_point(point_id)


@router.get("/books", response_model=Page[BookView], operation_id="listBooks")
async def books(ctx: Ctx, limit: Limit = 20, cursor: Cursor = None):
    return await ctx.catalog.list_catalog("books", limit, cursor)


@router.get("/books/{book_id}", response_model=BookView, operation_id="getBook")
async def book(book_id: UUID, ctx: Ctx):
    return await ctx.catalog.get_book(book_id)


@router.get(
    "/points/{point_id}/books", response_model=Page[BookAtPoint], operation_id="listPointBooks"
)
async def point_books(
    point_id: UUID,
    ctx: Ctx,
    limit: Limit = 20,
    cursor: Cursor = None,
    available_only: bool = True,
):
    return await ctx.catalog.list_inventory(
        f"/points/{point_id}/books",
        limit,
        cursor,
        point_id=point_id,
        available=available_only,
    )


@router.get(
    "/points/{point_id}/books/{book_id}", response_model=BookAtPoint, operation_id="getBookAtPoint"
)
async def point_book(point_id: UUID, book_id: UUID, ctx: Ctx):
    return await ctx.catalog.get_stock(point_id, book_id)


@router.get(
    "/books/{book_id}/points", response_model=Page[BookPlacement], operation_id="listBookPlacements"
)
async def placements(
    book_id: UUID,
    ctx: Ctx,
    limit: Limit = 20,
    cursor: Cursor = None,
    available_only: bool = True,
):
    return await ctx.catalog.list_inventory(
        f"/books/{book_id}/points",
        limit,
        cursor,
        book_id=book_id,
        available=available_only,
    )


@router.post("/admin/points", response_model=PointView, status_code=201, operation_id="createPoint")
async def create_point(body: PointCreate, user: Admin, ctx: Ctx):
    return await ctx.catalog.save_point(body, user)


@router.put("/admin/points/{point_id}", response_model=PointView, operation_id="updatePoint")
async def update_point(point_id: UUID, body: PointUpdate, user: Admin, ctx: Ctx):
    return await ctx.catalog.save_point(body, user, point_id)


@router.post("/admin/books", response_model=BookView, status_code=201, operation_id="createBook")
async def create_book(body: BookCreate, user: Admin, ctx: Ctx):
    return await ctx.catalog.save_book(body, user)


@router.put("/admin/books/{book_id}", response_model=BookView, operation_id="updateBook")
async def update_book(book_id: UUID, body: BookUpdate, user: Admin, ctx: Ctx):
    return await ctx.catalog.save_book(body, user, book_id)


@router.delete("/admin/books/{book_id}", status_code=204, operation_id="deleteBook")
async def delete_book(
    book_id: UUID,
    expected_version: Annotated[int, Query(ge=1)],
    user: Admin,
    ctx: Ctx,
):
    await ctx.catalog.delete_book(book_id, expected_version, user)
    return Response(status_code=204)


@router.get(
    "/admin/points/{point_id}/books",
    response_model=Page[BookAtPoint],
    operation_id="listPointInventory",
)
async def inventory(
    point_id: UUID, user: Admin, ctx: Ctx, limit: Limit = 20, cursor: Cursor = None
):
    return await ctx.catalog.list_inventory(
        f"/admin/points/{point_id}/books",
        limit,
        cursor,
        point_id=point_id,
        available=False,
    )


@router.put(
    "/admin/points/{point_id}/books/{book_id}",
    response_model=InventoryState,
    operation_id="verifyPointBook",
)
async def verify(
    point_id: UUID,
    book_id: UUID,
    body: InventoryUpdate,
    user: Admin,
    ctx: Ctx,
    response: Response,
):
    result, created = await ctx.catalog.verify(point_id, book_id, body, user)
    response.status_code = 201 if created else 200
    return result
