import copy
import json
from dataclasses import FrozenInstanceError
from importlib.resources import files

import pytest

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import canonical, parse_json, parse_manifest
from busiimu_platform.module_engine.versions import Constraint, parse_version

from .helpers import ROOT, document


def test_documented_schema_is_packaged_and_examples_validate():
    bundled = (
        files("busiimu_platform.module_engine")
        .joinpath("resources/manifest.schema.json")
        .read_bytes()
    )
    assert bundled == (ROOT / "docs/modules/manifest.schema.json").read_bytes()
    for edition in (1, 2):
        manifest = parse_manifest(canonical(document(edition=edition)))
        assert manifest.validate_configuration(manifest.defaults())
        assert manifest.configuration_version == edition


@pytest.mark.parametrize(
    "raw,code",
    [
        (b"{}" + b" " * 32767, "manifest_too_large"),
        (b"\xff", "invalid_unicode"),
        (b'{"secret-password":1,"secret-password":2}', "duplicate_key"),
        (b'{"x":{"x":1,"x":2}}', "duplicate_key"),
        (b'{"x":NaN}', "invalid_number"),
        (b'{"x":Infinity}', "invalid_number"),
        (b'{"x":-Infinity}', "invalid_number"),
        (b'{"x":1e10000}', "invalid_number"),
        (b"[" * 17 + b"0" + b"]" * 17, "nesting_limit"),
        (b'{"x":"\\ud800"}', "invalid_json"),
        (b"{} trailing", "invalid_json"),
        (b"}{", "invalid_json"),
        (b'{"x":}', "invalid_json"),
    ],
)
def test_parser_bounds_and_safe_errors(raw, code):
    with pytest.raises(ModuleEngineError) as failure:
        parse_manifest(raw)
    assert failure.value.code == code
    assert "secret-password" not in str(failure.value)
    assert "ud800" not in str(failure.value)


def test_parser_boundary_and_quoted_brackets(example):
    raw = canonical(example)
    parse_manifest(raw + b" " * (32768 - len(raw)))
    assert parse_json(b"[" * 16 + b"0" + b"]" * 16)
    example["description"] = "Brackets: " + ('[{"escaped\\"}]' * 20)
    assert parse_manifest(canonical(example))


@pytest.mark.parametrize(
    "key,value",
    [
        ("entrypoint", "os.system"),
        ("download_url", "https://evil.example"),
        ("manifest_version", 2),
        ("type", "third_party"),
        ("version", "1.0.0+build"),
        ("version", "1.0.0-01"),
        ("ai_tools", ["unreviewed.tool"]),
        ("events", {"publishes": ["notes.created"], "subscribes": []}),
    ],
)
def test_unknown_and_unsupported_fields(example, key, value):
    example[key] = value
    with pytest.raises(ModuleEngineError):
        parse_manifest(canonical(example))


