from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from busiimu_platform.security import Principal


async def append(
    connection: AsyncConnection,
    principal: Principal | None,
    request_id: str,
    action: str,
    resource_id: str | UUID | None = None,
    tenant_id: UUID | None = None,
    outcome: str = "success",
    actor_id: UUID | None = None,
) -> None:
    await connection.execute(
        text("""INSERT INTO audit.events
        (id,tenant_id,actor_id,session_id,request_id,action,resource_id,outcome)
        VALUES (:id,:tenant,:actor,:session,:request,:action,:resource,:outcome)"""),
        {
            "id": uuid4(),
            "tenant": tenant_id,
            "actor": principal.user_id if principal else actor_id,
            "session": principal.session_id if principal else None,
            "request": request_id,
            "action": action,
            "resource": str(resource_id) if resource_id else None,
            "outcome": outcome,
        },
    )
