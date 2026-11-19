from dataclasses import replace

import pytest

from busiimu_platform.module_engine.errors import ModuleEngineError
from busiimu_platform.module_engine.registry import CompiledHandler, Registry, UpgradePath
from busiimu_platform.module_engine.release import release_registry
from busiimu_platform.workspace_notes.package import registration as legacy
from busiimu_platform.workspace_notes.v020.package import registration as current

SCHEMAS = frozenset(
    {
        "0003_module_engine",
        "0004_workspace_notes",
        "0005_module_lifecycle",
        "0006_module_updates",
        "0007_workspace_notes_category",
    }
)


def inventory(*registrations):
    return Registry(
        registrations,
        platform_version="0.1.0-dev",
        build_identifier="test-upgrades",
        schema_revisions=SCHEMAS,
    )


def alternative_configuration(configuration):
    return {**configuration, "default_category": "project"}


async def invalid_async_configuration(configuration):
    return configuration


def test_published_legacy_identity_and_registration_order_stay_stable():
    old = release_registry(frozenset({"0003_module_engine", "0004_workspace_notes"})).get(
        "workspace_notes", "0.1.0"
    )
    assert release_registry(SCHEMAS).get("workspace_notes", "0.1.0").digest == old.digest
    assert inventory(legacy(), current()).fingerprint == inventory(current(), legacy()).fingerprint
    path = release_registry(SCHEMAS).get("workspace_notes", "0.2.0").upgrades[0]
    original = {"maximum_body_length": 37}
    assert path.configuration.function(original) == {
        "maximum_body_length": 37,
        "default_category": "general",
    }
    assert original == {"maximum_body_length": 37}


@pytest.mark.parametrize(
    "source,identifier",
    [
        ("9.9.9", "workspace_notes.configuration.9_9_9_to_0_2_0"),
        ("0.2.0", "workspace_notes.configuration.0_2_0_to_0_2_0"),
        ("0.1.0", "other.configuration.0_1_0_to_0_2_0"),
    ],
)
def test_invalid_or_missing_source_adapter_is_rejected(source, identifier):
    registration = replace(
        current(),
        upgrades=(UpgradePath(source, CompiledHandler(identifier, alternative_configuration)),),
    )
    with pytest.raises(ModuleEngineError):
        inventory(legacy(), registration)


def test_duplicate_and_async_configuration_paths_are_rejected():
    current_registration = current()
    with pytest.raises(ModuleEngineError):
        inventory(
            legacy(), replace(current_registration, upgrades=current_registration.upgrades * 2)
        )
    path = current_registration.upgrades[0]
    with pytest.raises(ModuleEngineError):
        inventory(
            legacy(),
            replace(
                current_registration,
                upgrades=(
                    replace(
                        path,
                        configuration=CompiledHandler(
                            path.configuration.identifier, invalid_async_configuration
                        ),
                    ),
                ),
            ),
        )


def test_configuration_adapter_is_bound_into_package_identity():
    current_registration = current()
    path = current_registration.upgrades[0]
    changed = replace(
        current_registration,
        upgrades=(
            replace(
                path,
                configuration=CompiledHandler(
                    path.configuration.identifier, alternative_configuration
                ),
            ),
        ),
    )
    assert (
        inventory(legacy(), changed).get("workspace_notes", "0.2.0").digest
        != inventory(legacy(), current_registration).get("workspace_notes", "0.2.0").digest
    )


def test_default_confirmation_preserves_pre_3d_payload_shape():
    from busiimu_platform.module_engine.routes import ExecutionBody

    body = ExecutionBody(
        action="install",
        module_name="workspace_notes",
        target_version="0.1.0",
        plan_hash="1" * 64,
        release_fingerprint="2" * 64,
        expected_revision=0,
    )
    assert body.payload() == {
        "action": "install",
        "module_name": "workspace_notes",
        "target_version": "0.1.0",
        "configuration": None,
        "plan_hash": "1" * 64,
        "release_fingerprint": "2" * 64,
        "expected_revision": 0,
    }
    assert "confirm_retained_data" not in body.command()
