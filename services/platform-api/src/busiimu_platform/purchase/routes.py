"""Tenant-scoped purchase orders and receipt commands."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response

from busiimu_platform.authorization.service import check
from busiimu_platform.purchase import service
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Version, Writer
from busiimu_platform.workflow import Row, authorized, command, list_records

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["purchase"])
tables = ("purchase.orders", "purchase.order_lines", "purchase.receipts", "purchase.receipt_lines")


@router.get("/purchase-orders")
async def orders(
    organization_id: UUID, svc: Svc, user: Reader, limit: Limit = 25, offset: Offset = 0
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.read") as current:
        page = await list_records(current, "purchase.orders", service.ORDER_COLUMNS, limit, offset)
        page["items"] = [service.public_order(item) for item in page["items"]]
        return page


@router.post("/purchase-orders", status_code=201)
async def create(
    organization_id: UUID,
    body: service.NewOrder,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.write", write=True) as current:
        return await command(
            current,
            "purchase.order.created",
            key,
            body.model_dump(mode="json"),
            request.state.request_id,
            lambda: service.create(current, body),
        )


@router.get("/purchase-orders/{order_id}")
async def detail(
    organization_id: UUID, order_id: UUID, response: Response, svc: Svc, user: Reader
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.read") as current:
        record = await service.order(current, order_id)
        response.headers["ETag"] = f'"{record["version"]}"'
        return await service.detail(current, record)


@router.post("/purchase-orders/{order_id}/transitions/{action}")
async def transition(
    organization_id: UUID,
    order_id: UUID,
    action: Literal["confirm", "cancel"],
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
    version: Version,
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.write", write=True) as current:
        expected = int(version[1:-1])
        apply, event = (
            (service.confirm, "purchase.order.confirmed")
            if action == "confirm"
            else (service.cancel, "purchase.order.cancelled")
        )
        return await command(
            current,
            event,
            key,
            {"order_id": str(order_id), "version": expected},
            request.state.request_id,
            lambda: apply(current, order_id, expected),
        )


@router.post("/purchase-orders/{order_id}/receipts", status_code=201)
async def receive(
    organization_id: UUID,
    order_id: UUID,
    body: service.NewReceipt,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
    version: Version,
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.write", write=True) as current:
        check(current.role, "inventory.write")
        expected = int(version[1:-1])
        return await command(
            current,
            "purchase.receipt.posted",
            key,
            {"order_id": str(order_id), "version": expected, **body.model_dump(mode="json")},
            request.state.request_id,
            lambda: service.receive(current, order_id, expected, body, request.state.request_id),
        )


@router.get("/purchase-orders/{order_id}/receipts")
async def receipts(
    organization_id: UUID,
    order_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.read") as current:
        return await service.receipts(current, order_id, limit, offset)


@router.get("/purchase-orders/{order_id}/receipts/{receipt_id}")
async def receipt(
    organization_id: UUID, order_id: UUID, receipt_id: UUID, svc: Svc, user: Reader
) -> Row:
    async with authorized(svc, user, organization_id, "purchase.read") as current:
        return await service.receipt_detail(current, order_id, receipt_id)
