from dataclasses import FrozenInstanceError, replace

import pytest

from busiimu_platform.main import create_app
from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.manifest import canonical
from busiimu_platform.module_engine.registry import CompiledHandler, Registry
from busiimu_platform.module_engine.release import builtin_registry

from .helpers import another_handler, document, inventory, registration


def build(*registrations, **kwargs):
    return Registry(
        registrations,
        platform_version="0.1.0-dev",
        build_identifier="test-release",
        schema_revisions=frozenset({"0004_notes", "0005_notes_category"}),
        **kwargs,
    )


def test_compiled_bindings_and_immutable_inventory():
    one, two = document(), document(version="2.0.0", edition=2)
    forward = inventory(one, two)
    reverse = inventory(two, one)
    assert forward.fingerprint == reverse.fingerprint
    assert len(forward.packages) == 2
    assert [str(p.manifest.version) for p in forward.candidates("notes")] == ["2.0.0", "1.0.0"]
    data = forward.summary()
    data["packages"][0]["name"] = "changed"
    assert forward.summary()["packages"][0]["name"] == "notes"
    with pytest.raises(FrozenInstanceError):
        forward.fingerprint = "changed"
    with pytest.raises(TypeError):
        forward._index[("other", "1.0.0")] = forward.packages[0]


@pytest.mark.parametrize(
    "case",
    [
        "duplicate",
        "unbound_capability",
        "extra_capability",
        "duplicate_capability",
        "missing_step",
        "wrong_route",
        "missing_schema",
        "wrong_activation",
        "no_artifact",
        "changed_content",
        "changed_code",
        "changed_step",
        "rewritten_lineage",
    ],
)
def test_registry_rejects_untrusted_or_inconsistent_registrations(case):
    doc = document()
    reg = registration(doc)
    entries = [reg]
    kwargs = {}
    if case == "duplicate":
        entries.append(reg)
    if case == "unbound_capability":
        entries = [replace(reg, capabilities=())]
    if case == "extra_capability":
        entries = [
            replace(
                reg,
                capabilities=reg.capabilities
                + (CompiledHandler("notes.other.read", another_handler),),
            )
        ]
    if case == "duplicate_capability":
        entries = [replace(reg, capabilities=reg.capabilities + (reg.capabilities[0],))]
    if case == "missing_step":
        entries = [replace(reg, tenant_steps=())]
    if case == "wrong_route":
        entries = [replace(reg, routes=frozenset({"/evil"}))]
    if case == "missing_schema":
        doc["migrations"]["schema_revisions"] = ["9999_missing"]
        entries = [registration(doc)]
    if case == "wrong_activation":
        entries = [
            replace(reg, activation=CompiledHandler("other.activation.check", another_handler))
        ]
    if case == "no_artifact":
        entries = [replace(reg, package_artifact=b"")]
    if case in {"changed_content", "changed_code"}:
        previous = build(reg).get("notes", "1.0.0").digest
        kwargs["previous_packages"] = {("notes", "1.0.0"): previous}
        if case == "changed_content":
            doc["description"] = "Changed without a new version"
            entries = [registration(doc)]
        else:
            entries = [
                replace(
                    reg,
                    capabilities=(
                        CompiledHandler(reg.capabilities[0].identifier, another_handler),
                        *reg.capabilities[1:],
                    ),
                )
            ]
    if case == "changed_step":
        newer = registration(document(version="2.0.0", edition=2))
        entries.append(
            replace(
                newer,
                tenant_steps=(
                    CompiledHandler(newer.tenant_steps[0].identifier, another_handler),
                    *newer.tenant_steps[1:],
                ),
            )
        )
    if case == "rewritten_lineage":
        entries = [registration(document(edition=2)), registration(document(version="2.0.0"))]
    with pytest.raises(ModuleEngineError):
        build(*entries, **kwargs)


def test_plain_manifest_is_not_a_registration_and_platform_is_checked():
    with pytest.raises(TypeError):
        Registry([canonical(document())])
    doc = document()
    doc["compatibility"]["platform"] = "=9.0.0"
    with pytest.raises(ModuleEngineError, match="incompatible"):
        inventory(doc)
    with pytest.raises(ModuleEngineError):
        inventory(document(required={"missing": "=1.0.0"}))
    with pytest.raises(ModuleEngineError):
        inventory(document(required={"depmod": "=2.0.0"}), document("depmod"))


def test_release_fingerprint_binds_code_schema_and_build():
    reg = registration(document())
    first = build(reg)
    altered = build(
        replace(
            reg,
            capabilities=(
                CompiledHandler(reg.capabilities[0].identifier, another_handler),
                *reg.capabilities[1:],
            ),
        )
    )
    assert first.fingerprint != altered.fingerprint
    other = Registry(
        [reg],
        platform_version="0.1.0-dev",
        build_identifier="different-build",
        schema_revisions=frozenset({"0004_notes"}),
    )
    assert first.fingerprint != other.fingerprint


def test_release_limits_and_noncompiled_handlers():
    def closure_factory():
        captured = 1

        def handler(*args):
            return captured

        return handler

    reg = registration(document())
    with pytest.raises(ModuleEngineError):
        build(replace(reg, activation=CompiledHandler("notes.activation.check", closure_factory())))
    with pytest.raises(ModuleEngineError):
        inventory(*(document(version=f"1.0.{i}") for i in range(11)))
    with pytest.raises(ModuleEngineError):
        inventory(*(document(f"module_{i}") for i in range(101)))


def test_builtin_registry_is_empty_and_wired_without_demo_handlers(settings):
    registry = builtin_registry()
    assert registry.packages == () and len(registry.fingerprint) == 64
    assert registry.fingerprint == builtin_registry().fingerprint
    app = create_app(settings)
    assert app.state.module_registry.summary()["packages"] == []
    paths = app.openapi()["paths"]
    assert not any("module" in path or "workspace-notes" in path for path in paths)


def test_handler_hash_is_independent_of_paths_and_line_numbers():
    from types import FunctionType

    from .helpers import never_execute

    original = CompiledHandler("notes.notes.list", never_execute)
    moved = FunctionType(
        never_execute.__code__.replace(co_filename="/different/build/path.py", co_firstlineno=999),
        never_execute.__globals__,
    )
    assert original.digest() == CompiledHandler(original.identifier, moved).digest()


def test_handler_hash_is_stable_across_process_hash_seeds():
    import os
    import subprocess
    import sys

    script = """from busiimu_platform.module_engine.registry import CompiledHandler
def handler(*args):
    return args[0] in {"alpha", "beta", "gamma", "delta"}
print(CompiledHandler("notes.notes.list", handler).digest())
"""
    results = []
    for seed in ["1", "22"]:
        results.append(
            subprocess.check_output(
                [sys.executable, "-c", script],
                env={**os.environ, "PYTHONHASHSEED": seed},
                text=True,
            ).strip()
        )
    assert results[0] == results[1]
