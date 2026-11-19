"""Bounded, offline, immutable module manifest validation."""

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

from jsonschema import Draft202012Validator
from referencing import Registry
from semver import Version

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.versions import Constraint, parse_version

MAX_MANIFEST_BYTES = 32768
MAX_CONFIGURATION_BYTES = 4096
MAX_DEPTH = 16
MODULE_NAME = re.compile(r"[a-z][a-z0-9_]{1,47}")
RESERVED_NAMES = frozenset(
    {"platform", "identity", "tenancy", "audit", "notifications", "module_engine", "core"}
)


def canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ModuleEngineError("invalid_json") from None


def checksum(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ModuleEngineError("duplicate_key")
        result[key] = value
    return result


def _constant(value: str) -> Any:
    raise ModuleEngineError("invalid_number")


def _float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ModuleEngineError("invalid_number")
    return parsed


def parse_json(raw: bytes, *, maximum: int = MAX_MANIFEST_BYTES) -> Any:
    if len(raw) > maximum:
        raise ModuleEngineError("manifest_too_large")
    try:
        source = raw.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ModuleEngineError("invalid_unicode") from None
    depth, quoted, escaped = 0, False, False
    for character in source:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "{[":
            depth += 1
            if depth > MAX_DEPTH:
                raise ModuleEngineError("nesting_limit")
        elif character in "}]":
            depth -= 1
            if depth < 0:
                raise ModuleEngineError("invalid_json")
    try:
        result = json.loads(
            source, object_pairs_hook=_pairs, parse_constant=_constant, parse_float=_float
        )
        # Also reject escaped lone surrogates, which strict UTF-8 decoding alone cannot detect.
        canonical(result)
        return result
    except (json.JSONDecodeError, ValueError, UnicodeError, RecursionError) as error:
        if isinstance(error, ModuleEngineError):
            raise
        raise ModuleEngineError("invalid_json") from None


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads(files(__package__).joinpath("resources/manifest.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    # No retrieval callback: remote references cannot fetch a network/file resource.
    return Draft202012Validator(schema, registry=Registry())


@dataclass(frozen=True)
class Requirement:
    name: str
    constraint: Constraint


@dataclass(frozen=True)
class Permission:
    name: str
    description: str
    roles: tuple[str, ...]


@dataclass(frozen=True)
class Capability:
    name: str
    permission: str


@dataclass(frozen=True)
class Manifest:
    name: str
    version: Version
    digest: str
    platform: Constraint
    required: tuple[Requirement, ...]
    optional: tuple[Requirement, ...]
    permissions: tuple[Permission, ...]
    capabilities: tuple[Capability, ...]
    schema_revisions: tuple[str, ...]
    tenant_steps: tuple[str, ...]
    navigation_route: str | None
    configuration_version: int
    _document: bytes
    _configuration_schema: bytes
    _defaults: bytes

    def document(self) -> dict[str, Any]:
        return cast(dict[str, Any], json.loads(self._document))

    def defaults(self) -> dict[str, Any]:
        return cast(dict[str, Any], json.loads(self._defaults))

    def validate_configuration(self, configuration: Mapping[str, Any]) -> bytes:
        data = canonical(dict(configuration))
        if len(data) > MAX_CONFIGURATION_BYTES:
            raise ModuleEngineError("invalid_configuration")
        value = parse_json(data, maximum=MAX_CONFIGURATION_BYTES)
        validator = Draft202012Validator(
            json.loads(self._configuration_schema), registry=Registry()
        )
        if not validator.is_valid(value):
            raise ModuleEngineError("invalid_configuration")
        return data


def parse_manifest(raw: bytes) -> Manifest:
    data = parse_json(raw)
    if not _validator().is_valid(data):
        raise ModuleEngineError("schema_invalid")
    document = cast(dict[str, Any], data)
    name = str(document["name"])
    if not MODULE_NAME.fullmatch(name) or name in RESERVED_NAMES:
        raise ModuleEngineError("semantic_invalid")
    version = parse_version(document["version"])
    required = tuple(
        Requirement(n, Constraint.parse(c)) for n, c in sorted(document["dependencies"].items())
    )
    optional = tuple(
        Requirement(n, Constraint.parse(c))
        for n, c in sorted(document["optional_dependencies"].items())
    )
    required_names, optional_names = {r.name for r in required}, {r.name for r in optional}
    if (
        any(not MODULE_NAME.fullmatch(n) for n in required_names | optional_names)
        or name in required_names | optional_names
        or required_names & optional_names
    ):
        raise ModuleEngineError("semantic_invalid")
    permissions = tuple(
        Permission(p["name"], p["description"], tuple(sorted(p["default_roles"])))
        for p in document["permissions"]
    )
    capabilities = tuple(Capability(c["name"], c["permission"]) for c in document["capabilities"])
    permission_names, capability_names = (
        {p.name for p in permissions},
        {c.name for c in capabilities},
    )
    if len(permission_names) != len(permissions) or len(capability_names) != len(capabilities):
        raise ModuleEngineError("semantic_invalid")
    if any(
        not identifier.startswith(name + ".")
        or not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", identifier)
        for identifier in permission_names | capability_names
    ):
        raise ModuleEngineError("semantic_invalid")
    if any(c.permission not in permission_names for c in capabilities):
        raise ModuleEngineError("semantic_invalid")
    navigation = document["navigation"]
    route = navigation.get("route")
    if navigation["enabled"]:
        if not route.startswith(f"/organizations/{{organization_id}}/modules/{name}"):
            raise ModuleEngineError("semantic_invalid")
        suffix = route[len(f"/organizations/{{organization_id}}/modules/{name}") :]
        if suffix and not suffix.startswith("/"):
            raise ModuleEngineError("semantic_invalid")
        if not set(navigation["permissions"]) <= permission_names:
            raise ModuleEngineError("semantic_invalid")
    steps = tuple(document["migrations"]["tenant_steps"])
    expected_steps = (name + ".setup.v1",) + tuple(
        name + f".upgrade.v{i}" for i in range(2, len(steps) + 1)
    )
    if steps != expected_steps or document["configuration_version"] > len(steps):
        raise ModuleEngineError("semantic_invalid")
    config = document["configuration_schema"]
    if (
        any(not MODULE_NAME.fullmatch(key) for key in config["properties"])
        or not set(config["required"]) <= config["properties"].keys()
    ):
        raise ModuleEngineError("semantic_invalid")
    for field in config["properties"].values():
        if field.get("minimum", 0) > field.get("maximum", 0):
            raise ModuleEngineError("semantic_invalid")
        if field.get("minLength", 0) > field.get("maxLength", 0):
            raise ModuleEngineError("semantic_invalid")
    defaults = {key: field["default"] for key, field in config["properties"].items()}
    result = Manifest(
        name,
        version,
        checksum(canonical(document)),
        Constraint.parse(document["compatibility"]["platform"]),
        required,
        optional,
        permissions,
        capabilities,
        tuple(document["migrations"]["schema_revisions"]),
        steps,
        route,
        int(document["configuration_version"]),
        canonical(document),
        canonical(config),
        canonical(defaults),
    )
    result.validate_configuration(defaults)
    return result


def validate_contract_schema() -> None:
    _validator()
