"""Compiled release inventories; tenant APIs require verified deployed schema facts."""

from functools import lru_cache
from importlib.metadata import version
from importlib.resources import files
from importlib.resources.abc import Traversable

from busiimu_platform.module_engine.manifest import canonical, checksum, validate_contract_schema
from busiimu_platform.module_engine.registry import Registry
from busiimu_platform.version import PLATFORM_VERSION


def _source_files(directory: Traversable, prefix: str = "") -> list[tuple[str, bytes]]:
    result: list[tuple[str, bytes]] = []
    for child in sorted(directory.iterdir(), key=lambda item: item.name):
        name = prefix + child.name
        if child.is_dir() and child.name != "__pycache__":
            result.extend(_source_files(child, name + "/"))
        elif child.is_file() and (name.endswith(".py") or name.endswith("manifest.schema.json")):
            result.append((name, child.read_bytes()))
    return result


@lru_cache(maxsize=1)
def builtin_registry() -> Registry:
    validate_contract_schema()
    # Hash trusted deployed API source/schema and the parsing-tool versions. No tenant
    # files, mutable operator label, code download or package import string is accepted.
    source = [
        (name, checksum(content)) for name, content in _source_files(files("busiimu_platform"))
    ]
    build = canonical(
        {
            "source": source,
            "libraries": {name: version(name) for name in ("jsonschema", "referencing", "semver")},
        }
    )
    return Registry(
        (),
        platform_version=PLATFORM_VERSION,
        build_identifier="source:" + checksum(build),
        schema_revisions=frozenset(),
    )


@lru_cache(maxsize=8)
def release_registry(schema_revisions: frozenset[str]) -> Registry:
    """Publish only real compiled packages backed by migration-owned schema facts."""
    from busiimu_platform.workspace_notes.package import registration

    required = frozenset({"0003_module_engine", "0004_workspace_notes"})
    if not required <= schema_revisions:
        raise ValueError("Module schema is unavailable")
    registrations = [registration()]
    if "0007_workspace_notes_category" in schema_revisions:
        from busiimu_platform.workspace_notes.v020.package import registration as v020

        registrations.append(v020())
    return Registry(
        registrations,
        platform_version=PLATFORM_VERSION,
        build_identifier=builtin_registry().build_identifier,
        schema_revisions=schema_revisions,
    )
