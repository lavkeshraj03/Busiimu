"""Immutable inventory constructed only by trusted release code, never tenant JSON."""

import inspect
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from itertools import pairwise
from types import MappingProxyType
from typing import Any

from busiimu_platform.module_engine.code_identity import code_digest
from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import Manifest, canonical, checksum, parse_manifest
from busiimu_platform.module_engine.versions import parse_version


@dataclass(frozen=True)
class CompiledHandler:
    identifier: str
    function: Callable[..., object]

    def digest(self) -> str:
        # Hash compiled code; never execute/import a name supplied by a manifest.
        if not inspect.isfunction(self.function) or self.function.__closure__:
            raise ModuleEngineError("registry_invalid")
        if self.function.__defaults__ or self.function.__kwdefaults__:
            raise ModuleEngineError("registry_invalid")
        return code_digest(self.function.__code__)


@dataclass(frozen=True)
class UpgradePath:
    source_version: str
    configuration: CompiledHandler


@dataclass(frozen=True)
class Registration:
    manifest: bytes
    package_artifact: bytes
    capabilities: tuple[CompiledHandler, ...]
    tenant_steps: tuple[CompiledHandler, ...]
    activation: CompiledHandler
    routes: frozenset[str]
    upgrades: tuple[UpgradePath, ...] = ()


@dataclass(frozen=True)
class RegisteredPackage:
    manifest: Manifest
    digest: str
    capabilities: tuple[CompiledHandler, ...]
    tenant_steps: tuple[CompiledHandler, ...]
    activation: CompiledHandler
    upgrades: tuple[UpgradePath, ...] = ()


