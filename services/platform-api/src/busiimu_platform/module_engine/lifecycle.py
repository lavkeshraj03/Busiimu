"""Owner-authorized synchronous lifecycle with durable, non-reexecuting receipts."""

import asyncio
import inspect
import json
from datetime import datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from busiimu_platform.audit import service as audit
from busiimu_platform.authorization.service import check
from busiimu_platform.identity import service as identity
from busiimu_platform.module_engine.manifest import canonical, checksum
from busiimu_platform.module_engine.registry import Registry
from busiimu_platform.module_engine.resolver import DependencyLock, InstalledModule, resolve
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope, scope

FIELDS = (
    "version",
    "manifest_digest",
    "package_digest",
    "state",
    "configuration_version",
    "configuration",
)


def encoded(value: Any) -> str:
    return canonical(value).decode()


async def rows(connection: AsyncConnection, sql: str, **parameters: Any) -> list[dict[str, Any]]:
    return [dict(r) for r in (await connection.execute(text(sql), parameters)).mappings()]


async def installations(s: Scope) -> list[dict[str, Any]]:
    return await rows(
        s.connection,
        """SELECT * FROM module_engine.installations
        WHERE tenant_id=:tenant ORDER BY module_name""",
        tenant=s.tenant_id,
    )


def entitled(svc: Services, names: list[str]) -> None:
    require(
        svc.settings.module_entitlement_policy == "development"
        and svc.settings.app_env in {"local", "test"}
        and set(names) <= {"workspace_notes"},
        409,
        "Module entitlement unavailable",
    )


async def fresh(svc: Services, request: Request, original: Principal) -> Principal:
    current = await identity.current(svc, request)
    require(
        current is not None
        and current.user_id == original.user_id
        and current.session_id == original.session_id
        and current.status == "active",
        401,
        "Session is no longer authorized",
    )
    assert current is not None
    return current


async def stable_snapshot(
    s: Scope, registry: Registry, records: list[dict[str, Any]]
) -> tuple[InstalledModule, ...]:
    require(
        all(r["state"] in {"INSTALLED", "ACTIVE", "SUSPENDED", "UNINSTALLED"} for r in records),
        409,
        "Recover the unresolved module operation first",
    )
    require(
        all(r["current_operation"] is None for r in records),
        409,
        "Recover the reserved module operation first",
    )
    by_id = {r["id"]: r for r in records}
    result = []
    for r in records:
        if r["state"] == "UNINSTALLED":
            continue
        package = registry.get(r["module_name"], r["version"])
        require(
            r["configuration_version"] == package.manifest.configuration_version,
            409,
            "Installed configuration version is incompatible",
        )
        steps = await rows(
            s.connection,
            """SELECT step_id,checksum FROM module_engine.applied_steps
            WHERE tenant_id=:tenant AND installation_id=:id ORDER BY step_id""",
            tenant=s.tenant_id,
            id=r["id"],
        )
        hashes = {h.identifier: h.digest() for h in package.tenant_steps}
        require(
            {step["step_id"] for step in steps} == set(hashes)
            and all(hashes.get(step["step_id"]) == step["checksum"] for step in steps),
            409,
            "Installed setup lineage is incompatible with this release",
        )
        locks = await rows(
            s.connection,
            """SELECT * FROM module_engine.dependency_locks
            WHERE tenant_id=:tenant AND installation_id=:id""",
            tenant=s.tenant_id,
            id=r["id"],
        )
        result.append(
            InstalledModule(
                r["module_name"],
                r["version"],
                r["manifest_digest"],
                r["package_digest"],
                r["revision"],
                canonical(r["configuration"]),
                tuple(package.manifest.tenant_steps),
                tuple(
                    DependencyLock(
                        by_id[lock["dependency_id"]]["module_name"],
                        lock["version"],
                        lock["package_digest"],
                        cast(Literal["required", "optional"], lock["kind"]),
                    )
                    for lock in locks
                ),
                r["state"],
            )
        )
    return tuple(result)


