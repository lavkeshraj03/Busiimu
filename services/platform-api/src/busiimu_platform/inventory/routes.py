"""Inventory HTTP entry points for receipts, levels and movement history."""

from uuid import UUID

from fastapi import APIRouter, Request

from busiimu_platform.inventory import service
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Writer
from busiimu_platform.workflow import Row, authorized, command

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["inventory"])


@router.post("/stock-receipts", status_code=201)
async def receive(
    organization_id: UUID,
    body: service.StockReceipt,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "inventory.write", write=True) as current:
        return await command(
            current,
            "inventory.stock.received",
            key,
            body.model_dump(mode="json"),
            request.state.request_id,
            lambda: service.receive(current, body),
        )


@router.get("/warehouses/{warehouse_id}/stock/{variant_id}")
async def stock(
    organization_id: UUID,
    warehouse_id: UUID,
    variant_id: UUID,
    svc: Svc,
    user: Reader,
) -> Row:
    async with authorized(svc, user, organization_id, "inventory.read") as current:
        return await service.stock(current, warehouse_id, variant_id)


@router.get("/stock-movements")
async def movements(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "inventory.read") as current:
        return await service.movement_page(current, limit, offset)
