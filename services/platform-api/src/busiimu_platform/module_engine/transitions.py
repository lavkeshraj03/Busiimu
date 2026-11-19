"""Activation/suspension checks inside the existing durable lifecycle transactions."""

from typing import Any

from fastapi import HTTPException

from busiimu_platform.module_engine import access
from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import canonical, checksum
from busiimu_platform.module_engine.registry import Registry
from busiimu_platform.security import require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope


async def dependents(s: Scope, name: str) -> None:
    from busiimu_platform.module_engine.lifecycle import rows

    active = await rows(
        s.connection,
        """SELECT consumer.module_name
        FROM module_engine.dependency_locks l
        JOIN module_engine.installations consumer
        ON consumer.tenant_id=l.tenant_id AND consumer.id=l.installation_id
        JOIN module_engine.installations dependency
        ON dependency.tenant_id=l.tenant_id AND dependency.id=l.dependency_id
        WHERE l.tenant_id=:tenant AND dependency.module_name=:name
        AND l.kind='required' AND consumer.state='ACTIVE' LIMIT 1""",
        tenant=s.tenant_id,
        name=name,
    )
    require(not active, 409, "An active required dependent blocks suspension")


async def preview(
    svc: Services,
    s: Scope,
    registry: Registry,
    command: dict[str, Any],
    records: list[dict[str, Any]],
    document: dict[str, Any],
) -> dict[str, Any]:
    name, action = command["module_name"], command["action"]
    old = next((r for r in records if r["module_name"] == name), None)
    require(old is not None, 409, "Install the module before changing activation")
    assert old is not None
    require(
        command.get("configuration") is None and command.get("target_version") is None,
        422,
        "Activation commands do not change configuration or version",
    )
    require(
        old["state"] in ({"INSTALLED", "SUSPENDED"} if action == "activate" else {"ACTIVE"}),
        409,
        "Command is not allowed in the current module state",
    )
    if action == "activate":
        await access.graph(
            svc,
            s,
            registry,
            name,
            root_states=frozenset({"INSTALLED", "SUSPENDED"}),
            status=409,
            health=False,
        )
    else:
        await dependents(s, name)
    item = next(i for i in document["items"] if i["name"] == name)
    facts = {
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
        "plan_hash": checksum(canonical(facts)),
        "release_fingerprint": registry.fingerprint,
        "expected_revision": old["revision"],
        "action": action,
        "module_name": name,
        "items": [item],
        "setup_order": [name],
    }


async def apply(
    svc: Services, s: Scope, registry: Registry, action: str, item: dict[str, Any]
) -> str:
    if action == "activate":
        await access.graph(
            svc, s, registry, item["module_name"], root_states=frozenset({"ACTIVATING"}), status=409
        )
        return "ACTIVE"
    await dependents(s, item["module_name"])
    return "SUSPENDED"


async def restore_active(
    svc: Services, s: Scope, registry: Registry, name: str, prior: dict[str, Any]
) -> str:
    # Restoration is metadata-only. Eligibility adapters are bounded pure checks.
    # Database failures still abort recovery; ineligibility safely restores inactive state.
    try:
        await access.graph(
            svc, s, registry, name, override={**prior, "current_operation": None}, status=409
        )
    except (HTTPException, ModuleEngineError):
        return "SUSPENDED"
    return "ACTIVE"
