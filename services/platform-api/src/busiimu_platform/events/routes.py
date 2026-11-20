"""Read delivery status and the projection via independently authorized tenant routes."""

from uuid import UUID

from fastapi import APIRouter, Request

from busiimu_platform.events import service
from busiimu_platform.events.contracts import registry
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Writer
from busiimu_platform.workflow import Row, authorized, command, fetch, one

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["events"])


@router.get("/event-schemas")
async def schemas(organization_id: UUID, svc: Svc, user: Reader) -> Row:
    async with authorized(svc, user, organization_id, "events.read"):
        return registry.json_schema()


@router.get("/event-log")
async def event_log(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "events.read") as current:
        total = await one(
            current, "SELECT count(*) AS total FROM events.outbox WHERE tenant_id=:tenant"
        )
        items = await fetch(
            current,
            f"""SELECT {service.LOG_FIELDS} FROM events.outbox WHERE tenant_id=:tenant
            ORDER BY occurred_at DESC,id LIMIT :limit OFFSET :offset""",
            limit=limit,
            offset=offset,
        )
        return {"total": total["total"], "items": items, "limit": limit, "offset": offset}


@router.post("/event-log/{event_id}/redrives")
async def redrive(
    organization_id: UUID,
    event_id: UUID,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "events.redrive", write=True) as current:
        return await command(
            current,
            "events.outbox.redriven",
            key,
            {"event_id": str(event_id)},
            request.state.request_id,
            lambda: service.redrive(current, event_id),
        )


@router.get("/commercial-activity")
async def activity(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "events.read") as current:
        total = await one(
            current,
            "SELECT count(*) AS total FROM events.commercial_activity WHERE tenant_id=:tenant",
        )
        items = await fetch(
            current,
            f"""SELECT {service.ACTIVITY_FIELDS} FROM events.commercial_activity
            WHERE tenant_id=:tenant ORDER BY occurred_at DESC,id LIMIT :limit OFFSET :offset""",
            limit=limit,
            offset=offset,
        )
        return {"total": total["total"], "items": items, "limit": limit, "offset": offset}
