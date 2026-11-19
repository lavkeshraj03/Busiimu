"""Real update/uninstall/reinstall transactions against isolated PostgreSQL and HTTP."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from test_module_access_integration import command, create, installed, notes
from test_module_integration import execute, planned, recovery, scalar
from test_platform_integration import PASSWORD, invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.module_engine import lifecycle
from busiimu_platform.module_engine.registry import CompiledHandler
from busiimu_platform.workspace_notes.v020 import package as v020

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def development_entitlement(monkeypatch):
    monkeypatch.setenv("MODULE_ENTITLEMENT_POLICY", "development")


def maintenance_body(owner, tenant, action="update", **extra):
    fields = {"action": action, "module_name": "workspace_notes", **extra}
    if action == "update":
        fields.setdefault("target_version", "0.2.0")
    if action == "uninstall":
        fields.setdefault("confirm_retained_data", True)
    return planned(owner, tenant, fields)


@pytest.mark.parametrize("category", [None, "project"])
def test_update_preserves_content_configuration_identity_and_other_tenants(platform, category):
    owner, tenant = installed(platform)
    assert (
        command(owner, tenant, "configure", configuration={"maximum_body_length": 80}).status_code
        == 200
    )
    assert command(owner, tenant, "activate").status_code == 200
    first = create(owner, tenant, {"title": "Original", "body": "Retained content"})
    other = organization(owner)
    assert command(owner, other, "install").status_code == 201
    assert command(owner, other, "activate").status_code == 200
    assert create(owner, other, {"title": "Other tenant", "body": "Keep legacy"}).status_code == 201
    admin = platform[2]
    installation = scalar(
        admin, "SELECT id FROM module_engine.installations WHERE tenant_id=:tenant", tenant=tenant
    )
    assert (
        mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"action": "update", "module_name": "workspace_notes", "target_version": "0.2.0"},
        ).status_code
        == 409
    )
    assert command(owner, tenant, "suspend").status_code == 200
    config = (
        {"configuration": {"maximum_body_length": 80, "default_category": category}}
        if category
        else {}
    )
    body = maintenance_body(owner, tenant, **config)
    key = uuid4().hex
    updated = execute(owner, tenant, body, key)
    assert updated.status_code == 200, updated.text
    assert updated.json()["state"] == "SUSPENDED" and updated.json()["version"] == "0.2.0"
    assert execute(owner, tenant, body, key).json() == updated.json()
    assert execute(owner, tenant, body).status_code == 409
    assert notes(owner, tenant).status_code == 404
    expected = category or "general"
    configuration = owner.get(
        f"/api/v1/organizations/{tenant}/modules/workspace_notes/configuration"
    ).json()
    assert configuration["configuration"] == {
        "maximum_body_length": 80,
        "default_category": expected,
    }
    assert (
        scalar(
            admin,
            "SELECT id FROM module_engine.installations WHERE tenant_id=:tenant",
            tenant=tenant,
        )
        == installation
    )
    assert (
        scalar(
            admin,
            "SELECT count(*) FROM module_engine.applied_steps WHERE tenant_id=:tenant",
            tenant=tenant,
        )
        == 2
    )
    assert (
        scalar(
            admin,
            "SELECT category FROM workspace_notes.notes WHERE tenant_id=:tenant",
            tenant=other,
        )
        is None
    )
    assert command(owner, tenant, "activate").status_code == 200
    retained = notes(owner, tenant).json()["items"][0]
    assert retained["id"] == first.json()["id"] and retained["body"] == "Retained content"
    assert retained["category"] == expected
    created = create(owner, tenant, {"title": "V2", "body": "New content"})
    assert created.status_code == 201, created.text
    assert all(row["category"] == expected for row in notes(owner, tenant).json()["items"])
    assert notes(owner, other).json()["items"][0]["category"] is None


def test_default_new_install_is_v020_and_retained_reinstall_is_inactive(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(
        owner,
        tenant,
        {
            "action": "install",
            "module_name": "workspace_notes",
            "configuration": {"maximum_body_length": 100, "default_category": "project"},
        },
    )
    assert execute(owner, tenant, body).json()["version"] == "0.2.0"
    assert command(owner, tenant, "activate").status_code == 200
    key = uuid4().hex
    note = create(owner, tenant, key=key).json()
    admin = platform[2]
    identifier = scalar(admin, "SELECT id FROM module_engine.installations")
    workspace = scalar(admin, "SELECT id FROM workspace_notes.workspaces")
    assert command(owner, tenant, "suspend").status_code == 200
    body = maintenance_body(owner, tenant, "uninstall")
    uninstall_key = uuid4().hex
    removed = execute(owner, tenant, body, uninstall_key)
    assert removed.status_code == 200 and removed.json()["state"] == "UNINSTALLED", removed.text
    assert removed.json()["data_retained"] is True
    assert execute(owner, tenant, body, uninstall_key).json() == removed.json()
    assert notes(owner, tenant).status_code == create(owner, tenant, key=key).status_code == 404
    assert scalar(admin, "SELECT count(*) FROM workspace_notes.notes") == 1
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 2
    assert (
        mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"action": "install", "module_name": "workspace_notes", "target_version": "0.1.0"},
        ).status_code
        == 409
    )
    reinstalled = execute(
        owner,
        tenant,
        planned(owner, tenant, {"action": "install", "module_name": "workspace_notes"}),
    )
    assert reinstalled.status_code == 201 and reinstalled.json()["state"] == "INSTALLED", (
        reinstalled.text
    )
    assert reinstalled.json()["version"] == "0.2.0"
    assert notes(owner, tenant).status_code == 404
    assert scalar(admin, "SELECT id FROM module_engine.installations") == identifier
    assert scalar(admin, "SELECT id FROM workspace_notes.workspaces") == workspace
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 2
    assert owner.get(
        f"/api/v1/organizations/{tenant}/modules/workspace_notes/configuration"
    ).json()["configuration"] == {"maximum_body_length": 100, "default_category": "project"}
    assert command(owner, tenant, "activate").status_code == 200
    assert create(owner, tenant, key=key).json() == note
    assert notes(owner, tenant).json()["total"] == 1


@pytest.mark.parametrize("failure", ["upgrade", "audit"])
def test_failed_update_rolls_back_data_steps_and_configuration(platform, monkeypatch, failure):
    owner, tenant = installed(platform, activate=True)
    assert create(owner, tenant).status_code == 201
    assert command(owner, tenant, "suspend").status_code == 200
    body = maintenance_body(owner, tenant)
    key = uuid4().hex
    original = CompiledHandler.__getattribute__

    async def broken(scope, installation, configuration):
        await v020.upgrade(scope, installation, configuration)
        raise RuntimeError("Private migration diagnostics must not escape")

    def injected(handler, name):
        if name == "function" and original(handler, "identifier") == "workspace_notes.upgrade.v2":
            return broken
        return original(handler, name)

    append = lifecycle.audit.append

    async def audit_failure(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("Private audit diagnostic")
        return await append(connection, principal, request_id, action, *args, **kwargs)

    with monkeypatch.context() as patch:
        if failure == "upgrade":
            patch.setattr(CompiledHandler, "__getattribute__", injected)
        else:
            patch.setattr(lifecycle.audit, "append", audit_failure)
        failed = execute(owner, tenant, body, key)
    assert failed.status_code == 500, failed.text
    assert "Private" not in failed.text
    admin = platform[2]
    assert scalar(admin, "SELECT version FROM module_engine.installations") == "0.1.0"
    assert scalar(admin, "SELECT category FROM workspace_notes.notes") is None
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 1
    assert scalar(admin, "SELECT configuration_version FROM module_engine.installations") == 1
    assert notes(owner, tenant).status_code == 404
    assert execute(owner, tenant, body, key).status_code == 500
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(admin, "SELECT state FROM module_engine.installations") == "SUSPENDED"
    assert execute(owner, tenant, maintenance_body(owner, tenant)).status_code == 200
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 2


@pytest.mark.parametrize("action", ["update", "uninstall"])
def test_recent_authentication_is_required_and_renewable(platform, action):
    owner, tenant = installed(platform)
    with platform[2].begin() as connection:
        connection.execute(
            text("UPDATE identity.sessions SET reauthenticated_at=now()-interval '1 hour'")
        )
    fields = {"target_version": "0.2.0"} if action == "update" else {"confirm_retained_data": True}
    request = {"action": action, "module_name": "workspace_notes", **fields}
    assert mutate(owner, f"organizations/{tenant}/module-plans", request).status_code == 403
    assert mutate(owner, "auth/reauthentication", {"password": PASSWORD}).status_code == 204
    assert execute(owner, tenant, planned(owner, tenant, request)).status_code == 200


def test_recent_authentication_rechecked_between_intent_and_apply(platform, monkeypatch):
    owner, tenant = installed(platform)
    body = maintenance_body(owner, tenant)
    original = lifecycle.apply

    async def expire(*args):
        with platform[2].begin() as connection:
            connection.execute(
                text("UPDATE identity.sessions SET reauthenticated_at=now()-interval '1 hour'")
            )
        return await original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", expire)
        response = execute(owner, tenant, body)
    assert response.status_code == 500, response.text
    assert scalar(platform[2], "SELECT version FROM module_engine.installations") == "0.1.0"
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "FAILED"
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.applied_steps") == 1


@pytest.mark.parametrize("role", ["admin", "member"])
def test_current_owner_only_and_cross_tenant_maintenance(platform, role):
    owner, tenant = installed(platform)
    member, address = registered(platform)
    _, proof = invited(platform, owner, tenant, address, role)
    assert mutate(member, "invitation-acceptances", {"token": proof}).status_code == 200
    for action, fields in [
        ("update", {"target_version": "0.2.0"}),
        ("uninstall", {"confirm_retained_data": True}),
    ]:
        payload = {"action": action, "module_name": "workspace_notes", **fields}
        assert mutate(member, f"organizations/{tenant}/module-plans", payload).status_code == 403
        prepared = planned(owner, tenant, payload)
        assert execute(member, tenant, prepared).status_code == 403
        stranger, _ = registered(platform)
        assert execute(stranger, tenant, prepared).status_code == 404


@pytest.mark.parametrize("value", [None, False, 1, "true"])
def test_uninstall_requires_explicit_strict_confirmation(platform, value):
    owner, tenant = installed(platform)
    payload = {"action": "uninstall", "module_name": "workspace_notes"}
    if value is not None:
        payload["confirm_retained_data"] = value
    assert mutate(owner, f"organizations/{tenant}/module-plans", payload).status_code == 422
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 1


def test_update_refuses_implicit_target_downgrade_and_noop(platform):
    owner, tenant = installed(platform)
    assert (
        mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"action": "update", "module_name": "workspace_notes"},
        ).status_code
        == 422
    )
    assert execute(owner, tenant, maintenance_body(owner, tenant)).status_code == 200
    for target in ("0.1.0", "0.2.0"):
        assert (
            mutate(
                owner,
                f"organizations/{tenant}/module-plans",
                {"action": "update", "module_name": "workspace_notes", "target_version": target},
            ).status_code
            == 409
        )


@pytest.mark.parametrize("count", [1000, 1001])
def test_upgrade_has_a_bounded_retained_data_budget(platform, count):
    owner, tenant = installed(platform)
    with platform[2].begin() as connection:
        connection.execute(
            text("""INSERT INTO workspace_notes.notes
            (id,tenant_id,workspace_id,title,body,created_by)
            SELECT gen_random_uuid(),tenant_id,id,'Budget witness','',created_by
            FROM workspace_notes.workspaces CROSS JOIN generate_series(1,:count)"""),
            {"count": count},
        )
    response = execute(owner, tenant, maintenance_body(owner, tenant))
    assert response.status_code == (200 if count == 1000 else 500), response.text
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.notes") == count
    migrated = scalar(
        platform[2], "SELECT count(*) FROM workspace_notes.notes WHERE category IS NOT NULL"
    )
    assert migrated == (1000 if count == 1000 else 0)


def test_failed_uninstall_retains_and_restores_data(platform, monkeypatch):
    owner, tenant = installed(platform, activate=True)
    assert create(owner, tenant).status_code == 201
    assert command(owner, tenant, "suspend").status_code == 200
    append = lifecycle.audit.append

    async def fail(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("Injected uninstall audit failure")
        return await append(connection, principal, request_id, action, *args, **kwargs)

    body = maintenance_body(owner, tenant, "uninstall")
    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", fail)
        failed = execute(owner, tenant, body)
    assert failed.status_code == 500, failed.text
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.notes") == 1
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "SUSPENDED"
    assert command(owner, tenant, "activate").status_code == 200
    assert notes(owner, tenant).json()["total"] == 1


async def helper_setup(scope, installation, configuration):
    await scope.connection.execute(text("SELECT 1"))


async def helper_upgrade(scope, installation, configuration):
    await scope.connection.execute(text("SELECT 2"))


async def helper_health(scope, installation, configuration):
    return True


@pytest.mark.parametrize("kind", ["required", "optional"])
def test_pinned_dependencies_and_retained_optional_lock_cleanup(platform, monkeypatch, kind):
    import json
    from dataclasses import replace

    from busiimu_platform.module_engine import access
    from busiimu_platform.module_engine.manifest import canonical
    from busiimu_platform.module_engine.registry import Registry, UpgradePath
    from busiimu_platform.services import Services
    from busiimu_platform.workspace_notes.package import registration as legacy

    root = legacy()
    root_document = json.loads(root.manifest)
    root_document["dependencies" if kind == "required" else "optional_dependencies"] = {
        "helper_notes": "=0.1.0"
    }
    helper1 = json.loads(root.manifest.decode().replace("workspace_notes", "helper_notes"))
    helper1["migrations"]["schema_revisions"] = ["0004_workspace_notes"]
    helper2 = json.loads(
        v020.registration().manifest.decode().replace("workspace_notes", "helper_notes")
    )
    helper2["migrations"]["schema_revisions"] = [
        "0004_workspace_notes",
        "0007_workspace_notes_category",
    ]
    capabilities = tuple(
        CompiledHandler(c["name"], h.function)
        for c, h in zip(helper1["capabilities"], root.capabilities, strict=True)
    )
    first = replace(
        root,
        manifest=canonical(helper1),
        package_artifact=b"test-helper-v1",
        capabilities=capabilities,
        tenant_steps=(CompiledHandler("helper_notes.setup.v1", helper_setup),),
        activation=CompiledHandler("helper_notes.activation.check", helper_health),
    )
    second = replace(
        first,
        manifest=canonical(helper2),
        package_artifact=b"test-helper-v2",
        tenant_steps=(
            *first.tenant_steps,
            CompiledHandler("helper_notes.upgrade.v2", helper_upgrade),
        ),
        upgrades=(
            UpgradePath(
                "0.1.0",
                CompiledHandler(
                    "helper_notes.configuration.0_1_0_to_0_2_0", v020.upgrade_configuration
                ),
            ),
        ),
    )
    inventory = Registry(
        (replace(root, manifest=canonical(root_document)), first, second),
        platform_version="0.1.0-dev",
        build_identifier="maintenance-dependency-test",
        schema_revisions=frozenset(
            {
                "0003_module_engine",
                "0004_workspace_notes",
                "0005_module_lifecycle",
                "0006_module_updates",
                "0007_workspace_notes_category",
            }
        ),
    )

    async def registry(self, connection=None):
        return inventory

    monkeypatch.setattr(Services, "module_registry", registry)
    monkeypatch.setattr(lifecycle, "entitled", lambda svc, names: None)
    monkeypatch.setattr(access, "entitled", lambda svc, names: True)
    owner, _ = registered(platform)
    tenant = organization(owner)

    def helper(action, **extra):
        if action == "install":
            extra.setdefault("target_version", "0.1.0")
        if action == "uninstall":
            extra.setdefault("confirm_retained_data", True)
        return execute(
            owner,
            tenant,
            planned(owner, tenant, {"action": action, "module_name": "helper_notes", **extra}),
        )

    if kind == "optional":
        assert helper("install").status_code == 201
    assert command(owner, tenant, "install").status_code == 201
    assert (
        mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"action": "update", "module_name": "helper_notes", "target_version": "0.2.0"},
        ).status_code
        == 409
    )
    if kind == "required":
        assert (
            mutate(
                owner,
                f"organizations/{tenant}/module-plans",
                {
                    "action": "uninstall",
                    "module_name": "helper_notes",
                    "confirm_retained_data": True,
                },
            ).status_code
            == 409
        )
        assert (
            execute(owner, tenant, maintenance_body(owner, tenant, "uninstall")).status_code == 200
        )
        assert helper("uninstall").status_code == 200
    else:
        assert command(owner, tenant, "activate").status_code == 200
        append = lifecycle.audit.append

        async def failed_audit(connection, principal, request_id, action, *args, **kwargs):
            if action == "module.operation.succeeded":
                raise RuntimeError("Atomic optional lock rollback")
            return await append(connection, principal, request_id, action, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(lifecycle.audit, "append", failed_audit)
            failed = helper("uninstall")
        assert failed.status_code == 500, failed.text
        assert scalar(platform[2], "SELECT count(*) FROM module_engine.dependency_locks") == 1
        assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
        assert notes(owner, tenant).status_code == 200
        removed = helper("uninstall")
        assert removed.status_code == 200, removed.text
        assert scalar(platform[2], "SELECT count(*) FROM module_engine.dependency_locks") == 0
        assert notes(owner, tenant).status_code == 200
        assert helper("install").status_code == 201
        assert notes(owner, tenant).status_code == 200
        assert scalar(platform[2], "SELECT count(*) FROM module_engine.dependency_locks") == 1
        assert (
            scalar(
                platform[2],
                "SELECT state FROM module_engine.installations WHERE module_name='workspace_notes'",
            )
            == "ACTIVE"
        )
        assert scalar(platform[2], "SELECT count(*) FROM module_engine.applied_steps") == 2


def test_category_column_grants_are_narrow_and_tenant_scoped(platform):
    from sqlalchemy import create_engine
    from sqlalchemy.exc import DBAPIError

    owner, tenant = installed(platform, activate=True)
    assert create(owner, tenant).status_code == 201
    other = organization(owner)
    assert command(owner, other, "install").status_code == 201
    assert command(owner, other, "activate").status_code == 200
    assert create(owner, other).status_code == 201
    actor = owner.get("/api/v1/auth/session").json()["user_id"]
    runtime = create_engine(
        platform[3].database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    with runtime.begin() as connection:
        connection.execute(text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor})
        connection.execute(
            text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": tenant}
        )
        result = connection.execute(
            text("UPDATE workspace_notes.notes SET category=:category WHERE tenant_id=:other"),
            {"category": "project", "other": other},
        )
        assert result.rowcount == 0
        assert (
            connection.execute(text("UPDATE workspace_notes.notes SET category='project'")).rowcount
            == 1
        )
    assert (
        scalar(
            platform[2],
            "SELECT category FROM workspace_notes.notes WHERE tenant_id=:tenant",
            tenant=other,
        )
        is None
    )
    for column in ("title", "body"):
        with pytest.raises(DBAPIError), runtime.begin() as connection:
            connection.execute(text(f"UPDATE workspace_notes.notes SET {column}={column}"))
    runtime.dispose()


def test_category_downgrade_refuses_committed_v2_data(platform):
    import os
    import subprocess
    import sys
    from pathlib import Path

    owner, tenant = installed(platform)
    assert execute(owner, tenant, maintenance_body(owner, tenant)).status_code == 200
    assert command(owner, tenant, "activate").status_code == 200
    assert create(owner, tenant).status_code == 201
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0006_module_updates"],
        cwd=Path(__file__).resolve().parents[1],
        env=os.environ.copy(),
        capture_output=True,
    )
    assert result.returncode != 0
    assert notes(owner, tenant).json()["items"][0]["category"] == "general"
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.applied_steps") == 2


def test_missing_reviewed_update_adapter_fails_closed(platform, monkeypatch):
    from dataclasses import replace

    from busiimu_platform.module_engine.registry import Registry
    from busiimu_platform.services import Services
    from busiimu_platform.workspace_notes.package import registration as legacy

    owner, tenant = installed(platform)
    inventory = Registry(
        (legacy(), replace(v020.registration(), upgrades=())),
        platform_version="0.1.0-dev",
        build_identifier="missing-adapter-test",
        schema_revisions=frozenset(
            {
                "0003_module_engine",
                "0004_workspace_notes",
                "0005_module_lifecycle",
                "0006_module_updates",
                "0007_workspace_notes_category",
            }
        ),
    )

    async def registry(self, connection=None):
        return inventory

    monkeypatch.setattr(Services, "module_registry", registry)
    response = mutate(
        owner,
        f"organizations/{tenant}/module-plans",
        {"action": "update", "module_name": "workspace_notes", "target_version": "0.2.0"},
    )
    assert response.status_code == 409, response.text
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 1


def test_pre_3d_receipt_payload_replays_without_resolving_a_new_release(platform, monkeypatch):
    from busiimu_platform.module_engine.manifest import canonical, checksum
    from busiimu_platform.services import Services

    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)  # Explicit legacy 0.1.0 request with pre-3D fields.
    key = uuid4().hex
    result = execute(owner, tenant, body, key)
    assert result.status_code == 201, result.text
    expected = checksum(canonical({**body, "configuration": None}))
    assert scalar(platform[2], "SELECT payload_hash FROM module_engine.operations") == expected

    async def unavailable(self, connection=None):
        raise AssertionError("Historical replay must not re-resolve a release or rerun setup")

    monkeypatch.setattr(Services, "module_registry", unavailable)
    replay = execute(owner, tenant, body, key)
    assert replay.status_code == 201 and replay.json() == result.json(), replay.text
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 1
