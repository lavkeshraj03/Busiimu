"""Sales HTTP routes and explicit handoffs to the Inventory application interface."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response

from busiimu_platform.authorization.service import check
from busiimu_platform.events import service as events
from busiimu_platform.identity.routes import Body
from busiimu_platform.inventory import service as inventory
from busiimu_platform.sales import service
from busiimu_platform.security import require
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Version, Writer
from busiimu_platform.workflow import Row, authorized, command, list_records

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["sales"])


class Reservation(Body):
    warehouse_id: UUID


@router.get("/quotations")
async def quotations(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.read") as current:
        page = await list_records(current, "sales.quotations", service.QUOTES, limit, offset)
        for item in page["items"]:
            item["amount"] = service.amount_string(item["amount"], item["minor_units"])
        return page


@router.post("/quotations", status_code=201)
async def create_quote(
    organization_id: UUID,
    body: service.NewQuote,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.write", write=True) as current:
        return await command(
            current,
            "sales.quotation.created",
            key,
            body.model_dump(mode="json"),
            request.state.request_id,
            lambda: service.create_quote(current, body),
        )


@router.get("/quotations/{quote_id}")
async def get_quote(organization_id: UUID, quote_id: UUID, svc: Svc, user: Reader) -> Row:
    async with authorized(svc, user, organization_id, "sales.read") as current:
        return service.public_quote(await service.quotation(current, quote_id))


@router.post("/quotations/{quote_id}/orders", status_code=201)
async def confirm_quote(
    organization_id: UUID,
    quote_id: UUID,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.write", write=True) as current:
        check(current.role, "crm.write")
        return await command(
            current,
            "sales.order.confirmed",
            key,
            {"quotation_id": str(quote_id)},
            request.state.request_id,
            lambda: service.confirm_quote(current, quote_id, request.state.request_id),
        )


@router.get("/sales-orders")
async def orders(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.read") as current:
        return await list_records(current, "sales.orders", service.ORDERS, limit, offset)


@router.get("/sales-orders/{order_id}")
async def get_order(
    organization_id: UUID,
    order_id: UUID,
    svc: Svc,
    user: Reader,
    response: Response,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.read") as current:
        record = await service.order(current, order_id)
        quote = await service.quotation(current, record["quotation_id"])
        response.headers["ETag"] = f'"{record["version"]}"'
        return {**record, "quotation": service.public_quote(quote)}


@router.post("/sales-orders/{order_id}/reservations")
async def reserve(
    organization_id: UUID,
    order_id: UUID,
    body: Reservation,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
    version: Version,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.write", write=True) as current:
        check(current.role, "inventory.write")
        expected = int(version[1:-1])

        async def apply() -> Row:
            record = await service.order(current, order_id)
            require(record["version"] == expected, 409, "Order changed; reload and retry")
            require(record["state"] == "confirmed", 409, "Order cannot be reserved")
            quote = await service.quotation(current, record["quotation_id"])
            identifier = await inventory.reserve(current, order_id, body.warehouse_id, quote)
            return {
                **await service.set_state(current, record, "reserved"),
                "reservation_id": identifier,
            }

        return await command(
            current,
            "sales.order.reserved",
            key,
            {
                "order_id": str(order_id),
                "warehouse_id": str(body.warehouse_id),
                "version": expected,
            },
            request.state.request_id,
            apply,
        )


@router.post("/sales-orders/{order_id}/fulfillment/{action}")
async def fulfill(
    organization_id: UUID,
    order_id: UUID,
    action: Literal["ship", "release"],
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
    version: Version,
) -> Row:
    async with authorized(svc, user, organization_id, "sales.write", write=True) as current:
        check(current.role, "inventory.write")
        expected = int(version[1:-1])
        ship = action == "ship"

        async def apply() -> Row:
            record = await service.order(current, order_id)
            require(record["version"] == expected, 409, "Order changed; reload and retry")
            require(record["state"] == "reserved", 409, "Order requires an active reservation")
            identifier = await inventory.finish(current, order_id, ship=ship)
            state = "shipped" if ship else "confirmed"
            if ship:
                await events.append(
                    current, "sales.order.shipped", order_id, request.state.request_id
                )
            return {**await service.set_state(current, record, state), "reservation_id": identifier}

        return await command(
            current,
            "sales.order.shipped" if ship else "sales.order.released",
            key,
            {"order_id": str(order_id), "version": expected},
            request.state.request_id,
            apply,
        )
