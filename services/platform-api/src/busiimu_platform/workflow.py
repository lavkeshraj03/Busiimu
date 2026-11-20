"""Shared transaction and transport primitives for the commercial domain packages."""

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Annotated, Any
from uuid import UUID

from pydantic import BeforeValidator, Field
from sqlalchemy import text

from busiimu_platform.audit import service as audit
from busiimu_platform.authorization.service import check
from busiimu_platform.dependencies import bounded_check
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope, receipt, save_receipt, scope

Row = dict[str, Any]


def decimal_text(value: object) -> object:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,22}(?:\.[0-9]{1,9})?", value):
        raise ValueError("Use a decimal string")
    return value


Quantity = Annotated[
    Decimal, BeforeValidator(decimal_text), Field(gt=0, max_digits=14, decimal_places=6)
]
UnitPrice = Annotated[
    Decimal, BeforeValidator(decimal_text), Field(ge=0, max_digits=14, decimal_places=6)
]
PaymentAmount = Annotated[
    Decimal, BeforeValidator(decimal_text), Field(gt=0, max_digits=31, decimal_places=9)
]


@asynccontextmanager
async def authorized(
    svc: Services,
    user: Principal,
    organization_id: UUID,
    permission: str,
    *,
    write: bool = False,
) -> AsyncIterator[Scope]:
    async with scope(
        svc,
        user,
        organization_id,
        write=write,
        read_lock=not write,
        bounded=True,
    ) as current:
        check(current.role, permission)
        yield current


async def execute(current: Scope, statement: str, **params: Any) -> None:
    await current.connection.execute(text(statement), {"tenant": current.tenant_id, **params})


async def fetch(current: Scope, statement: str, **params: Any) -> list[Row]:
    rows = (
        await current.connection.execute(text(statement), {"tenant": current.tenant_id, **params})
    ).mappings()
    return [dict(row) for row in rows]


async def first(current: Scope, statement: str, **params: Any) -> Row | None:
    row = (
        (await current.connection.execute(text(statement), {"tenant": current.tenant_id, **params}))
        .mappings()
        .first()
    )
    return dict(row) if row is not None else None


async def one(current: Scope, statement: str, **params: Any) -> Row:
    row = await first(current, statement, **params)
    require(row is not None, 404, "Resource not found")
    assert row is not None
    return row


async def list_records(
    current: Scope,
    table: str,
    columns: str,
    limit: int,
    offset: int,
) -> Row:
    count = await one(current, f"SELECT count(*) AS total FROM {table} WHERE tenant_id=:tenant")
    items = await fetch(
        current,
        f"""SELECT {columns} FROM {table} WHERE tenant_id=:tenant
        ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
        limit=limit,
        offset=offset,
    )
    return {"total": count["total"], "items": items, "limit": limit, "offset": offset}


async def command(
    current: Scope,
    action: str,
    key: str,
    payload: Row,
    request_id: str,
    apply: Callable[[], Awaitable[Row]],
) -> Row:
    previous = await receipt(current, action, key, payload)
    if previous is not None:
        return previous
    result = await apply()
    await save_receipt(current, action, key, payload, result)
    await audit.append(
        current.connection,
        current.principal,
        request_id,
        action,
        result["id"],
        current.tenant_id,
    )
    return result


def money(value: Decimal, minor_units: int) -> Decimal:
    with localcontext(prec=50):
        return value.quantize(Decimal(1).scaleb(-minor_units), rounding=ROUND_HALF_UP)


def line_amount(quantity: Decimal, price: Decimal, minor_units: int) -> Decimal:
    with localcontext(prec=50):
        return money(quantity * price, minor_units)


def sum_amounts(amounts: list[Decimal]) -> Decimal:
    with localcontext(prec=50):
        return sum(amounts, Decimal(0))


async def workflow_ready(svc: Services, tables: tuple[str, ...]) -> bool:
    async def check_storage() -> None:
        async with svc.tenancy.connect() as connection:
            for table in tables:
                await connection.execute(text(f"SELECT 1 FROM {table} LIMIT 0"))

    return await bounded_check(check_storage, svc.settings.dependency_timeout_seconds)
