"""Tenant record plumbing. Each domain supplies its own tables, models and rules."""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from sqlalchemy import TextClause, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from busiimu_platform.audit import service as audit
from busiimu_platform.authorization.service import check
from busiimu_platform.dependencies import bounded_check
from busiimu_platform.identity.routes import Body
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope, receipt, save_receipt, scope
from busiimu_platform.tenant_http import (
    Created,
    Key,
    Limit,
    Offset,
    Page,
    Reader,
    Svc,
    Version,
    Writer,
)

Values = dict[str, Any]
Validate = Callable[[Scope, Values], Awaitable[None]]


@dataclass(frozen=True)
class Resource:
    """Only compiled, domain-owned descriptors can define SQL identifiers."""

    table: str
    route: str
    entity: str
    create_body: type[Body]
    replacement: type[Body]
    record: type[Body]
    parent_field: str | None = None
    validate: Validate | None = None
    json_fields: tuple[str, ...] = ()

    @property
    def columns(self) -> str:
        return ",".join(self.record.model_fields)

    def statement(self, sql: str, values: Values) -> TextClause:
        return text(sql).bindparams(
            *(bindparam(field, type_=JSONB) for field in self.json_fields if field in values)
        )

    async def get(self, current: Scope, identifier: UUID) -> Values:
        row = (
            (
                await current.connection.execute(
                    text(f"""SELECT {self.columns} FROM {self.table}
                WHERE tenant_id=:tenant AND id=:id"""),
                    {"tenant": current.tenant_id, "id": identifier},
                )
            )
            .mappings()
            .first()
        )
        require(row is not None, 404, "Resource not found")
        assert row is not None
        return dict(row)

    async def page(
        self,
        current: Scope,
        limit: int,
        offset: int,
        active: bool | None,
        parent_id: UUID | None,
    ) -> Values:
        where = ["tenant_id=:tenant"]
        params: Values = {"tenant": current.tenant_id}
        if active is not None:
            where.append("active=:active")
            params["active"] = active
        if parent_id is not None:
            require(self.parent_field is not None, 422, "This resource has no parent filter")
            where.append(f"{self.parent_field}=:parent_id")
            params["parent_id"] = parent_id
        predicate = " AND ".join(where)
        total: int = (
            await current.connection.execute(
                text(f"SELECT count(*) FROM {self.table} WHERE {predicate}"),
                params,
            )
        ).scalar_one()
        rows = (
            await current.connection.execute(
                text(f"""SELECT {self.columns} FROM {self.table} WHERE {predicate}
                ORDER BY display_name,id LIMIT :limit OFFSET :offset"""),
                {**params, "limit": limit, "offset": offset},
            )
        ).mappings()
        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    async def create(
        self,
        current: Scope,
        payload: Body,
        key: str,
        request_id: str,
    ) -> Created:
        operation = self.entity + ".created"
        previous = await receipt(current, operation, key, payload.model_dump(mode="json"))
        if previous is not None:
            return Created.model_validate(previous)

        values = payload.model_dump()
        if self.validate:
            await self.validate(current, values)
        identifier = uuid4()
        columns = ",".join(values)
        parameters = ",".join(f":{column}" for column in values)
        statement = self.statement(
            f"INSERT INTO {self.table} (tenant_id,id,{columns}) VALUES (:tenant,:id,{parameters})",
            values,
        )
        await current.connection.execute(
            statement,
            {"tenant": current.tenant_id, "id": identifier, **values},
        )
        result = Created(id=identifier)
        await save_receipt(
            current,
            operation,
            key,
            payload.model_dump(mode="json"),
            result.model_dump(mode="json"),
        )
        await audit.append(
            current.connection,
            current.principal,
            request_id,
            operation,
            identifier,
            current.tenant_id,
        )
        return result

    async def update(
        self,
        current: Scope,
        identifier: UUID,
        payload: Body,
        version: int,
        request_id: str,
    ) -> Values:
        old = await self.get(current, identifier)
        require(old["version"] == version, 409, "Record changed; reload and retry")
        values = payload.model_dump()
        if self.validate:
            await self.validate(current, {**old, **values})
        assignments = ",".join(f"{column}=:{column}" for column in values)
        statement = self.statement(
            f"""UPDATE {self.table} SET {assignments},version=version+1
            WHERE tenant_id=:tenant AND id=:id AND version=:expected_version
            RETURNING {self.columns}""",
            values,
        )
        updated = (
            (
                await current.connection.execute(
                    statement,
                    {
                        "tenant": current.tenant_id,
                        "id": identifier,
                        "expected_version": version,
                        **values,
                    },
                )
            )
            .mappings()
            .first()
        )
        require(updated is not None, 409, "Record changed; reload and retry")
        assert updated is not None
        await audit.append(
            current.connection,
            current.principal,
            request_id,
            self.entity + ".updated",
            identifier,
            current.tenant_id,
        )
        return dict(updated)


