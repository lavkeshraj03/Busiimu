from uuid import UUID

from sqlalchemy import text

from busiimu_platform.services import Services


async def summaries(services: Services, users: list[UUID]) -> dict[UUID, str]:
    if not users:
        return {}
    async with services.identity.connect() as connection:
        rows = await connection.execute(
            text("SELECT id,email FROM identity.users WHERE id=ANY(CAST(:ids AS uuid[]))"),
            {"ids": users},
        )
        return {row.id: row.email for row in rows}
