"""Real roles and HTTP requests against the disposable integration database."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.module_engine import lifecycle
from busiimu_platform.workspace_notes import package as notes

pytestmark = pytest.mark.integration
COMMAND = {"action": "install", "module_name": "workspace_notes", "target_version": "0.1.0"}


@pytest.fixture(autouse=True)
def development_entitlement(monkeypatch):
    monkeypatch.setenv("MODULE_ENTITLEMENT_POLICY", "development")


def planned(client, tenant, command=None):
    command = command or COMMAND
    response = mutate(client, f"organizations/{tenant}/module-plans", command)
    assert response.status_code == 200, response.text
    plan = response.json()
    return {
        **command,
        **{key: plan[key] for key in ("plan_hash", "release_fingerprint", "expected_revision")},
    }


def execute(client, tenant, body, key=None):
    return mutate(
        client,
        f"organizations/{tenant}/module-operations",
        body,
        **{"Idempotency-Key": key or uuid4().hex},
    )


def scalar(admin, query, **params):
    with admin.connect() as connection:
        return connection.execute(text(query), params).scalar_one()


def detail(client, tenant, op):
    response = client.get(f"/api/v1/organizations/{tenant}/module-operations/{op}")
    assert response.status_code == 200, response.text
    return response.json()


def recovery(client, tenant, op, decision="restore", key=None):
    body = {"decision": decision, "expected_revision": detail(client, tenant, op)["revision"]}
    response = mutate(
        client,
        f"organizations/{tenant}/module-operations/{op}/recoveries",
        body,
        **{"Idempotency-Key": key or uuid4().hex},
    )
    return response, body


def test_install_configure_and_historical_replay(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert owner.get("/api/v1/module-catalogue").json()["packages"][0]["name"] == "workspace_notes"
    body = planned(owner, tenant)
    key = uuid4().hex
    first = execute(owner, tenant, body, key)
    assert first.status_code == 201, first.text
    assert first.json()["state"] == "INSTALLED"
    assert execute(owner, tenant, body, key).json() == first.json()
    assert execute(owner, tenant, {**body, "expected_revision": 99}, key).status_code == 409
    admin = platform[2]
    assert scalar(admin, "SELECT count(*) FROM workspace_notes.workspaces") == 1
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 1
    assert (
        scalar(admin, "SELECT count(*) FROM audit.events WHERE action='module.operation.succeeded'")
        == 1
    )
    config = {
        "action": "configure",
        "module_name": "workspace_notes",
        "configuration": {"maximum_body_length": 400},
    }
    change = planned(owner, tenant, config)
    changed = execute(owner, tenant, change)
    assert changed.status_code == 200, changed.text
    assert execute(owner, tenant, change).status_code == 409
    path = f"/api/v1/organizations/{tenant}/modules/workspace_notes/configuration"
    actual = owner.get(path)
    assert actual.json()["configuration"] == {"maximum_body_length": 400}
    assert actual.headers["etag"] == f'"{changed.json()["revision"]}"'
    assert execute(owner, tenant, body, key).json() == first.json()
    # Installation is not activation and 3B ships no business HTTP routes.
    assert owner.get(f"/api/v1/organizations/{tenant}/workspace-notes").status_code == 404
    assert (
        owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()[
            "effective_capabilities"
        ]
        == []
    )


@pytest.mark.parametrize("role", ["admin", "member"])
def test_owner_only_and_cross_tenant(platform, role):
    owner, _ = registered(platform)
    member, address = registered(platform)
    tenant = organization(owner)
    _, proof = invited(platform, owner, tenant, address, role)
    assert mutate(member, "invitation-acceptances", {"token": proof}).status_code == 200
    body = planned(owner, tenant)
    assert mutate(member, f"organizations/{tenant}/module-plans", COMMAND).status_code == 403
    assert execute(member, tenant, body).status_code == 403
    installed = execute(owner, tenant, body).json()
    for suffix in ("modules", "modules/workspace_notes"):
        assert member.get(f"/api/v1/organizations/{tenant}/{suffix}").status_code == 200
    for suffix in (
        "modules/workspace_notes/configuration",
        "module-operations",
        "module-operations/" + installed["operation_id"],
    ):
        assert member.get(f"/api/v1/organizations/{tenant}/{suffix}").status_code == 403
    stranger, _ = registered(platform)
    other = organization(stranger)
    assert (
        stranger.get(
            f"/api/v1/organizations/{other}/module-operations/{installed['operation_id']}"
        ).status_code
        == 404
    )
    assert execute(stranger, tenant, body).status_code == 404


@pytest.mark.parametrize(
    "extra",
    [
        {"tenant_id": str(uuid4())},
        {"entitled": True},
        {"manifest": {}},
        {"actor_id": str(uuid4())},
        {"action": "erase"},
        {"action": "uninstall"},
    ],
)
def test_closed_command_contract(platform, extra):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert (
        mutate(owner, f"organizations/{tenant}/module-plans", {**COMMAND, **extra}).status_code
        == 422
    )


def test_stale_release_configuration_and_csrf(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    assert (
        owner.post(
            f"/api/v1/organizations/{tenant}/module-operations",
            json=body,
            headers={"Idempotency-Key": uuid4().hex},
        ).status_code
        == 403
    )
    assert execute(owner, tenant, {**body, "release_fingerprint": "0" * 64}).status_code == 409
    for configuration in (
        {},
        {"maximum_body_length": 2001},
        {"maximum_body_length": True},
        {"maximum_body_length": 1, "password": "forbidden"},
    ):
        response = mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {**COMMAND, "configuration": configuration},
        )
        assert response.status_code in {409, 422}, response.text
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 0


def test_disabled_entitlement_denies_install(platform, monkeypatch):
    platform[3].module_entitlement_policy = "disabled"
    owner, _ = registered(platform)
    tenant = organization(owner)
    response = mutate(owner, f"organizations/{tenant}/module-plans", COMMAND)
    assert response.status_code == 409
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 0


def test_setup_failure_atomic_and_recovery_reuses_identity(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    # Failure after actual module DML but before markers/state/success audit.
    original = notes.setup

    async def broken(scope, installation, configuration):
        await original(scope, installation, configuration)
        raise RuntimeError("private SQL and configuration must not escape")

    # Keep the already-resolved package identity fixed; inject at the invocation seam.
    original_apply = lifecycle.apply
    from busiimu_platform.module_engine.registry import CompiledHandler

    original_function = CompiledHandler.__getattribute__

    def injected(handler, name):
        if (
            name == "function"
            and original_function(handler, "identifier") == "workspace_notes.setup.v1"
        ):
            return broken
        return original_function(handler, name)

    with monkeypatch.context() as patch:
        patch.setattr(CompiledHandler, "__getattribute__", injected)
        response = execute(owner, tenant, body)
    assert response.status_code == 500, response.text
    assert "private SQL" not in response.text
    op = response.json()["operation_id"]
    admin = platform[2]
    assert scalar(admin, "SELECT count(*) FROM workspace_notes.workspaces") == 0
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 0
    assert (
        scalar(admin, "SELECT count(*) FROM audit.events WHERE action='module.operation.succeeded'")
        == 0
    )
    installation = scalar(admin, "SELECT id FROM module_engine.installations")
    recovered, recovery_body = recovery(owner, tenant, op)
    assert recovered.status_code == 200, recovered.text
    assert scalar(admin, "SELECT state FROM module_engine.installations") == "UNINSTALLED"
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
    assert scalar(admin, "SELECT id FROM module_engine.installations") == installation
    assert scalar(admin, "SELECT count(*) FROM workspace_notes.workspaces") == 1
    assert lifecycle.apply is original_apply


def test_success_audit_failure_rolls_back_setup(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    original = lifecycle.audit.append

    async def broken(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("injected audit failure")
        return await original(connection, principal, request_id, action, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", broken)
        response = execute(owner, tenant, body)
    assert response.status_code == 500, response.text
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 0
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.applied_steps") == 0
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "FAILED"


def test_pending_get_never_executes_recovery_and_key_replay(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    key = uuid4().hex

    # Simulate process loss between committed intent and apply without killing TestClient.
    async def interrupted(*args):
        return None

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", interrupted)
        first = execute(owner, tenant, body, key)
    assert first.status_code == 409, first.text
    op = first.json()["operation_id"]
    for _ in range(2):
        assert detail(owner, tenant, op)["status"] == "PENDING"
        assert execute(owner, tenant, body, key).status_code == 409
    assert recovery(owner, tenant, op)[0].status_code == 409
    with platform[2].begin() as connection:
        connection.execute(
            text("UPDATE module_engine.operations SET deadline=clock_timestamp()-interval '1s'")
        )
    recovery_key = uuid4().hex
    recovered, recover_body = recovery(owner, tenant, op, "cancel", recovery_key)
    assert recovered.status_code == 200, recovered.text
    replay = mutate(
        owner,
        f"organizations/{tenant}/module-operations/{op}/recoveries",
        recover_body,
        **{"Idempotency-Key": recovery_key},
    )
    assert replay.json() == recovered.json()
    assert detail(owner, tenant, op)["status"] == "CANCELLED"
    assert execute(owner, tenant, body, key).status_code == 409
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201


def test_revocation_between_intent_and_apply_leaves_pending(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    original = lifecycle.apply

    async def revoke(*args):
        with platform[2].begin() as connection:
            connection.execute(text("UPDATE identity.sessions SET revoked_at=now()"))
        await original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", revoke)
        response = execute(owner, tenant, body)
    assert response.status_code in {401, 503}
    assert scalar(platform[2], "SELECT status FROM module_engine.operations") == "PENDING"
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 0


def test_concurrent_same_key_runs_setup_once(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    key = uuid4().hex
    # Stable CSRF value avoids issuing concurrent pre-session challenges.
    csrf = owner.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"Origin": "http://localhost:3000", "X-CSRF-Token": csrf, "Idempotency-Key": key}

    def send(_):
        return owner.post(
            f"/api/v1/organizations/{tenant}/module-operations", json=body, headers=headers
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, range(2)))
    assert {r.status_code for r in results} <= {201, 409}, [r.text for r in results]
    assert any(r.status_code == 201 for r in results)
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 1
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 1


def test_runtime_rls_pool_reset_and_privileges(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
    other = organization(owner)
    runtime = create_engine(
        platform[3].database_url.get_secret_value(), pool_size=1, max_overflow=0
    )
    admin = platform[2]
    actor = owner.get("/api/v1/auth/session").json()["user_id"]
    with admin.begin() as connection:
        connection.execute(
            text("""INSERT INTO workspace_notes.notes
            (id,tenant_id,workspace_id,title,body,created_by)
            SELECT :id,tenant_id,id,'RLS witness','Retained test note',:actor
            FROM workspace_notes.workspaces"""),
            {"id": uuid4(), "actor": actor},
        )
    tables = [
        "module_engine." + name
        for name in (
            "installations",
            "operations",
            "operation_items",
            "dependency_locks",
            "applied_steps",
        )
    ]
    tables += ["workspace_notes.workspaces", "workspace_notes.notes"]
    for table in tables:
        with runtime.begin() as connection:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
            connection.execute(
                text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor}
            )
            connection.execute(
                text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": other}
            )
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        with runtime.begin() as connection:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        assert scalar(
            admin,
            """SELECT c.relrowsecurity AND c.relforcerowsecurity
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname||'.'||c.relname=:table""",
            table=table,
        )
        with pytest.raises(DBAPIError), runtime.begin() as connection:
            connection.execute(text(f"TRUNCATE {table}"))
    for sql in (
        "CREATE TABLE module_engine.untrusted(id int)",
        "DELETE FROM module_engine.applied_steps",
        "UPDATE audit.events SET outcome=outcome",
        "INSERT INTO platform.module_schema_revisions VALUES('9999_forged')",
    ):
        with pytest.raises(DBAPIError), runtime.begin() as connection:
            connection.execute(text(sql))
    with pytest.raises(DBAPIError), runtime.begin() as connection:
        connection.execute(text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor})
        connection.execute(
            text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": other}
        )
        installation = scalar(admin, "SELECT id FROM module_engine.installations")
        connection.execute(
            text("""INSERT INTO workspace_notes.workspaces
            (id,tenant_id,installation_id,created_by) VALUES(:id,:tenant,:installation,:actor)"""),
            {"id": uuid4(), "tenant": other, "installation": installation, "actor": actor},
        )
    with runtime.begin() as connection:
        assert (
            connection.execute(text("SELECT count(*) FROM workspace_notes.notes")).scalar_one() == 0
        )
        connection.execute(
            text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": tenant}
        )
        assert (
            connection.execute(text("SELECT count(*) FROM workspace_notes.notes")).scalar_one() == 0
        )
    with pytest.raises(DBAPIError), runtime.begin() as connection:
        connection.execute(text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor})
        connection.execute(
            text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": other}
        )
        connection.execute(
            text("""INSERT INTO workspace_notes.notes
            (id,tenant_id,workspace_id,title,body,created_by)
            VALUES(:id,:tenant,:workspace,'Forged','',:actor)"""),
            {
                "id": uuid4(),
                "tenant": tenant,
                "actor": actor,
                "workspace": scalar(admin, "SELECT id FROM workspace_notes.workspaces"),
            },
        )
    runtime.dispose()


def test_failed_configuration_restores_prior_snapshot(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
    command = {
        "action": "configure",
        "module_name": "workspace_notes",
        "configuration": {"maximum_body_length": 100},
    }
    body = planned(owner, tenant, command)
    original = lifecycle.audit.append

    async def broken(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("rollback configuration")
        return await original(connection, principal, request_id, action, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", broken)
        failed = execute(owner, tenant, body)
    assert failed.status_code == 500
    assert (
        scalar(
            platform[2],
            "SELECT configuration->>'maximum_body_length' FROM module_engine.installations",
        )
        == "2000"
    )
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "INSTALLED"
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 1


def test_apply_timeout_is_durable_and_bounded(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    import time

    from busiimu_platform.module_engine.registry import CompiledHandler

    original = CompiledHandler.__getattribute__

    async def slow(scope, installation, configuration):
        await notes.setup(scope, installation, configuration)
        await scope.connection.execute(text("SELECT pg_sleep(6)"))

    def injected(handler, name):
        if name == "function" and original(handler, "identifier") == "workspace_notes.setup.v1":
            return slow
        return original(handler, name)

    started = time.monotonic()
    with monkeypatch.context() as patch:
        patch.setattr(CompiledHandler, "__getattribute__", injected)
        failed = execute(owner, tenant, body)
    assert time.monotonic() - started < 9
    assert failed.status_code == 500, failed.text
    assert failed.json()["error"]["code"] in {"apply_timeout", "apply_failed"}
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 0
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    # The pool remains usable after PostgreSQL terminates/cancels the apply transaction.
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201


def test_membership_change_between_intent_and_apply(platform, monkeypatch):
    owner, _ = registered(platform)
    successor, address = registered(platform)
    tenant = organization(owner)
    _, proof = invited(platform, owner, tenant, address, "admin")
    assert mutate(successor, "invitation-acceptances", {"token": proof}).status_code == 200
    successor_id = successor.get("/api/v1/auth/session").json()["user_id"]
    body = planned(owner, tenant)
    original = lifecycle.apply

    async def transfer(*args):
        with platform[2].begin() as conn:
            conn.execute(text("UPDATE tenancy.memberships SET role='admin' WHERE role='owner'"))
            conn.execute(
                text("UPDATE tenancy.memberships SET role='owner' WHERE user_id=:user"),
                {"user": successor_id},
            )
        await original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", transfer)
        response = execute(owner, tenant, body)
    assert response.status_code in {403, 503}
    assert scalar(platform[2], "SELECT status FROM module_engine.operations") == "PENDING"
    assert owner.get(f"/api/v1/organizations/{tenant}/module-operations").status_code == 403
    op = successor.get(f"/api/v1/organizations/{tenant}/module-operations").json()["items"][0]["id"]
    with platform[2].begin() as conn:
        conn.execute(
            text("UPDATE module_engine.operations SET deadline=clock_timestamp()-interval '1s'")
        )
    assert recovery(successor, tenant, op)[0].status_code == 200


def test_forward_upgrade_preserves_phase2(platform):
    import os
    import subprocess
    import sys
    from pathlib import Path

    owner, _ = registered(platform)
    tenant = organization(owner)
    admin = platform[2]
    before = tuple(
        scalar(admin, f"SELECT count(*) FROM {table}")
        for table in (
            "identity.users",
            "tenancy.organizations",
            "tenancy.memberships",
            "audit.events",
        )
    )
    api = Path(__file__).resolve().parents[1]
    # Only this disposable database may be downgraded; no Phase 3 data exists yet.
    assert admin.url.database == "busiimu_test"
    for args in (["downgrade", "0002_platform"], ["upgrade", "head"], ["upgrade", "head"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=api,
            env=os.environ.copy(),
            check=True,
            capture_output=True,
        )
    after = tuple(
        scalar(admin, f"SELECT count(*) FROM {table}")
        for table in (
            "identity.users",
            "tenancy.organizations",
            "tenancy.memberships",
            "audit.events",
        )
    )
    assert before == after
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201


async def dependency_setup(scope, installation, configuration):
    # Synthetic test package; a transactional setup witness, never published in production.
    await scope.connection.execute(text("SELECT 1"))


def test_dependency_closure_is_atomic(platform, monkeypatch):
    import json
    from dataclasses import replace
    from importlib.resources import files

    from busiimu_platform.module_engine.manifest import canonical
    from busiimu_platform.module_engine.registry import CompiledHandler, Registry
    from busiimu_platform.services import Services

    base = notes.registration()
    root = json.loads(base.manifest)
    root["dependencies"] = {"test_dependency": "=0.1.0"}
    dependency = json.loads(
        files("busiimu_platform.workspace_notes")
        .joinpath("manifest.json")
        .read_text()
        .replace("workspace_notes", "test_dependency")
    )
    dependency["migrations"]["schema_revisions"] = ["0004_workspace_notes"]
    dep = replace(
        base,
        manifest=canonical(dependency),
        package_artifact=b"test dependency",
        capabilities=tuple(
            CompiledHandler(c["name"], h.function)
            for c, h in zip(dependency["capabilities"], base.capabilities, strict=True)
        ),
        tenant_steps=(CompiledHandler("test_dependency.setup.v1", dependency_setup),),
        activation=CompiledHandler("test_dependency.activation.check", notes.activation),
    )
    inventory = Registry(
        (replace(base, manifest=canonical(root)), dep),
        platform_version="0.1.0-dev",
        build_identifier="test-only-closure",
        schema_revisions=frozenset({"0003_module_engine", "0004_workspace_notes"}),
    )

    async def registry(self, connection=None):
        return inventory

    monkeypatch.setattr(Services, "module_registry", registry)
    monkeypatch.setattr(lifecycle, "entitled", lambda svc, names: None)
    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    assert len(body["plan_hash"]) == 64
    original = lifecycle.audit.append

    async def broken(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("rollback entire dependency closure")
        return await original(connection, principal, request_id, action, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", broken)
        failed = execute(owner, tenant, body)
    assert failed.status_code == 500
    admin = platform[2]
    assert (
        scalar(admin, "SELECT count(*) FROM module_engine.installations WHERE state='FAILED'") == 2
    )
    for table in (
        "workspace_notes.workspaces",
        "module_engine.applied_steps",
        "module_engine.dependency_locks",
    ):
        assert scalar(admin, f"SELECT count(*) FROM {table}") == 0
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
    assert (
        scalar(admin, "SELECT count(*) FROM module_engine.installations WHERE state='INSTALLED'")
        == 2
    )
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 2
    assert scalar(admin, "SELECT count(*) FROM module_engine.dependency_locks") == 1


@pytest.mark.parametrize("change", ["release", "entitlement"])
def test_authority_and_release_rechecked_after_intent(platform, monkeypatch, change):
    from busiimu_platform.module_engine.registry import Registry
    from busiimu_platform.services import Services

    owner, _ = registered(platform)
    tenant = organization(owner)
    body = planned(owner, tenant)
    original = lifecycle.apply
    changed_registry = Registry(
        (notes.registration(),),
        platform_version="0.1.0-dev",
        build_identifier="changed-test-release",
        schema_revisions=frozenset({"0003_module_engine", "0004_workspace_notes"}),
    )

    async def registry(self, connection=None):
        return changed_registry

    async def changed(*args):
        if change == "release":
            monkeypatch.setattr(Services, "module_registry", registry)
            await original(*args)
        else:
            settings = args[0].settings
            settings.module_entitlement_policy = "disabled"
            try:
                await original(*args)
            finally:
                settings.module_entitlement_policy = "development"

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", changed)
        response = execute(owner, tenant, body)
    assert response.status_code == 500, response.text
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.workspaces") == 0
    assert scalar(platform[2], "SELECT status FROM module_engine.operations") == "FAILED"


@pytest.mark.parametrize("corrupt", [False, True])
def test_retained_reinstall_preserves_setup_and_package_identity(platform, corrupt):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
    admin = platform[2]
    installation = scalar(admin, "SELECT id FROM module_engine.installations")
    # Only a fixture creates the retained tombstone: uninstall HTTP remains Phase 3D.
    with admin.begin() as connection:
        connection.execute(
            text("UPDATE module_engine.installations SET state='UNINSTALLED',revision=revision+1")
        )
        if corrupt:
            connection.execute(
                text("UPDATE module_engine.installations SET package_digest=:digest"),
                {"digest": "0" * 64},
            )
    if corrupt:
        assert mutate(owner, f"organizations/{tenant}/module-plans", COMMAND).status_code == 409
    else:
        assert execute(owner, tenant, planned(owner, tenant)).status_code == 201
        assert scalar(admin, "SELECT id FROM module_engine.installations") == installation
        assert scalar(admin, "SELECT count(*) FROM workspace_notes.workspaces") == 1
        assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 1
