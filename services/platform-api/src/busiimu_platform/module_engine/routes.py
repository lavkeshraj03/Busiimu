"""Phase 3B catalogue, tenant status and Owner-only install/configure/recovery API."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import Field, model_validator
from starlette.responses import JSONResponse

from busiimu_platform.authorization.service import check, registered_permissions
from busiimu_platform.identity.routes import Body, protected, services, verified
from busiimu_platform.module_engine import access
from busiimu_platform.module_engine import lifecycle as engine
from busiimu_platform.module_engine.manifest import canonical
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope, scope

router = APIRouter(prefix="/api/v1", tags=["modules"])
Service = Annotated[Services, Depends(services)]
Reader = Annotated[Principal, Depends(verified)]
Writer = Annotated[Principal, Depends(protected)]
Key = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]
Name = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class PlanBody(Body):
    action: Literal["install", "configure", "activate", "suspend", "update", "uninstall"]
    module_name: Name
    target_version: str | None = Field(default=None, min_length=1, max_length=80)
    configuration: dict[str, Any] | None = None
    confirm_retained_data: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def bounded_configuration(self) -> "PlanBody":
        if self.configuration is not None and len(canonical(self.configuration)) > 4096:
            raise ValueError("Configuration exceeds the supported size")
        if self.action == "uninstall":
            if (
                not self.confirm_retained_data
                or self.configuration is not None
                or self.target_version is not None
            ):
                raise ValueError("Confirm retained data without changing version or configuration")
        elif self.confirm_retained_data:
            raise ValueError("Retained-data confirmation is only supported for uninstall")
        return self

    def command(self) -> dict[str, Any]:
        result = self.model_dump(
            include={
                "action",
                "module_name",
                "target_version",
                "configuration",
                "confirm_retained_data",
            }
        )
        if not self.confirm_retained_data:
            result.pop("confirm_retained_data")
        return result


class ExecutionBody(PlanBody):
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    release_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision: int = Field(ge=0, strict=True)

    def payload(self) -> dict[str, Any]:
        result = self.model_dump()
        if not self.confirm_retained_data:
            result.pop("confirm_retained_data")
        return result


class RecoveryBody(Body):
    decision: Literal["restore", "cancel"]
    expected_revision: int = Field(ge=1, strict=True)


def public_installation(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in ("module_name", "version", "state", "revision")}


def public_operation(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row[key]
        for key in (
            "id",
            "action",
            "target",
            "status",
            "revision",
            "deadline",
            "created_at",
            "completed_at",
            "failure_code",
            "parent_id",
            "recovered_by",
            "release_fingerprint",
            "result",
        )
    }


def result(request: Request, outcome: tuple[int, dict[str, Any]]) -> JSONResponse:
    status, body = outcome
    if status >= 400:
        body = {**body, "request_id": request.state.request_id}
    return JSONResponse(body, status_code=status)


@router.get("/module-catalogue")
async def catalogue(svc: Service, principal: Reader) -> dict[str, Any]:
    registry = await svc.module_registry()
    return {**registry.summary(), "permission_definitions": registered_permissions(registry)}


@router.get("/organizations/{tenant_id}/modules")
async def module_list(
    tenant_id: UUID, svc: Service, principal: Reader, limit: Limit = 25, offset: Offset = 0
) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id, read_lock=True, bounded=True) as s:
        check(s.role, "platform.module.read")
        found = await engine.installations(s)
        return {
            "items": [
                {**public_installation(r), **await access.metadata(svc, s, r)}
                for r in found[offset : offset + limit]
            ],
            "limit": limit,
            "offset": offset,
            "total": len(found),
        }


async def module(s: Scope, name: str) -> dict[str, Any]:
    found = await engine.rows(
        s.connection,
        """SELECT * FROM module_engine.installations
        WHERE tenant_id=:tenant AND module_name=:name""",
        tenant=s.tenant_id,
        name=name,
    )
    require(found, 404, "Resource not found")
    return found[0]


@router.get("/organizations/{tenant_id}/modules/{name}")
async def module_status(
    tenant_id: UUID, name: Name, svc: Service, principal: Reader
) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id, read_lock=True, bounded=True) as s:
        check(s.role, "platform.module.read")
        row = await module(s, name)
        return {**public_installation(row), **await access.metadata(svc, s, row)}


@router.get("/organizations/{tenant_id}/modules/{name}/configuration")
async def configuration(
    tenant_id: UUID, name: Name, response: Response, svc: Service, principal: Reader
) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id) as s:
        check(s.role, "platform.module.manage")
        row = await module(s, name)
        response.headers["ETag"] = f'"{row["revision"]}"'
        return {key: row[key] for key in ("configuration", "configuration_version", "revision")}


@router.post("/organizations/{tenant_id}/module-plans")
async def plan(tenant_id: UUID, body: PlanBody, svc: Service, principal: Writer) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id) as s:
        return await engine.preview(svc, s, body.command())


@router.post("/organizations/{tenant_id}/module-operations")
async def execute(
    tenant_id: UUID,
    body: ExecutionBody,
    request: Request,
    svc: Service,
    principal: Writer,
    key: Key,
) -> JSONResponse:
    await svc.rate("module-command", str(principal.user_id), 30, 60)
    return result(
        request,
        await engine.execute(
            svc, principal, tenant_id, request, body.command(), body.payload(), key
        ),
    )


@router.get("/organizations/{tenant_id}/module-operations")
async def operation_list(
    tenant_id: UUID, svc: Service, principal: Reader, limit: Limit = 25, offset: Offset = 0
) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id) as s:
        check(s.role, "platform.module.manage")
        found = await engine.rows(
            s.connection,
            """SELECT * FROM module_engine.operations
            WHERE tenant_id=:tenant ORDER BY created_at DESC,id DESC LIMIT :limit OFFSET :offset""",
            tenant=tenant_id,
            limit=limit,
            offset=offset,
        )
        return {"items": [public_operation(r) for r in found], "limit": limit, "offset": offset}


@router.get("/organizations/{tenant_id}/module-operations/{operation_id}")
async def operation_detail(
    tenant_id: UUID, operation_id: UUID, svc: Service, principal: Reader
) -> dict[str, Any]:
    async with scope(svc, principal, tenant_id) as s:
        check(s.role, "platform.module.manage")
        return public_operation(await engine.operation(s, operation_id))


@router.post("/organizations/{tenant_id}/module-operations/{operation_id}/recoveries")
async def recover(
    tenant_id: UUID,
    operation_id: UUID,
    body: RecoveryBody,
    request: Request,
    svc: Service,
    principal: Writer,
    key: Key,
) -> JSONResponse:
    return result(
        request,
        await engine.recover(
            svc, principal, tenant_id, request, operation_id, body.model_dump(), key
        ),
    )
