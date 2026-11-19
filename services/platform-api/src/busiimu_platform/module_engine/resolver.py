"""Deterministic bounded planning. This module never installs or executes handlers."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import MODULE_NAME, canonical, checksum, parse_json
from busiimu_platform.module_engine.registry import RegisteredPackage, Registry
from busiimu_platform.module_engine.versions import Constraint


@dataclass(frozen=True, order=True)
class DependencyLock:
    name: str
    version: str
    package_digest: str
    kind: Literal["required", "optional"]

    def document(self) -> dict[str, str]:
        return {
            "name": self.name,
            "version": self.version,
            "package_digest": self.package_digest,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class InstalledModule:
    """Server-owned stable DB snapshot; not an authority token or tenant request schema."""

    name: str
    version: str
    manifest_digest: str
    package_digest: str
    revision: int
    configuration: bytes
    applied_steps: tuple[str, ...]
    locks: tuple[DependencyLock, ...] = ()
    state: str = "INSTALLED"


@dataclass(frozen=True)
class ResolutionPlan:
    fingerprint: str
    plan_hash: str
    _document: bytes

    def document(self) -> dict[str, Any]:
        return cast(dict[str, Any], json.loads(self._document))


def _edges(selected: Mapping[str, RegisteredPackage]) -> dict[str, tuple[tuple[str, str], ...]]:
    result: dict[str, tuple[tuple[str, str], ...]] = {}
    for name, package in sorted(selected.items()):
        edges = [(r.name, "required") for r in package.manifest.required]
        edges += [(r.name, "optional") for r in package.manifest.optional if r.name in selected]
        result[name] = tuple(sorted(edges))
    if sum(map(len, result.values())) > 200:
        raise ModuleEngineError("graph_limit")
    return result


def _topological(edges: Mapping[str, tuple[tuple[str, str], ...]]) -> tuple[str, ...]:
    visiting: list[str] = []
    done: set[str] = set()
    order: list[str] = []

    def visit(name: str) -> None:
        if name in visiting:
            start = visiting.index(name)
            raise ModuleEngineError("dependency_cycle", cycle=tuple(visiting[start:] + [name]))
        if name in done:
            return
        visiting.append(name)
        for dependency, _ in edges[name]:
            visit(dependency)
        visiting.pop()
        done.add(name)
        order.append(name)

    for name in sorted(edges):
        visit(name)
    return tuple(order)


def _locks(
    name: str,
    selected: Mapping[str, RegisteredPackage],
    edges: Mapping[str, tuple[tuple[str, str], ...]],
) -> tuple[DependencyLock, ...]:
    return tuple(
        DependencyLock(
            dep,
            str(selected[dep].manifest.version),
            selected[dep].digest,
            cast(Literal["required", "optional"], kind),
        )
        for dep, kind in edges[name]
    )


def _snapshot(
    registry: Registry, installed: tuple[InstalledModule, ...]
) -> dict[str, InstalledModule]:
    if len(installed) > 100:
        raise ModuleEngineError("graph_limit")
    result: dict[str, InstalledModule] = {}
    selected: dict[str, RegisteredPackage] = {}
    for row in installed:
        if row.name in result or type(row.revision) is not int or row.revision < 1:
            raise ModuleEngineError("stale_snapshot")
        if row.state not in {"INSTALLED", "ACTIVE", "SUSPENDED"}:
            raise ModuleEngineError("stale_snapshot")
        try:
            package = registry.get(row.name, row.version)
            configuration = parse_json(row.configuration, maximum=4096)
            if not isinstance(configuration, dict):
                raise ModuleEngineError("stale_snapshot")
            package.manifest.validate_configuration(configuration)
        except ModuleEngineError:
            raise ModuleEngineError("stale_snapshot") from None
        if (
            row.manifest_digest != package.manifest.digest
            or row.package_digest != package.digest
            or row.applied_steps != package.manifest.tenant_steps
        ):
            raise ModuleEngineError("stale_snapshot")
        result[row.name], selected[row.name] = row, package
    if any(
        r.name not in selected for package in selected.values() for r in package.manifest.required
    ):
        raise ModuleEngineError("stale_snapshot")
    edges = _edges(selected)
    for name, row in result.items():
        if tuple(sorted(row.locks)) != tuple(sorted(_locks(name, selected, edges))):
            raise ModuleEngineError("stale_snapshot")
        manifest = selected[name].manifest
        for dependency in (*manifest.required, *manifest.optional):
            if dependency.name not in selected:
                if dependency in manifest.required:
                    raise ModuleEngineError("stale_snapshot")
            elif not dependency.constraint.matches(selected[dependency.name].manifest.version):
                raise ModuleEngineError("stale_snapshot")
    _topological(edges)
    return result


def resolve(
    registry: Registry,
    requested: Mapping[str, str],
    *,
    tenant_id: UUID,
    installed: tuple[InstalledModule, ...] = (),
    action: Literal["install", "update"] = "install",
    configuration: Mapping[str, Mapping[str, Any]] | None = None,
    max_assignments: int = 10000,
) -> ResolutionPlan:
    """Resolve against immutable trusted inventory and an explicit installed snapshot.

    Optional nodes never expand the closure. Installed nodes stay pinned except the
    explicitly updated target. Hashes bind input facts; they never grant authority.
    """
    if not isinstance(tenant_id, UUID):
        raise ModuleEngineError("invalid_context")
    if not 1 <= max_assignments <= 10000 or type(max_assignments) is not int:
        raise ModuleEngineError("complexity_limit")
    if action not in {"install", "update"} or not 1 <= len(requested) <= 100:
        raise ModuleEngineError("dependency_conflict")
    requests = dict(requested)
    constraints: dict[str, list[Constraint]] = {}
    for name, value in sorted(requests.items()):
        if not MODULE_NAME.fullmatch(name) or not registry.candidates(name):
            raise ModuleEngineError("unknown_module")
        constraints[name] = [Constraint.parse(value)]
    prior = _snapshot(registry, installed)
    if action == "update":
        if len(requests) != 1 or not set(requests) <= prior.keys():
            raise ModuleEngineError("dependency_conflict")
        target = next(iter(requests))
        if prior[target].state == "ACTIVE":
            raise ModuleEngineError("dependency_conflict")
        if any(
            lock.name == target
            for row in prior.values()
            if row.name != target
            for lock in row.locks
        ):
            raise ModuleEngineError("dependency_update_blocked")
    fixed = {
        name: registry.get(name, row.version)
        for name, row in prior.items()
        if action != "update" or name not in requests
    }
    assignments = 0
    cycle: tuple[str, ...] = ()
    graph_blocked = False

    def search(selected: dict[str, RegisteredPackage]) -> dict[str, RegisteredPackage] | None:
        nonlocal assignments, cycle, graph_blocked
        needed = set(prior) | set(requests)
        bounds = {name: list(values) for name, values in constraints.items()}
        for package in selected.values():
            for requirement in package.manifest.required:
                needed.add(requirement.name)
                bounds.setdefault(requirement.name, []).append(requirement.constraint)
        for package in selected.values():
            for requirement in package.manifest.optional:
                if requirement.name in needed:
                    bounds.setdefault(requirement.name, []).append(requirement.constraint)
        edge_count = sum(
            len(p.manifest.required) + sum(r.name in needed for r in p.manifest.optional)
            for p in selected.values()
        )
        if len(needed) > 100 or edge_count > 200:
            graph_blocked = True
            return None
        for name, package in selected.items():
            if any(
                not constraint.matches(package.manifest.version)
                for constraint in bounds.get(name, [])
            ):
                return None
        missing = sorted(needed - selected.keys())
        if not missing:
            try:
                _topological(_edges(selected))
            except ModuleEngineError as error:
                if error.code != "dependency_cycle":
                    raise
                if not cycle:
                    cycle = error.cycle
                return None
            return selected
        name = missing[0]
        for candidate in registry.candidates(name):
            if any(not c.matches(candidate.manifest.version) for c in bounds.get(name, [])):
                continue
            # Prereleases require an explicit exact constraint; no constraints means stable only.
            if candidate.manifest.version.prerelease is not None and not any(
                c.exact == candidate.manifest.version for c in bounds.get(name, [])
            ):
                continue
            if action == "update" and name in requests:
                if (
                    candidate.manifest.version
                    <= registry.get(name, prior[name].version).manifest.version
                ):
                    continue
            assignments += 1
            if assignments > max_assignments:
                raise ModuleEngineError("complexity_limit")
            outcome = search({**selected, name: candidate})
            if outcome is not None:
                return outcome
        return None

    selected = search(fixed)
    if selected is None:
        if graph_blocked:
            raise ModuleEngineError("graph_limit")
        if cycle:
            raise ModuleEngineError("dependency_cycle", cycle=cycle)
        raise ModuleEngineError("dependency_conflict")
    edges = _edges(selected)
    order = _topological(edges)
    overrides = dict(configuration or {})
    if not overrides.keys() <= requests.keys():
        raise ModuleEngineError("invalid_configuration")
    items: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    for name, row in sorted(prior.items()):
        snapshots.append(
            {
                "name": name,
                "version": row.version,
                "revision": row.revision,
                "state": row.state,
                "manifest_digest": row.manifest_digest,
                "package_digest": row.package_digest,
                "configuration": parse_json(row.configuration, maximum=4096),
                "applied_steps": row.applied_steps,
                "locks": [lock.document() for lock in sorted(row.locks)],
            }
        )
    for name in order:
        package, old = selected[name], prior.get(name)
        manifest = package.manifest
        desired = manifest.defaults()
        if old is not None:
            desired.update(parse_json(old.configuration, maximum=4096))
        if name in overrides:
            # An explicit body is a complete configuration, not an ambiguous deep merge.
            desired = dict(overrides[name])
        configuration_bytes = manifest.validate_configuration(desired)
        locks = _locks(name, selected, edges)
        changes: list[dict[str, Any]] = []
        if old is not None and old.version != str(manifest.version):
            before = {p.name: p.roles for p in registry.get(name, old.version).manifest.permissions}
            after = {p.name: p.roles for p in manifest.permissions}
            changes = [
                {
                    "permission": permission,
                    "before": before.get(permission, ()),
                    "after": after.get(permission, ()),
                }
                for permission in sorted(before.keys() | after.keys())
                if before.get(permission) != after.get(permission)
            ]
        items.append(
            {
                "name": name,
                "version": str(manifest.version),
                "manifest_digest": manifest.digest,
                "package_digest": package.digest,
                "configuration_version": manifest.configuration_version,
                "configuration": json.loads(configuration_bytes),
                "configuration_digest": checksum(configuration_bytes),
                "configuration_changed": old is None
                or canonical(parse_json(old.configuration)) != configuration_bytes,
                "already_installed": old is not None,
                "expected_revision": old.revision if old else 0,
                "version_changed": old is None or old.version != str(manifest.version),
                "locks_changed": old is None or tuple(sorted(old.locks)) != tuple(sorted(locks)),
                "locks": [lock.document() for lock in locks],
                "tenant_steps": [
                    s for s in manifest.tenant_steps if old is None or s not in old.applied_steps
                ],
                "grant_changes": changes,
                "uninstall_retains_data": True,
            }
        )
    document = {
        "release_fingerprint": registry.fingerprint,
        "tenant_id": str(tenant_id),
        "action": action,
        "requested": dict(sorted(requests.items())),
        "installed_snapshot": snapshots,
        "items": items,
        "setup_order": list(order),
    }
    payload = canonical(document)
    digest = checksum(payload)
    return ResolutionPlan(
        registry.fingerprint, digest, canonical({**document, "plan_hash": digest})
    )
