from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def list_events(
    connection: AsyncConnection, tenant_id: UUID, limit: int, offset: int
) -> dict[str, Any]:
    rows = [
        dict(r)
        for r in (
            await connection.execute(
                text("""SELECT id,actor_id,action,resource_id,outcome,created_at,request_id
      FROM audit.events WHERE tenant_id=:id ORDER BY created_at DESC,id DESC LIMIT :limit
OFFSET :offset"""),
                {"id": tenant_id, "limit": limit, "offset": offset},
            )
        ).mappings()
    ]
    total: int = (
        await connection.execute(
            text("SELECT count(*) FROM audit.events WHERE tenant_id=:id"), {"id": tenant_id}
        )
    ).scalar_one()
    return {"items": rows, "limit": limit, "offset": offset, "total": total}