async def preview(svc: Services, s: Scope, command: dict[str, Any]) -> dict[str, Any]:
    check(s.role, "platform.module.manage")
    registry = await svc.module_registry(s.connection)
    records = await installations(s)
    snapshot = await stable_snapshot(s, registry, records)
    name = command["module_name"]
    old = next((r for r in records if r["module_name"] == name), None)
    action = command["action"]
    if action in {"update", "uninstall"}:
        from busiimu_platform.module_engine import maintenance

        return await maintenance.preview(svc, s, registry, command, records, snapshot)
    if action == "install":
        require(old is None or old["state"] == "UNINSTALLED", 409, "Module is already installed")
        target = command.get("target_version")
        if target is None:
            candidates = registry.candidates(name)
            require(candidates, 422, "Unknown module")
            target = (
                old["version"] if old and old["version"] else str(candidates[0].manifest.version)
            )
        if old and old["version"] is not None:
            require(
                target == old["version"],
                409,
                "Reinstall the retained version before requesting an update",
            )
        config = command.get("configuration")
        if config is None and old and old["version"] is not None:
            config = old["configuration"]
        document = resolve(
            registry,
            {name: "=" + target},
            tenant_id=s.tenant_id,
            installed=snapshot,
            configuration={name: config} if config is not None else None,
        ).document()
        # Include tombstones in the wrapper fingerprint and preserve setup lineage on reinstall.
        changed = [
            i
            for i in document["items"]
            if not i["already_installed"] or i["configuration_changed"] or i["locks_changed"]
        ]
        for item in changed:
            prior = next((r for r in records if r["module_name"] == item["name"]), None)
            require(
                not prior
                or prior["state"] != "ACTIVE"
                or (
                    item["locks_changed"]
                    and not item["configuration_changed"]
                    and not item["version_changed"]
                ),
                409,
                "Suspend affected modules before changing their locks",
            )
            if prior and prior["state"] == "UNINSTALLED":
                require(
                    prior["version"] in {None, item["version"]},
                    409,
                    "Retained data requires the supported installed version",
                )
                require(
                    prior["version"] is None
                    or (
                        prior["manifest_digest"] == item["manifest_digest"]
                        and prior["package_digest"] == item["package_digest"]
                    ),
                    409,
                    "Retained installation requires its original compiled package",
                )
    elif action in {"activate", "suspend"}:
        from busiimu_platform.module_engine import transitions

        require(old is not None, 409, "Install the module first")
        assert old is not None
        document = resolve(
            registry, {name: "=" + old["version"]}, tenant_id=s.tenant_id, installed=snapshot
        ).document()
        return await transitions.preview(svc, s, registry, command, records, document)
    else:
        require(
            old and old["state"] in {"INSTALLED", "SUSPENDED"},
            409,
            "Configuration requires an inactive installed module",
        )
        assert old is not None
        require(
            command.get("target_version") is None and command.get("configuration") is not None,
            422,
            "Complete configuration required",
        )
        # Reuse the resolver to validate the entire stable dependency snapshot.
        package = registry.get(name, old["version"])
        configuration = json.loads(
            package.manifest.validate_configuration(command["configuration"])
        )
        document = resolve(
            registry,
            {name: "=" + old["version"]},
            tenant_id=s.tenant_id,
            installed=snapshot,
            configuration={name: configuration},
        ).document()
        changed = [i for i in document["items"] if i["name"] == name]
    entitled(svc, [i["name"] for i in changed])
    fingerprint = {
        "command": command,
        "resolved": document,
        "revisions": [
            {
                k: str(r[k]) if k == "id" else r[k]
                for k in ("id", "module_name", "revision", "state")
            }
            for r in records
        ],
    }
    return {
        "plan_hash": checksum(canonical(fingerprint)),
        "release_fingerprint": registry.fingerprint,
        "expected_revision": old["revision"] if old else 0,
        "action": action,
        "module_name": name,
        "items": changed,
        "setup_order": document["setup_order"],
    }


