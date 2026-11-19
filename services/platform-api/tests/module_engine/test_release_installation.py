import json
from importlib.resources import files

import pytest

from busiimu_platform.config import PlatformSettings
from busiimu_platform.module_engine.release import release_registry


def test_published_package_has_real_schema_handlers_and_no_unshipped_navigation():
    registry = release_registry(frozenset({"0003_module_engine", "0004_workspace_notes"}))
    package = registry.get("workspace_notes", "0.1.0")
    assert package.manifest.navigation_route is None
    assert [h.identifier for h in package.tenant_steps] == ["workspace_notes.setup.v1"]
    assert len(package.capabilities) == 2
    assert json.loads(
        files("busiimu_platform.workspace_notes").joinpath("manifest.json").read_bytes()
    )["navigation"] == {"enabled": False}
    with pytest.raises(ValueError):
        release_registry(frozenset({"0003_module_engine"}))


def test_development_entitlement_cannot_be_enabled_for_nonlocal_deployment():
    settings = PlatformSettings(
        app_env="production",
        database_url="postgresql+psycopg://runtime@localhost/test",
        identity_database_url="postgresql+psycopg://identity@localhost/test",
        redis_url="redis://localhost:6379",
        web_origin="https://example.test",
        rate_key="test-only-rate-key-with-32-characters",
        outbox_keys="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        module_entitlement_policy="development",
    )
    with pytest.raises(ValueError, match="Development module entitlements"):
        settings.validate_security()