@pytest.mark.parametrize(
    "case",
    [
        "self",
        "overlap",
        "duplicate_permission",
        "foreign_permission",
        "unknown_permission",
        "foreign_route",
        "external_route",
        "config_ref",
        "unknown_required",
        "bad_default",
        "reversed_bounds",
        "large_defaults",
        "step_order",
        "foreign_step",
        "reserved",
        "name_newline",
        "identifier_newline",
    ],
)
def test_semantic_rejections(example, case):
    if case == "self":
        example["dependencies"] = {"notes": "=1.0.0"}
    if case == "overlap":
        example["dependencies"] = {"other": "=1.0.0"}
        example["optional_dependencies"] = {"other": "=1.0.0"}
    if case == "duplicate_permission":
        other = copy.deepcopy(example["permissions"][0])
        other["description"] = "Another description"
        example["permissions"].append(other)
    if case == "foreign_permission":
        example["permissions"][0]["name"] = "platform.module.manage"
    if case == "unknown_permission":
        example["capabilities"][0]["permission"] = "notes.other.read"
    if case == "foreign_route":
        example["navigation"]["route"] = "/organizations/{organization_id}/modules/notes_other"
    if case == "external_route":
        example["navigation"]["route"] = "https://evil.example"
    if case == "config_ref":
        example["configuration_schema"]["$ref"] = "file:///private/secret"
    if case == "unknown_required":
        example["configuration_schema"]["required"] = ["unknown_field"]
    if case == "bad_default":
        example["configuration_schema"]["properties"]["maximum_body_length"]["default"] = 2001
    if case == "reversed_bounds":
        example["configuration_schema"]["properties"]["maximum_body_length"].update(
            minimum=2000, maximum=1
        )
    if case == "large_defaults":
        example["configuration_schema"]["properties"] = {
            f"field_{i}": {"type": "string", "default": "x" * 512, "maxLength": 512}
            for i in range(10)
        }
        example["configuration_schema"]["required"] = []
    if case == "step_order":
        example["migrations"]["tenant_steps"] = ["notes.upgrade.v2", "notes.setup.v1"]
    if case == "foreign_step":
        example["migrations"]["tenant_steps"] = ["other.setup.v1"]
    if case == "reserved":
        example["name"] = "platform"
    if case == "name_newline":
        example["name"] = "notes\n"
    if case == "identifier_newline":
        example["capabilities"][0]["name"] += "\n"
    with pytest.raises(ModuleEngineError):
        parse_manifest(canonical(example))


def test_no_reference_retrieval_and_configuration_validation(example, monkeypatch):
    import urllib.request

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: pytest.fail("Network retrieval forbidden")
    )
    example["configuration_schema"]["properties"]["maximum_body_length"]["$ref"] = (
        "https://evil.example"
    )
    with pytest.raises(ModuleEngineError):
        parse_manifest(canonical(example))
    manifest = parse_manifest(canonical(document()))
    for invalid in [
        {},
        {"maximum_body_length": True},
        {"maximum_body_length": 0},
        {"maximum_body_length": 2001},
        {"maximum_body_length": 20, "unknown": 1},
    ]:
        with pytest.raises(ModuleEngineError):
            manifest.validate_configuration(invalid)
    assert json.loads(manifest.validate_configuration({"maximum_body_length": 100})) == {
        "maximum_body_length": 100
    }


def test_manifest_is_immutable_and_canonical(example):
    raw = canonical(example)
    manifest = parse_manifest(raw)
    changed = manifest.document()
    changed["name"] = "changed"
    defaults = manifest.defaults()
    defaults["maximum_body_length"] = 1
    assert (
        manifest.document()["name"] == "notes"
        and manifest.defaults()["maximum_body_length"] == 2000
    )
    assert manifest.digest == parse_manifest(json.dumps(example, indent=4).encode()).digest
    with pytest.raises(FrozenInstanceError):
        manifest.name = "changed"


@pytest.mark.parametrize(
    "value",
    [
        "^1.0.0",
        "~1.0.0",
        "1.0.0",
        "*",
        ">=1.0.0",
        ">=2.0.0 <1.0.0",
        ">=1.0.0 <1.0.0",
        ">=1.0.0  <2.0.0",
        ">=1.0.0-dev <2.0.0",
        "=1.0.0+build",
        "=1.0.0\n",
        "=01.0.0",
        "=1.0.0 || =2.0.0",
    ],
)
def test_constraints_are_explicit_and_bounded(value):
    with pytest.raises(ModuleEngineError):
        Constraint.parse(value)


def test_semver_precedence_and_exact_prereleases():
    assert parse_version("1.10.0") > parse_version("1.2.0")
    assert parse_version("1.0.0-beta.10") > parse_version("1.0.0-beta.2")
    interval = Constraint.parse(">=1.0.0 <2.0.0")
    assert interval.matches(parse_version("1.10.0"))
    assert not interval.matches(parse_version("2.0.0"))
    assert not interval.matches(parse_version("1.1.0-dev"))
    assert Constraint.parse("=1.1.0-dev").matches(parse_version("1.1.0-dev"))
