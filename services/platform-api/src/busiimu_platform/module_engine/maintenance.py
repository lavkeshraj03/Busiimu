"""Reviewed updates and retained-data uninstall planning; no business-table SQL here."""

from typing import Any

from busiimu_platform.module_engine.manifest import canonical, checksum
from busiimu_platform.module_engine.registry import Registry
from busiimu_platform.module_engine.resolver import InstalledModule, resolve
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope


def recent(principal: Principal) -> None:
    require(principal.recent, 403, "Recent authentication required")


async def dependents(s: Scope, name: str) -> None:
    from busiimu_platform.module_engine.lifecycle import rows

    found = await rows(
        s.connection,
        """SELECT 1 FROM module_engine.dependency_locks l
        JOIN module_engine.installations consumer
        ON consumer.tenant_id=l.tenant_id AND consumer.id=l.installation_id
        JOIN module_engine.installations target
        ON target.tenant_id=l.tenant_id AND target.id=l.dependency_id
        WHERE l.tenant_id=:tenant AND target.module_name=:name AND l.kind='required'
        AND consumer.state<>'UNINSTALLED' LIMIT 1""",
        tenant=s.tenant_id,
        name=name,
    )
    require(not found, 409, "An installed required dependent blocks uninstall")


async def preview(
    svc: Services,
    s: Scope,
    registry: Registry,
    command: dict[str, Any],
    records: list[dict[str, Any]],
    snapshot: tuple[InstalledModule, ...],
) -> dict[str, Any]:
    from busiimu_platform.module_engine.lifecycle import entitled

    recent(s.principal)
    name, action = command["module_name"], command["action"]
    old = next((r for r in records if r["module_name"] == name), None)
    require(
        old and old["state"] in {"INSTALLED", "SUSPENDED"},
        409,
        "Suspend the installed module before update or uninstall",
    )
    assert old is not None
    if action == "update":
        target = command.get("target_version")
        require(isinstance(target, str), 422, "An explicit target version is required")
        assert isinstance(target, str)
        package = registry.get(name, target)
        source = registry.get(name, old["version"])
        require(
            package.manifest.version > source.manifest.version,
            409,
            "Version downgrade or no-op refused",
        )
        path = next((p for p in package.upgrades if p.source_version == old["version"]), None)
        require(path, 409, "No reviewed upgrade adapter supports this version pair")
        assert path is not None
        configuration = command.get("configuration")
        if configuration is None:
            configuration = path.configuration.function(dict(old["configuration"]))
        require(isinstance(configuration, dict), 409, "Invalid compiled configuration adapter")
        assert isinstance(configuration, dict)
        document = resolve(
            registry,
            {name: "=" + target},
            tenant_id=s.tenant_id,
            installed=snapshot,
            action="update",
            configuration={name: configuration},
        ).document()
        changed = [
            i
            for i in document["items"]
            if not i["already_installed"]
            or i["version_changed"]
            or i["configuration_changed"]
            or i["locks_changed"]
        ]
        for item in changed:
            previous = next((r for r in records if r["module_name"] == item["name"]), None)
            require(
                not previous or previous["state"] != "ACTIVE",
                409,
                "Suspend affected modules before changing their locks",
            )
        entitled(svc, [i["name"] for i in changed])
    else:
        require(
            command.get("confirm_retained_data") is True
            and command.get("target_version") is None
            and command.get("configuration") is None,
            422,
            "Confirm retained data without changing configuration",
        )
        await dependents(s, name)
        document = resolve(
            registry, {name: "=" + old["version"]}, tenant_id=s.tenant_id, installed=snapshot
        ).document()
        changed = []
        for item in document["items"]:
            linked = any(
                lock["name"] == name and lock["kind"] == "optional" for lock in item["locks"]
            )
            if item["name"] == name or linked:
                item["locks"] = (
                    []
                    if item["name"] == name
                    else [lock for lock in item["locks"] if lock["name"] != name]
                )
                item["locks_changed"] = True
                changed.append(item)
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
        "items": changed,
        "setup_order": document["setup_order"],
    }
