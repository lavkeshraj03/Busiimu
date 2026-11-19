"""Fresh tenant capability checks. Immutable definitions never cache tenant authority."""

import inspect
from typing import Any, cast

from fastapi import HTTPException
from sqlalchemy import text

from busiimu_platform.authorization.service import module_check
from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.registry import CompiledHandler, RegisteredPackage, Registry
from busiimu_platform.security import require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope


def entitled(svc: Services, names: set[str]) -> bool:
    return (
        svc.settings.module_entitlement_policy == "development"
        and svc.settings.app_env in {"local", "test"}
        and names <= {"workspace_notes"}
    )


async def eligible(s: Scope, package: RegisteredPackage, row: dict[str, Any]) -> bool:
    result = package.activation.function(s, row["id"], row["configuration"])
    require(inspect.isawaitable(result), 409, "Invalid compiled eligibility check")
    return (await cast(Any, result)) is True


async def graph(
    svc: Services,
    s: Scope,
    registry: Registry,
    name: str,
    *,
    root_states: frozenset[str] = frozenset({"ACTIVE"}),
    override: dict[str, Any] | None = None,
    status: int = 404,
    health: bool = True,
) -> tuple[RegisteredPackage, dict[str, Any]]:
    message = "Resource not found" if status == 404 else "Module or dependency is not eligible"
    records = [
        dict(r)
        for r in (
            await s.connection.execute(
                text("""SELECT *
        FROM module_engine.installations WHERE tenant_id=:tenant ORDER BY module_name LIMIT 101"""),
                {"tenant": s.tenant_id},
            )
        ).mappings()
    ]
    require(len(records) <= 100, status, message)
    by_name = {r["module_name"]: r for r in records}
    if override is not None:
        require(name in by_name, status, message)
        by_name[name] = {**by_name[name], **override}
    by_id = {r["id"]: r for r in by_name.values()}
    locks = [
        dict(r)
        for r in (
            await s.connection.execute(
                text("""SELECT *
        FROM module_engine.dependency_locks WHERE tenant_id=:tenant LIMIT 201"""),
                {"tenant": s.tenant_id},
            )
        ).mappings()
    ]
    require(len(locks) <= 200, status, message)
    visiting: set[str] = set()
    done: dict[str, RegisteredPackage] = {}

    async def visit(current: str) -> RegisteredPackage:
        require(current not in visiting, status, message)
        if current in done:
            return done[current]
        visiting.add(current)
        row = by_name.get(current)
        require(row is not None, status, message)
        assert row is not None
        require(row["state"] in (root_states if current == name else {"ACTIVE"}), status, message)
        require(
            row["current_operation"] is None
            or (current == name and row["state"] == "ACTIVATING" and "ACTIVATING" in root_states),
            status,
            message,
        )
        require(entitled(svc, {current}), status, message)
        package = registry.get(current, row["version"])
        require(
            row["package_digest"] == package.digest
            and row["manifest_digest"] == package.manifest.digest
            and row["configuration_version"] == package.manifest.configuration_version,
            status,
            message,
        )
        package.manifest.validate_configuration(row["configuration"])
        steps = list(
            (
                await s.connection.execute(
                    text("""SELECT step_id,checksum
            FROM module_engine.applied_steps WHERE tenant_id=:tenant AND installation_id=:id"""),
                    {"tenant": s.tenant_id, "id": row["id"]},
                )
            ).mappings()
        )
        expected = {h.identifier: h.digest() for h in package.tenant_steps}
        require({step["step_id"]: step["checksum"] for step in steps} == expected, status, message)
        outgoing = [lock for lock in locks if lock["installation_id"] == row["id"]]
        required = {r.name: r for r in package.manifest.required}
        actual = {
            by_id[lock["dependency_id"]]["module_name"]: lock
            for lock in outgoing
            if lock["kind"] == "required" and lock["dependency_id"] in by_id
        }
        require(set(actual) == set(required), status, message)
        for dependency, requirement in required.items():
            target = by_name.get(dependency)
            require(target is not None, status, message)
            assert target is not None
            lock = actual[dependency]
            child = await visit(dependency)
            require(
                requirement.constraint.matches(child.manifest.version)
                and target["version"] == lock["version"]
                and target["package_digest"] == lock["package_digest"],
                status,
                message,
            )
        if health:
            require(await eligible(s, package, row), status, message)
        visiting.remove(current)
        done[current] = package
        return package

    try:
        package = await visit(name)
    except ModuleEngineError:
        raise HTTPException(status, message) from None
    return package, by_name[name]


async def capability(svc: Services, s: Scope, name: str, identifier: str) -> CompiledHandler:
    registry = await svc.module_registry(s.connection)
    package, _ = await graph(svc, s, registry, name)
    definition = next((c for c in package.manifest.capabilities if c.name == identifier), None)
    require(definition, 404, "Resource not found")
    assert definition is not None
    module_check(s.role, package, definition.permission)
    return next(h for h in package.capabilities if h.identifier == identifier)


async def metadata(svc: Services, s: Scope, row: dict[str, Any]) -> dict[str, Any]:
    registry = await svc.module_registry(s.connection)
    supported = False
    try:
        package = registry.get(row["module_name"], row["version"])
        supported = (
            package.digest == row["package_digest"]
            and package.manifest.digest == row["manifest_digest"]
        )
        package, _ = await graph(svc, s, registry, row["module_name"])
    except (ModuleEngineError, HTTPException):
        return {"supported": supported, "effective_capabilities": [], "navigation": []}
    granted = {p.name for p in package.manifest.permissions if s.role in p.roles}
    capabilities = [c.name for c in package.manifest.capabilities if c.permission in granted]
    navigation = package.manifest.document()["navigation"]
    links = []
    if package.manifest.navigation_route and all(p in granted for p in navigation["permissions"]):
        links.append(
            {
                "label": navigation["label"],
                "route": package.manifest.navigation_route.replace(
                    "{organization_id}", str(s.tenant_id)
                ),
            }
        )
    return {"supported": supported, "effective_capabilities": capabilities, "navigation": links}
