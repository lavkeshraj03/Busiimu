"""Tenant-authorized reporting over the commercial activity projection."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter

from busiimu_platform.events.service import daily_activity
from busiimu_platform.identity.routes import Body
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import Reader, Svc
from busiimu_platform.workflow import authorized

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/analytics", tags=["analytics"])


class CommercialDay(Body):
    day: date
    orders_shipped: int
    invoices_posted: int


class CommercialDailyReport(Body):
    from_date: date
    to_date: date
    timezone: Literal["UTC"] = "UTC"
    last_projected_at: datetime | None
    items: list[CommercialDay]


@router.get("/commercial-daily")
async def commercial_daily(
    organization_id: UUID,
    from_date: date,
    to_date: date,
    svc: Svc,
    user: Reader,
) -> CommercialDailyReport:
    async with authorized(svc, user, organization_id, "events.read") as current:
        return await read_commercial_daily(current, from_date, to_date)


async def read_commercial_daily(
    current: Scope, from_date: date, to_date: date
) -> CommercialDailyReport:
    span = (to_date - from_date).days + 1
    require(1 <= span <= 90, 422, "Select an inclusive range of 1 to 90 UTC days")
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
            CommercialDay(
                day=day,
                orders_shipped=counts.get("orders_shipped", 0),
                invoices_posted=counts.get("invoices_posted", 0),
            )
        )
    return CommercialDailyReport(
        from_date=from_date,
        to_date=to_date,
        last_projected_at=max((row["last_projected_at"] for row in rows), default=None),
        items=items,
    )
