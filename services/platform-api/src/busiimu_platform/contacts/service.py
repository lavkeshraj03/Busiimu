"""Contacts-owned persistence and atomic idempotent writes."""

import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text

from busiimu_platform.audit import service as audit
from busiimu_platform.dependencies import bounded_check
from busiimu_platform.security import digest, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope

PARTY_FIELDS = "id,kind,display_name,email,phone,is_customer,is_supplier,active,version,created_at"
ADDRESS_FIELDS = (
    "id,party_id,label,line1,line2,locality,region,postal_code,country_code,"
    "active,version,created_at"
)


async def storage_ready(svc: Services) -> bool:
    async def check_storage() -> None:
        async with svc.tenancy.connect() as connection:
            for table in ("parties", "addresses", "command_receipts"):
                await connection.execute(text(f"SELECT 1 FROM contacts.{table} LIMIT 0"))

    return await bounded_check(check_storage, svc.settings.dependency_timeout_seconds)


async def select_party(scope: Scope, identifier: UUID) -> dict[str, Any]:
    return await one(
        scope,
        f"SELECT {PARTY_FIELDS} FROM contacts.parties WHERE tenant_id=:tenant AND id=:id",
        id=identifier,
    )


async def select_address(scope: Scope, party_id: UUID, identifier: UUID) -> dict[str, Any]:
    return await one(
        scope,
        f"""SELECT {ADDRESS_FIELDS} FROM contacts.addresses
        WHERE tenant_id=:tenant AND party_id=:party_id AND id=:id""",
        party_id=party_id,
        id=identifier,
    )


async def list_parties(
    scope: Scope, active: bool | None, limit: int, offset: int
) -> dict[str, Any]:
    # The filter fragment is a server constant. Values remain bound parameters.
    where = "tenant_id=:tenant"
    if active is not None:
        where += " AND active=:active"
    return await page(
        scope, "parties", PARTY_FIELDS, where, "display_name,id", limit, offset, {"active": active}
    )


async def list_addresses(scope: Scope, party_id: UUID, limit: int, offset: int) -> dict[str, Any]:
    await select_party(scope, party_id)
    return await page(
        scope,
        "addresses",
        ADDRESS_FIELDS,
        "tenant_id=:tenant AND party_id=:party_id",
        "created_at,id",
        limit,
        offset,
        {"party_id": party_id},
    )


async def insert_party(scope: Scope, identifier: UUID, values: dict[str, Any]) -> None:
    await scope.connection.execute(
        text("""INSERT INTO contacts.parties
        (id,tenant_id,kind,display_name,email,phone,is_customer,is_supplier,active)
        VALUES (:id,:tenant,:kind,:display_name,:email,:phone,
        :is_customer,:is_supplier,:active)"""),
        {"id": identifier, "tenant": scope.tenant_id, **values},
    )


async def insert_address(
    scope: Scope, party_id: UUID, identifier: UUID, values: dict[str, Any]
) -> None:
    party = await select_party(scope, party_id)
    require(party["active"], 409, "Restore the party before adding an address")
    await scope.connection.execute(
        text("""INSERT INTO contacts.addresses
        (id,tenant_id,party_id,label,line1,line2,locality,region,postal_code,country_code,active)
        VALUES (:id,:tenant,:party_id,:label,:line1,:line2,:locality,:region,:postal_code,
        :country_code,:active)"""),
        {"id": identifier, "tenant": scope.tenant_id, "party_id": party_id, **values},
    )


async def update_party(
    scope: Scope, identifier: UUID, version: int, values: dict[str, Any]
) -> dict[str, Any]:
    current = await select_party(scope, identifier)
    require(current["version"] == version, 409, "Party changed; reload and retry")
    return await one(
        scope,
        f"""UPDATE contacts.parties SET display_name=:display_name,email=:email,phone=:phone,
        is_customer=:is_customer,is_supplier=:is_supplier,active=:active,version=version+1
        WHERE tenant_id=:tenant AND id=:id RETURNING {PARTY_FIELDS}""",
        id=identifier,
        **values,
    )


async def update_address(
    scope: Scope, party_id: UUID, identifier: UUID, version: int, values: dict[str, Any]
) -> dict[str, Any]:
    current = await select_address(scope, party_id, identifier)
    require(current["version"] == version, 409, "Address changed; reload and retry")
    return await one(
        scope,
        f"""UPDATE contacts.addresses SET label=:label,line1=:line1,line2=:line2,
        locality=:locality,region=:region,postal_code=:postal_code,country_code=:country_code,
        active=:active,version=version+1
        WHERE tenant_id=:tenant AND party_id=:party_id AND id=:id RETURNING {ADDRESS_FIELDS}""",
        party_id=party_id,
        id=identifier,
        **values,
    )


async def create(
    scope: Scope,
    operation: str,
    key: str,
    payload: dict[str, Any],
    request_id: str,
    insert: Callable[[UUID], Awaitable[None]],
) -> dict[str, UUID]:
    fingerprint = digest(json.dumps(payload, sort_keys=True))
    params = {
        "tenant": scope.tenant_id,
        "actor": scope.principal.user_id,
        "operation": operation,
        "key": key,
    }
    receipt = (
        (
            await scope.connection.execute(
                text("""SELECT request_hash,resource_id FROM contacts.command_receipts
            WHERE tenant_id=:tenant AND actor_id=:actor AND operation=:operation AND key=:key"""),
                params,
            )
        )
        .mappings()
        .first()
    )
    if receipt:
        require(receipt["request_hash"] == fingerprint, 409, "Idempotency key payload conflict")
        identifier: UUID = receipt["resource_id"]
        return {"id": identifier}

    identifier = uuid4()
    await insert(identifier)
    await scope.connection.execute(
        text("""INSERT INTO contacts.command_receipts
        (tenant_id,actor_id,operation,key,request_hash,resource_id)
        VALUES (:tenant,:actor,:operation,:key,:hash,:id)"""),
        {**params, "hash": fingerprint, "id": identifier},
    )
    await record(scope, request_id, operation, identifier)
    return {"id": identifier}


async def record(scope: Scope, request_id: str, action: str, identifier: UUID) -> None:
    await audit.append(
        scope.connection,
        scope.principal,
        request_id,
        f"contacts.{action}",
        identifier,
        scope.tenant_id,
    )


async def one(scope: Scope, statement: str, **params: Any) -> dict[str, Any]:
    row = (
        (await scope.connection.execute(text(statement), {"tenant": scope.tenant_id, **params}))
        .mappings()
        .first()
    )
    require(row is not None, 404, "Resource not found")
    assert row is not None
    return dict(row)


async def page(
    scope: Scope,
    table: str,
    fields: str,
    where: str,
    order: str,
    limit: int,
    offset: int,
    values: dict[str, Any],
) -> dict[str, Any]:
    params = {"tenant": scope.tenant_id, **values}
    total: int = (
        await scope.connection.execute(
            text(f"SELECT count(*) FROM contacts.{table} WHERE {where}"), params
        )
    ).scalar_one()
    rows = (
        await scope.connection.execute(
            text(f"""SELECT {fields} FROM contacts.{table} WHERE {where}
            ORDER BY {order} LIMIT :limit OFFSET :offset"""),
            {**params, "limit": limit, "offset": offset},
        )
    ).mappings()
    return {"items": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}


async def existing_email(scope: Scope, email: str) -> bool:
    found = await scope.connection.execute(
        text("""SELECT 1 FROM contacts.parties WHERE tenant_id=:tenant
        AND lower(email)=lower(:email) LIMIT 1"""),
        {"tenant": scope.tenant_id, "email": email},
    )
    return found.first() is not None
