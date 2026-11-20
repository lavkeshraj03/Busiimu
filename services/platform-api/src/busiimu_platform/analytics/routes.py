"""Tenant-authorized reporting over the commercial activity projection."""

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter

from busiimu_platform.events.service import daily_activity
from busiimu_platform.security import require
from busiimu_platform.tenant_http import Reader, Svc
from busiimu_platform.workflow import Row, authorized

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/analytics", tags=["analytics"])


@router.get("/commercial-daily")
async def commercial_daily(
    organization_id: UUID,
    from_date: date,
    to_date: date,
    svc: Svc,
    user: Reader,
) -> Row:
    span = (to_date - from_date).days + 1
    require(1 <= span <= 90, 422, "Select an inclusive range of 1 to 90 UTC days")
    async with authorized(svc, user, organization_id, "events.read") as current:
        rows = await daily_activity(
            current,
            datetime.combine(from_date, time.min, UTC),
            datetime.combine(to_date, time.max, UTC),
        )
    per_day = {row["day"]: row for row in rows}
    items = []
    for index in range(span):
        day = from_date + timedelta(days=index)
        counts = per_day.get(day, {})
        items.append(
            {
                "day": day,
                "orders_shipped": counts.get("orders_shipped", 0),
                "invoices_posted": counts.get("invoices_posted", 0),
            }
        )
    return {
        "from_date": from_date,
        "to_date": to_date,
        "timezone": "UTC",
        "last_projected_at": max((row["last_projected_at"] for row in rows), default=None),
        "items": items,
    }
