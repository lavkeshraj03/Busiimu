import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from busiimu_platform.security import Principal, actor, digest, require, tenant
from busiimu_platform.services import Services


@dataclass
class Scope:
    connection: AsyncConnection
    tenant_id: UUID
    principal: Principal
    role: str
    membership_id: UUID


async def organizations(connection: AsyncConnection, principal: Principal) -> list[dict[str, Any]]:
    await actor(connection, principal.user_id)
    return [
        dict(r)
        for r in (
            await connection.execute(
                text("SELECT * FROM tenancy.list_my_organizations(:user)"),
                {"user": principal.user_id},
            )
        ).mappings()
    ]


@asynccontextmanager
async def scope(
    svc: Services,
    principal: Principal,
    tenant_id: UUID,
    write: bool = False,
    bounded: bool = False,
    read_lock: bool = False,
) -> AsyncIterator[Scope]:
    require(principal.status == "active", 403, "Verify your email before continuing")
    async with svc.tenancy.begin() as connection:
        if bounded:
            await connection.execute(text("SET LOCAL transaction_timeout = '5s'"))
            await connection.execute(text("SET LOCAL lock_timeout = '2s'"))
            await connection.execute(text("SET LOCAL statement_timeout = '5s'"))
        rows = await organizations(connection, principal)
        membership = next((r for r in rows if r["id"] == tenant_id), None)
        require(membership, 404, "Resource not found")
        await tenant(connection, tenant_id)
        if write or read_lock:
            await connection.execute(
                text(
                    "SELECT id FROM tenancy.organizations WHERE id=:id "
                    + ("FOR UPDATE" if write else "FOR SHARE")
                ),
                {"id": tenant_id},
            )
            rows = await organizations(connection, principal)
            membership = next((r for r in rows if r["id"] == tenant_id), None)
            require(membership, 404, "Resource not found")
        assert membership is not None
        yield Scope(
            connection, tenant_id, principal, membership["role"], membership["membership_id"]
        )


async def settings(scope: Scope) -> dict[str, Any]:
    row = (
        (
            await scope.connection.execute(
                text("""SELECT o.id,o.display_name,s.timezone,s.locale,s.version
     FROM tenancy.organizations o JOIN tenancy.organization_settings s ON s.tenant_id=o.id
WHERE o.id=:id"""),
                {"id": scope.tenant_id},
            )
        )
        .mappings()
        .one()
    )
    return {**dict(row), "role": scope.role}


async def receipt(
    scope: Scope, operation: str, key: str, payload: dict[str, Any]
) -> dict[str, Any] | None:
    fingerprint = digest(json.dumps(payload, sort_keys=True, default=str))
    row = (
        (
            await scope.connection.execute(
                text("""SELECT request_hash,result FROM tenancy.command_receipts
      WHERE tenant_id=:tenant AND actor_id=:actor AND operation=:operation AND key=:key"""),
                {
                    "tenant": scope.tenant_id,
                    "actor": scope.principal.user_id,
                    "operation": operation,
                    "key": key,
                },
            )
        )
        .mappings()
        .first()
    )
    if row:
        require(row["request_hash"] == fingerprint, 409, "Idempotency key payload conflict")
        return dict(row["result"])
    return None


async def save_receipt(
    scope: Scope, operation: str, key: str, payload: dict[str, Any], result: dict[str, Any]
) -> None:
    await scope.connection.execute(
        text("""INSERT INTO tenancy.command_receipts
     (tenant_id,actor_id,operation,key,request_hash,result)
VALUES(:tenant,:actor,:operation,:key,:hash,CAST(:result AS jsonb))"""),
        {
            "tenant": scope.tenant_id,
            "actor": scope.principal.user_id,
            "operation": operation,
            "key": key,
            "hash": digest(json.dumps(payload, sort_keys=True, default=str)),
            "result": json.dumps(result, default=str),
        },
    )