def resource_router(resource: Resource, permission: str, tag: str) -> APIRouter:
    """Register one closed, independently documented API for a domain resource."""

    router = APIRouter(
        prefix="/api/v1/organizations/{organization_id}/" + resource.route,
        tags=[tag],
    )

    @asynccontextmanager
    async def authorized(
        svc: Services,
        user: Principal,
        tenant_id: UUID,
        *,
        write: bool = False,
    ) -> AsyncIterator[Scope]:
        async with scope(
            svc,
            user,
            tenant_id,
            write=write,
            read_lock=not write,
            bounded=True,
        ) as current:
            check(current.role, f"{permission}.{'write' if write else 'read'}")
            yield current

    async def list_records(
        organization_id: UUID,
        svc: Svc,
        user: Reader,
        limit: Limit = 25,
        offset: Offset = 0,
        active: bool | None = None,
        parent_id: UUID | None = None,
    ) -> Values:
        async with authorized(svc, user, organization_id) as current:
            return await resource.page(current, limit, offset, active, parent_id)

    async def create_record(
        organization_id: UUID,
        body: Body,
        request: Request,
        svc: Svc,
        user: Writer,
        key: Key,
    ) -> Created:
        async with authorized(svc, user, organization_id, write=True) as current:
            return await resource.create(current, body, key, request.state.request_id)

    async def get_record(
        organization_id: UUID,
        record_id: UUID,
        response: Response,
        svc: Svc,
        user: Reader,
    ) -> Values:
        async with authorized(svc, user, organization_id) as current:
            record = await resource.get(current, record_id)
        response.headers["ETag"] = f'"{record["version"]}"'
        return record

    async def replace_record(
        organization_id: UUID,
        record_id: UUID,
        body: Body,
        request: Request,
        response: Response,
        svc: Svc,
        user: Writer,
        version: Version,
    ) -> Values:
        async with authorized(svc, user, organization_id, write=True) as current:
            record = await resource.update(
                current,
                record_id,
                body,
                int(version[1:-1]),
                request.state.request_id,
            )
        response.headers["ETag"] = f'"{record["version"]}"'
        return record

    # FastAPI reads these annotations at registration to validate each concrete body.
    create_record.__annotations__["body"] = resource.create_body
    replace_record.__annotations__["body"] = resource.replacement
    record_model = resource.record
    for path, endpoint, verb, action, model, status in (
        ("", list_records, "GET", "list", Page[record_model], 200),  # type: ignore[valid-type]
        ("", create_record, "POST", "create", Created, 201),
        ("/{record_id}", get_record, "GET", "get", record_model, 200),
        ("/{record_id}", replace_record, "PUT", "replace", record_model, 200),
    ):
        router.add_api_route(
            path,
            endpoint,
            methods=[verb],
            name=f"{action}_{resource.route.replace('-', '_')}",
            response_model=model,
            status_code=status,
        )
    return router


async def storage_ready(svc: Services, resources: Sequence[Resource]) -> bool:
    async def check_storage() -> None:
        async with svc.tenancy.connect() as connection:
            for resource in resources:
                await connection.execute(
                    text(f"SELECT {resource.columns} FROM {resource.table} LIMIT 0")
                )

    return await bounded_check(check_storage, svc.settings.dependency_timeout_seconds)


async def validate_reference(
    resource: Resource,
    current: Scope,
    identifier: UUID,
    active: bool,
) -> None:
    record = await resource.get(current, identifier)
    require(not active or record["active"], 409, "Select an active reference")