@dataclass(frozen=True, init=False)
class Registry:
    platform_version: str
    build_identifier: str
    fingerprint: str
    packages: tuple[RegisteredPackage, ...]
    _index: Mapping[tuple[str, str], RegisteredPackage]

    def __init__(
        self,
        registrations: Iterable[Registration],
        *,
        platform_version: str,
        build_identifier: str,
        schema_revisions: frozenset[str],
        previous_packages: Mapping[tuple[str, str], str] | None = None,
    ) -> None:
        platform = parse_version(platform_version)
        if not re.fullmatch(r"[A-Za-z0-9:._-]{1,200}", build_identifier):
            raise ModuleEngineError("registry_invalid")
        if any(not re.fullmatch(r"[0-9]{4}_[a-z][a-z0-9_]*", r) for r in schema_revisions):
            raise ModuleEngineError("registry_invalid")
        index: dict[tuple[str, str], RegisteredPackage] = {}
        versions: dict[str, int] = {}
        route_owners: dict[str, str] = {}
        for registration in registrations:
            if len(index) >= 1000:
                raise ModuleEngineError("graph_limit")
            manifest = parse_manifest(registration.manifest)
            key = manifest.name, str(manifest.version)
            if key in index or not registration.package_artifact:
                raise ModuleEngineError("registry_invalid")
            versions[manifest.name] = versions.get(manifest.name, 0) + 1
            if len(versions) > 100 or versions[manifest.name] > 10:
                raise ModuleEngineError("graph_limit")
            if not manifest.platform.matches(platform):
                raise ModuleEngineError("incompatible_platform")
            if not set(manifest.schema_revisions) <= schema_revisions:
                raise ModuleEngineError("registry_invalid")
            cap_ids = [h.identifier for h in registration.capabilities]
            step_ids = [h.identifier for h in registration.tenant_steps]
            if len(set(cap_ids)) != len(cap_ids) or set(cap_ids) != {
                c.name for c in manifest.capabilities
            }:
                raise ModuleEngineError("registry_invalid")
            if step_ids != list(manifest.tenant_steps):
                raise ModuleEngineError("registry_invalid")
            if registration.activation.identifier != manifest.name + ".activation.check":
                raise ModuleEngineError("registry_invalid")
            expected_routes = (
                frozenset({manifest.navigation_route}) if manifest.navigation_route else frozenset()
            )
            if registration.routes != expected_routes:
                raise ModuleEngineError("registry_invalid")
            for route in registration.routes:
                if route in route_owners and route_owners[route] != manifest.name:
                    raise ModuleEngineError("registry_invalid")
                route_owners[route] = manifest.name
            if len(registration.upgrades) > 10:
                raise ModuleEngineError("registry_invalid")
            handlers = (
                *registration.capabilities,
                *registration.tenant_steps,
                registration.activation,
                *(path.configuration for path in registration.upgrades),
            )
            package_digest = checksum(
                canonical(
                    {
                        "manifest": manifest.digest,
                        "artifact": checksum(registration.package_artifact),
                        "handlers": sorted((h.identifier, h.digest()) for h in handlers),
                    }
                )
            )
            if (
                previous_packages is not None
                and key in previous_packages
                and previous_packages[key] != package_digest
            ):
                raise ModuleEngineError("registry_invalid")
            index[key] = RegisteredPackage(
                manifest,
                package_digest,
                tuple(registration.capabilities),
                tuple(registration.tenant_steps),
                registration.activation,
                tuple(registration.upgrades),
            )
        for (name, target), package in index.items():
            sources: set[str] = set()
            for path in package.upgrades:
                expected_id = (
                    name
                    + ".configuration."
                    + path.source_version.replace(".", "_")
                    + "_to_"
                    + target.replace(".", "_")
                )
                if (
                    inspect.iscoroutinefunction(path.configuration.function)
                    or path.source_version in sources
                    or (name, path.source_version) not in index
                    or parse_version(path.source_version) >= package.manifest.version
                    or path.configuration.identifier != expected_id
                ):
                    raise ModuleEngineError("registry_invalid")
                sources.add(path.source_version)
        for name in versions:
            lineage = sorted(
                (p for p in index.values() if p.manifest.name == name),
                key=lambda p: p.manifest.version,
            )
            for previous, current in pairwise(lineage):
                old_steps, new_steps = previous.manifest.tenant_steps, current.manifest.tenant_steps
                if (
                    new_steps[: len(old_steps)] != old_steps
                    or current.manifest.configuration_version
                    < previous.manifest.configuration_version
                ):
                    raise ModuleEngineError("registry_invalid")
            known_steps: dict[str, str] = {}
            for package in lineage:
                for handler in package.tenant_steps:
                    digest = handler.digest()
                    if (
                        handler.identifier in known_steps
                        and known_steps[handler.identifier] != digest
                    ):
                        raise ModuleEngineError("registry_invalid")
                    known_steps[handler.identifier] = digest
        by_name = {
            name: tuple(p for p in index.values() if p.manifest.name == name) for name in versions
        }
        for package in index.values():
            for dependency in package.manifest.required:
                if not any(
                    p.manifest.name == dependency.name
                    and dependency.constraint.matches(p.manifest.version)
                    for p in by_name.get(dependency.name, ())
                ):
                    raise ModuleEngineError("registry_invalid")
        packages = tuple(
            sorted(index.values(), key=lambda p: (p.manifest.name, p.manifest.version))
        )
        fingerprint = checksum(
            canonical(
                {
                    "platform": platform_version,
                    "build": build_identifier,
                    "schemas": sorted(schema_revisions),
                    "packages": [
                        (p.manifest.name, str(p.manifest.version), p.digest) for p in packages
                    ],
                }
            )
        )
        object.__setattr__(self, "platform_version", platform_version)
        object.__setattr__(self, "build_identifier", build_identifier)
        object.__setattr__(self, "packages", packages)
        object.__setattr__(self, "fingerprint", fingerprint)
        object.__setattr__(self, "_index", MappingProxyType(index))

    def get(self, name: str, version: str) -> RegisteredPackage:
        try:
            return self._index[name, version]
        except KeyError:
            raise ModuleEngineError("unknown_module") from None

    def candidates(self, name: str) -> tuple[RegisteredPackage, ...]:
        return tuple(p for p in reversed(self.packages) if p.manifest.name == name)

    def summary(self) -> dict[str, Any]:
        return {
            "release_fingerprint": self.fingerprint,
            "packages": [
                {
                    "name": p.manifest.name,
                    "version": str(p.manifest.version),
                    "manifest_digest": p.manifest.digest,
                    "package_digest": p.digest,
                }
                for p in self.packages
            ],
        }
