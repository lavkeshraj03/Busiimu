"""The producer writes inside its existing command transaction."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from busiimu_platform.events.contracts import build
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.workflow import Row, execute, fetch, first

LOG_FIELDS = (
    "id,event_type,schema_version,resource_id,occurred_at,state,attempts,last_error,published_at"
)
ACTIVITY_FIELDS = "id,event_type,resource_id,occurred_at,recorded_at"


async def append(current: Scope, event_type: str, resource_id: UUID, request_id: str) -> None:
    event = build(
        event_type, uuid4(), current.tenant_id, datetime.now(UTC), request_id, resource_id
    )
    await execute(
        current,
        """INSERT INTO events.outbox
        (id,tenant_id,event_type,schema_version,occurred_at,correlation_id,resource_id)
        VALUES(:id,:tenant,:type,:version,:occurred,:correlation,:resource)""",
        id=event.event_id,
        type=event.event_type,
        version=event.schema_version,
        occurred=event.occurred_at,
        correlation=event.correlation_id,
        resource=event.data.resource_id,
    )


async def redrive(current: Scope, identifier: UUID) -> Row:
    existing = await first(
        current,
        "SELECT state FROM events.outbox WHERE tenant_id=:tenant AND id=:id",
        id=identifier,
    )
    require(existing is not None, 404, "Resource not found")
    assert existing is not None
    require(existing["state"] == "dead", 409, "Only dead outbox events can be redriven")
    await execute(
        current,
        """UPDATE events.outbox SET state='pending',attempts=0,last_error=NULL,
        available_at=clock_timestamp() WHERE tenant_id=:tenant AND id=:id AND state='dead'""",
        id=identifier,
    )
    return {"id": identifier, "state": "pending"}


async def daily_activity(current: Scope, start: datetime, end: datetime) -> list[Row]:
    return await fetch(
        current,
        """SELECT timezone('UTC',occurred_at)::date AS day,
          count(*) FILTER (WHERE event_type='sales.order.shipped') AS orders_shipped,
          count(*) FILTER (WHERE event_type='accounting.invoice.posted') AS invoices_posted,
          max(recorded_at) AS last_projected_at
        FROM events.commercial_activity
        WHERE tenant_id=:tenant AND occurred_at>=:start AND occurred_at<=:end
        GROUP BY day ORDER BY day""",
        start=start,
        end=end,
    )