async def receipt(s: Scope, action: str, key: str, payload_hash: str) -> dict[str, Any] | None:
    found = await rows(
        s.connection,
        """SELECT * FROM module_engine.operations
        WHERE tenant_id=:tenant AND actor_id=:actor AND action=:action AND key=:key""",
        tenant=s.tenant_id,
        actor=s.principal.user_id,
        action=action,
        key=key,
    )
    if not found:
        return None
    require(found[0]["payload_hash"] == payload_hash, 409, "Idempotency key payload conflict")
    return found[0]


async def operation(s: Scope, identifier: UUID) -> dict[str, Any]:
    result = await rows(
        s.connection,
        """SELECT * FROM module_engine.operations
        WHERE tenant_id=:tenant AND id=:id""",
        tenant=s.tenant_id,
        id=identifier,
    )
    require(result, 404, "Resource not found")
    return result[0]


def outcome(op: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if op["status"] == "SUCCEEDED":
        return op["http_status"], dict(op["result"])
    code = (
        "operation_pending"
        if op["status"] == "PENDING"
        else (op["failure_code"] or "operation_closed")
    )
    return (
        409 if op["status"] in {"PENDING", "CANCELLED"} else 500,
        {
            "error": {
                "code": code,
                "message": "Inspect the operation before a new command",
                "details": [],
            },
            "operation_id": str(op["id"]),
        },
    )


def progress_state(
    action: str, item: dict[str, Any], previous: dict[str, Any] | None, target: str
) -> str:
    if previous is not None and (
        (action == "uninstall" and item["name"] != target)
        or (
            previous["state"] == "ACTIVE"
            and item["locks_changed"]
            and not item["version_changed"]
            and not item["configuration_changed"]
        )
    ):
        return str(previous["state"])
    return {
        "install": "INSTALLING",
        "configure": "CONFIGURING",
        "activate": "ACTIVATING",
        "suspend": "SUSPENDING",
        "update": "UPDATING",
        "uninstall": "UNINSTALLING",
    }[action]


async def intent(
    svc: Services,
    principal: Principal,
    tenant: UUID,
    request: Request,
    command: dict[str, Any],
    execution: dict[str, Any],
    key: str,
) -> tuple[UUID, bool]:
    payload_hash = checksum(canonical(execution))
    async with asyncio.timeout(5), scope(svc, principal, tenant, write=True, bounded=True) as s:
        check(s.role, "platform.module.manage")
        current = await fresh(svc, request, principal)
        if command["action"] in {"update", "uninstall"}:
            from busiimu_platform.module_engine.maintenance import recent

            recent(current)
        existing = await receipt(s, command["action"], key, payload_hash)
        if existing:
            return existing["id"], False
        pending = await rows(
            s.connection,
            """SELECT id FROM module_engine.operations
            WHERE tenant_id=:tenant AND status='PENDING' """,
            tenant=tenant,
        )
        require(not pending, 409, "Another module operation requires completion or recovery")
        registry = await svc.module_registry(s.connection)
        require(execution["release_fingerprint"] == registry.fingerprint, 409, "Preview is stale")
        plan = await preview(svc, s, command)
        require(
            all(
                execution[k] == plan[k]
                for k in ("plan_hash", "release_fingerprint", "expected_revision")
            ),
            409,
            "Preview is stale",
        )
        identifier = uuid4()
        await s.connection.execute(
            text("""INSERT INTO module_engine.operations
            (id,tenant_id,actor_id,session_id,action,target,key,payload_hash,plan_hash,
             release_fingerprint,plan,status)
            VALUES(:id,:tenant,:actor,:session,:action,:target,:key,:payload,:hash,:release,
                   CAST(:plan AS jsonb),'PENDING')"""),
            {
                "id": identifier,
                "tenant": tenant,
                "actor": principal.user_id,
                "session": principal.session_id,
                "action": command["action"],
                "target": command["module_name"],
                "key": key,
                "payload": payload_hash,
                "hash": plan["plan_hash"],
                "release": plan["release_fingerprint"],
                "plan": encoded(plan),
            },
        )
        records = {r["module_name"]: r for r in await installations(s)}
        for position, item in enumerate(plan["items"]):
            previous = records.get(item["name"])
            installation = previous["id"] if previous else uuid4()
            prior = {k: previous[k] for k in FIELDS} if previous else None
            revision = previous["revision"] + 1 if previous else 1
            parameters = {
                "id": installation,
                "tenant": tenant,
                "name": item["name"],
                "state": progress_state(command["action"], item, previous, command["module_name"]),
                "revision": revision,
                "operation": identifier,
            }
            if previous:
                await s.connection.execute(
                    text("""UPDATE module_engine.installations
                    SET state=:state,revision=:revision,current_operation=:operation,
                        updated_at=clock_timestamp() WHERE tenant_id=:tenant AND id=:id"""),
                    parameters,
                )
            else:
                await s.connection.execute(
                    text("""INSERT INTO module_engine.installations
                    (id,tenant_id,module_name,state,revision,current_operation)
                    VALUES(:id,:tenant,:name,:state,:revision,:operation)"""),
                    parameters,
                )
            await s.connection.execute(
                text("""INSERT INTO module_engine.operation_items
                (tenant_id,operation_id,installation_id,position,desired,prior,intent_revision)
                VALUES(:tenant,:op,:installation,:position,CAST(:desired AS jsonb),
                       CAST(:prior AS jsonb),:revision)"""),
                {
                    "tenant": tenant,
                    "op": identifier,
                    "installation": installation,
                    "position": position,
                    "desired": encoded(item),
                    "prior": encoded(prior) if prior is not None else None,
                    "revision": revision,
                },
            )
        await audit.append(
            s.connection,
            principal,
            request.state.request_id,
            "module.operation.started",
            identifier,
            tenant,
        )
        return identifier, True


async def items(s: Scope, identifier: UUID) -> list[dict[str, Any]]:
    return await rows(
        s.connection,
        """SELECT oi.*,i.module_name,i.current_operation,i.revision
        FROM module_engine.operation_items oi JOIN module_engine.installations i
        ON i.tenant_id=oi.tenant_id AND i.id=oi.installation_id
        WHERE oi.tenant_id=:tenant AND oi.operation_id=:id ORDER BY oi.position""",
        tenant=s.tenant_id,
        id=identifier,
    )


async def apply(
    svc: Services, principal: Principal, tenant: UUID, request: Request, identifier: UUID
) -> None:
    async with asyncio.timeout(5), scope(svc, principal, tenant, write=True, bounded=True) as s:
        check(s.role, "platform.module.manage")
        current = await fresh(svc, request, principal)
        op = await operation(s, identifier)
        require(
            op["status"] == "PENDING"
            and op["actor_id"] == principal.user_id
            and op["session_id"] == principal.session_id,
            409,
            "Operation is not applicable",
        )
        now: datetime = (await s.connection.execute(text("SELECT clock_timestamp()"))).scalar_one()
        require(now < op["deadline"], 409, "Operation requires explicit recovery")
        registry = await svc.module_registry(s.connection)
        require(registry.fingerprint == op["release_fingerprint"], 409, "Deployment changed")
        if op["action"] in {"update", "uninstall"}:
            from busiimu_platform.module_engine.maintenance import recent

            recent(current)
        changes = await items(s, identifier)
        if op["action"] not in {"suspend", "uninstall"}:
            entitled(svc, [i["module_name"] for i in changes])
        by_name = {i["module_name"]: i for i in changes}
        for name in op["plan"]["setup_order"]:
            if name not in by_name:
                continue
            item = by_name[name]
            require(
                item["current_operation"] == identifier
                and item["revision"] == item["intent_revision"],
                409,
                "Reservation changed",
            )
            desired = item["desired"]
            package = registry.get(name, desired["version"])
            require(
                package.digest == desired["package_digest"]
                and package.manifest.digest == desired["manifest_digest"],
                409,
                "Deployment changed",
            )
            package.manifest.validate_configuration(desired["configuration"])
            if op["action"] == "uninstall":
                from busiimu_platform.module_engine.maintenance import dependents

                await dependents(s, op["target"])
                state = "UNINSTALLED" if name == op["target"] else item["prior"]["state"]
            elif op["action"] in {"activate", "suspend"}:
                from busiimu_platform.module_engine import transitions

                state = await transitions.apply(svc, s, registry, op["action"], item)
            else:
                for handler in package.tenant_steps:
                    prior = await rows(
                        s.connection,
                        """SELECT checksum FROM module_engine.applied_steps
                        WHERE tenant_id=:tenant AND installation_id=:id AND step_id=:step""",
                        tenant=tenant,
                        id=item["installation_id"],
                        step=handler.identifier,
                    )
                    if prior:
                        require(
                            prior[0]["checksum"] == handler.digest(),
                            409,
                            "Setup lineage is incompatible",
                        )
                        continue
                    result = handler.function(s, item["installation_id"], desired["configuration"])
                    require(inspect.isawaitable(result), 500, "Invalid compiled tenant handler")
                    await cast(Any, result)
                    await s.connection.execute(
                        text("""INSERT INTO module_engine.applied_steps
                        (tenant_id,installation_id,step_id,version,checksum)
                        VALUES(:tenant,:id,:step,:version,:checksum)"""),
                        {
                            "tenant": tenant,
                            "id": item["installation_id"],
                            "step": handler.identifier,
                            "version": desired["version"],
                            "checksum": handler.digest(),
                        },
                    )
                state = (
                    item["prior"]["state"]
                    if item["prior"]
                    and item["prior"]["state"] in {"INSTALLED", "SUSPENDED", "ACTIVE"}
                    else "INSTALLED"
                )
            if op["action"] == "update" or (
                item["prior"]
                and item["prior"]["state"] == "UNINSTALLED"
                and item["prior"]["version"] is not None
            ):
                from busiimu_platform.module_engine.access import eligible

                require(
                    await eligible(
                        s,
                        package,
                        {"id": item["installation_id"], "configuration": desired["configuration"]},
                    ),
                    409,
                    "Retained module data is not eligible",
                )
            await s.connection.execute(
                text("""UPDATE module_engine.installations
                SET version=:version,manifest_digest=:manifest,package_digest=:package,
                configuration_version=:cv,configuration=CAST(:config AS jsonb),state=:state,
                revision=revision+1,current_operation=NULL,updated_at=clock_timestamp()
                WHERE tenant_id=:tenant AND id=:id"""),
                {
                    "version": desired["version"],
                    "manifest": desired["manifest_digest"],
                    "package": desired["package_digest"],
                    "cv": desired["configuration_version"],
                    "config": encoded(desired["configuration"]),
                    "state": state,
                    "tenant": tenant,
                    "id": item["installation_id"],
                },
            )
        # Insert dependency locks after the complete closure exists. All writes share this TX.
        all_records = {r["module_name"]: r for r in await installations(s)}
        if op["action"] not in {"activate", "suspend"}:
            for item in changes:
                await s.connection.execute(
                    text("""DELETE FROM module_engine.dependency_locks
                    WHERE tenant_id=:tenant AND installation_id=:id"""),
                    {"tenant": tenant, "id": item["installation_id"]},
                )
                for lock in item["desired"]["locks"]:
                    dependency = all_records[lock["name"]]
                    require(
                        dependency["version"] == lock["version"]
                        and dependency["package_digest"] == lock["package_digest"]
                        and dependency["state"] in {"INSTALLED", "SUSPENDED", "ACTIVE"},
                        409,
                        "Dependency reservation changed",
                    )
                    await s.connection.execute(
                        text("""INSERT INTO module_engine.dependency_locks
                        (tenant_id,installation_id,dependency_id,version,package_digest,kind)
                        VALUES(:tenant,:id,:dependency,:version,:digest,:kind)"""),
                        {
                            "tenant": tenant,
                            "id": item["installation_id"],
                            "dependency": dependency["id"],
                            "version": lock["version"],
                            "digest": lock["package_digest"],
                            "kind": lock["kind"],
                        },
                    )
        target = all_records[op["target"]]
        result = {
            "operation_id": str(identifier),
            "action": op["action"],
            "module_name": op["target"],
            "state": target["state"],
            "version": target["version"],
            "revision": target["revision"],
        }
        if op["action"] == "uninstall":
            result["data_retained"] = True
        await s.connection.execute(
            text("""UPDATE module_engine.operations SET status='SUCCEEDED',
            revision=revision+1,completed_at=clock_timestamp(),http_status=:http,
            result=CAST(:result AS jsonb) WHERE tenant_id=:tenant AND id=:id"""),
            {
                "http": 201 if op["action"] == "install" else 200,
                "result": encoded(result),
                "tenant": tenant,
                "id": identifier,
            },
        )
        await audit.append(
            s.connection,
            principal,
            request.state.request_id,
            "module.operation.succeeded",
            identifier,
            tenant,
        )


async def fail(
    svc: Services, principal: Principal, tenant: UUID, request: Request, identifier: UUID, code: str
) -> None:
    async with asyncio.timeout(5), scope(svc, principal, tenant, write=True, bounded=True) as s:
        check(s.role, "platform.module.manage")
        await fresh(svc, request, principal)
        op = await operation(s, identifier)
        if op["status"] != "PENDING":
            return
        await s.connection.execute(
            text("""UPDATE module_engine.installations SET state='FAILED',
            revision=revision+1,updated_at=clock_timestamp()
            WHERE tenant_id=:tenant AND current_operation=:id"""),
            {"tenant": tenant, "id": identifier},
        )
        await s.connection.execute(
            text("""UPDATE module_engine.operations SET status='FAILED',
            failure_code=:code,revision=revision+1,completed_at=clock_timestamp()
            WHERE tenant_id=:tenant AND id=:id"""),
            {"tenant": tenant, "id": identifier, "code": code},
        )
        await audit.append(
            s.connection,
            principal,
            request.state.request_id,
            "module.operation.failed",
            identifier,
            tenant,
            outcome="denied",
        )


async def execute(
    svc: Services,
    principal: Principal,
    tenant: UUID,
    request: Request,
    command: dict[str, Any],
    execution: dict[str, Any],
    key: str,
) -> tuple[int, dict[str, Any]]:
    identifier, created = await intent(svc, principal, tenant, request, command, execution, key)
    if created:
        try:
            await apply(svc, principal, tenant, request, identifier)
        except Exception as error:
            # CancelledError/process death intentionally leaves the committed intent pending.
            # Recheck authorization separately; never fabricate failure during an outage.
            try:
                await fail(
                    svc,
                    principal,
                    tenant,
                    request,
                    identifier,
                    "apply_timeout" if isinstance(error, TimeoutError) else "apply_failed",
                )
            except Exception:
                raise HTTPException(
                    503, "Operation requires inspection after availability returns"
                ) from None
    async with scope(svc, principal, tenant) as s:
        check(s.role, "platform.module.manage")
        await fresh(svc, request, principal)
        return outcome(await operation(s, identifier))


async def recover(
    svc: Services,
    principal: Principal,
    tenant: UUID,
    request: Request,
    identifier: UUID,
    body: dict[str, Any],
    key: str,
) -> tuple[int, dict[str, Any]]:
    payload_hash = checksum(canonical({"operation_id": str(identifier), **body}))
    async with asyncio.timeout(5), scope(svc, principal, tenant, write=True, bounded=True) as s:
        check(s.role, "platform.module.manage")
        await fresh(svc, request, principal)
        previous = await receipt(s, "recover", key, payload_hash)
        if previous:
            return outcome(previous)
        op = await operation(s, identifier)
        require(
            op["revision"] == body["expected_revision"] and op["recovered_by"] is None,
            409,
            "Recovery revision is stale",
        )
        now: datetime = (await s.connection.execute(text("SELECT clock_timestamp()"))).scalar_one()
        require(
            op["status"] == "FAILED" or (op["status"] == "PENDING" and now >= op["deadline"]),
            409,
            "Operation is not recoverable",
        )
        changes = await items(s, identifier)
        # Cancellation is only defined for first installs; existing data/configuration must restore.
        require(
            body["decision"] == "restore" or all(i["prior"] is None for i in changes),
            409,
            "Existing installations require restoration",
        )
        registry = await svc.module_registry(s.connection)
        recovery_id = uuid4()
        restorations = []
        for item in changes:
            require(item["current_operation"] == identifier, 409, "Reservation changed")
            prior = item["prior"]
            if prior is None or prior["state"] == "UNINSTALLED":
                restored = prior or {
                    "version": None,
                    "manifest_digest": None,
                    "package_digest": None,
                    "configuration_version": 0,
                    "configuration": {},
                }
                state = "UNINSTALLED"
            else:
                package = registry.get(item["module_name"], prior["version"])
                require(
                    package.digest == prior["package_digest"]
                    and package.manifest.digest == prior["manifest_digest"],
                    409,
                    "Restore the compatible deployment before recovery",
                )
                package.manifest.validate_configuration(prior["configuration"])
                restored = prior
                if prior["state"] == "ACTIVE":
                    from busiimu_platform.module_engine.transitions import restore_active

                    state = await restore_active(svc, s, registry, item["module_name"], prior)
                else:
                    state = prior["state"]
            restorations.append(
                {
                    "module_name": item["module_name"],
                    "state": state,
                    "reason": "activation_ineligible"
                    if prior and prior["state"] == "ACTIVE" and state == "SUSPENDED"
                    else None,
                }
            )
            await s.connection.execute(
                text("""UPDATE module_engine.installations SET
                version=:version,manifest_digest=:manifest_digest,package_digest=:package_digest,
                configuration_version=:configuration_version,configuration=CAST(:config AS jsonb),
                state=:state,revision=revision+1,current_operation=NULL,updated_at=clock_timestamp()
                WHERE tenant_id=:tenant AND id=:id"""),
                {
                    **restored,
                    "config": encoded(restored["configuration"]),
                    "state": state,
                    "tenant": tenant,
                    "id": item["installation_id"],
                },
            )
        result = {
            "operation_id": str(recovery_id),
            "parent_operation_id": str(identifier),
            "action": "recover",
            "restorations": restorations,
            "module_name": op["target"],
            "status": "SUCCEEDED",
        }
        await s.connection.execute(
            text("""UPDATE module_engine.operations SET
            status=CASE WHEN status='PENDING' THEN 'CANCELLED' ELSE status END,
            revision=revision+1,recovered_by=:recovery,
            completed_at=COALESCE(completed_at,clock_timestamp())
            WHERE tenant_id=:tenant AND id=:id"""),
            {"recovery": recovery_id, "tenant": tenant, "id": identifier},
        )
        await s.connection.execute(
            text("""INSERT INTO module_engine.operations
            (id,tenant_id,actor_id,session_id,action,target,key,payload_hash,plan_hash,
             release_fingerprint,plan,status,parent_id,http_status,result,completed_at)
            VALUES(:id,:tenant,:actor,:session,'recover',:target,:key,:payload,:hash,:release,
                   '{}','SUCCEEDED',:parent,200,CAST(:result AS jsonb),clock_timestamp())"""),
            {
                "id": recovery_id,
                "tenant": tenant,
                "actor": principal.user_id,
                "session": principal.session_id,
                "target": op["target"],
                "key": key,
                "payload": payload_hash,
                "hash": op["plan_hash"],
                "release": registry.fingerprint,
                "parent": identifier,
                "result": encoded(result),
            },
        )
        await audit.append(
            s.connection,
            principal,
            request.state.request_id,
            "module.operation.recovered",
            recovery_id,
            tenant,
        )
        return 200, result
