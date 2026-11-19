"""Activation, capability and suspension checks through actual tenant HTTP/SQL scopes."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text
from test_module_integration import execute, planned, recovery, scalar
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.module_engine import access, lifecycle

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def development_entitlement(monkeypatch):
    monkeypatch.setenv("MODULE_ENTITLEMENT_POLICY", "development")


def command(client, tenant, action, **fields):
    if action == "install" and "target_version" not in fields:
        fields["target_version"] = "0.1.0"
    return execute(
        client,
        tenant,
        planned(client, tenant, {"action": action, "module_name": "workspace_notes", **fields}),
    )


def installed(platform, activate=False):
    owner, _ = registered(platform)
    tenant = organization(owner)
    assert command(owner, tenant, "install").status_code == 201
    if activate:
        result = command(owner, tenant, "activate")
        assert result.status_code == 200, result.text
    return owner, tenant


def create(client, tenant, body=None, key=None):
    return mutate(
        client,
        f"organizations/{tenant}/workspace-notes",
        body or {"title": "A note", "body": "Plain text"},
        **{"Idempotency-Key": key or uuid4().hex},
    )


def notes(client, tenant, query=""):
    return client.get(f"/api/v1/organizations/{tenant}/workspace-notes" + query)


def test_lifecycle_and_note_replay(platform):
    owner, tenant = installed(platform)
    assert notes(owner, tenant).status_code == create(owner, tenant).status_code == 404
    preview = planned(owner, tenant, {"action": "activate", "module_name": "workspace_notes"})
    key = uuid4().hex
    activated = execute(owner, tenant, preview, key)
    assert activated.status_code == 200 and activated.json()["state"] == "ACTIVE", activated.text
    assert execute(owner, tenant, preview, key).json() == activated.json()
    assert execute(owner, tenant, preview).status_code == 409
    note_key = uuid4().hex
    first = create(owner, tenant, key=note_key)
    assert first.status_code == 201, first.text
    assert create(owner, tenant, key=note_key).json() == first.json()
    assert create(owner, tenant, {"title": "Changed", "body": ""}, note_key).status_code == 409
    assert notes(owner, tenant).json()["items"][0]["id"] == first.json()["id"]
    assert (
        scalar(
            platform[2],
            "SELECT count(*) FROM audit.events WHERE action='workspace_notes.note.created'",
        )
        == 1
    )
    status = owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()
    assert set(status["effective_capabilities"]) == {
        "workspace_notes.notes.list",
        "workspace_notes.notes.create",
    }
    assert status["navigation"] == []  # Published 0.1.0 has no UI route yet.
    assert command(owner, tenant, "suspend").json()["state"] == "SUSPENDED"
    assert (
        notes(owner, tenant).status_code == create(owner, tenant, key=note_key).status_code == 404
    )
    assert (
        command(owner, tenant, "configure", configuration={"maximum_body_length": 10}).status_code
        == 200
    )
    assert command(owner, tenant, "activate").status_code == 200
    assert create(owner, tenant, {"title": "Limit", "body": "x" * 11}).status_code == 422
    assert notes(owner, tenant).json()["total"] == 1


@pytest.mark.parametrize("role", ["admin", "member"])
def test_role_grants_revocation_and_two_organizations(platform, role):
    owner, tenant = installed(platform, activate=True)
    other = organization(owner)
    assert command(owner, other, "install").status_code == 201
    member, address = registered(platform)
    _, proof = invited(platform, owner, tenant, address, role)
    assert mutate(member, "invitation-acceptances", {"token": proof}).status_code == 200
    assert create(owner, tenant).status_code == 201
    assert notes(owner, other).status_code == create(owner, other).status_code == 404
    assert notes(member, tenant).json()["total"] == 1
    written = create(member, tenant)
    assert written.status_code == (201 if role == "admin" else 403), written.text
    assert (
        mutate(
            member,
            f"organizations/{tenant}/module-plans",
            {"action": "suspend", "module_name": "workspace_notes"},
        ).status_code
        == 403
    )
    assert notes(member, other).status_code == 404
    status = member.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()
    assert ("workspace_notes.notes.create" in status["effective_capabilities"]) == (role == "admin")
    with platform[2].begin() as connection:
        connection.execute(
            text("UPDATE tenancy.memberships SET status='removed' WHERE role=:role"), {"role": role}
        )
    assert notes(member, tenant).status_code == create(member, tenant).status_code == 404
    assert member.get(f"/api/v1/organizations/{tenant}/modules").status_code == 404


@pytest.mark.parametrize(
    "state", ["INSTALLED", "SUSPENDED", "FAILED", "UNINSTALLED", "ACTIVATING", "SUSPENDING"]
)
def test_inactive_state_direct_api_denial(platform, state):
    owner, tenant = installed(platform, activate=True)
    with platform[2].begin() as connection:
        connection.execute(
            text("UPDATE module_engine.installations SET state=:state"), {"state": state}
        )
    assert notes(owner, tenant).status_code == create(owner, tenant).status_code == 404
    assert (
        owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()[
            "effective_capabilities"
        ]
        == []
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("package_digest", "0" * 64),
        ("manifest_digest", "0" * 64),
        ("version", "9.9.9"),
        ("configuration_version", 2),
        ("current_operation", "receipt"),
    ],
)
def test_deployment_mismatch_fails_closed(platform, field, value):
    owner, tenant = installed(platform, activate=True)
    if field == "current_operation":
        value = scalar(
            platform[2], "SELECT id FROM module_engine.operations ORDER BY created_at LIMIT 1"
        )
    with platform[2].begin() as connection:
        connection.execute(
            text(f"UPDATE module_engine.installations SET {field}=:value"), {"value": value}
        )
    assert notes(owner, tenant).status_code == create(owner, tenant).status_code == 404
    assert (
        owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()[
            "effective_capabilities"
        ]
        == []
    )


def test_entitlement_revocation_denies_capabilities_but_allows_suspension(platform):
    owner, tenant = installed(platform, activate=True)
    platform[3].module_entitlement_policy = "disabled"
    assert notes(owner, tenant).status_code == create(owner, tenant).status_code == 404
    suspended = command(owner, tenant, "suspend")
    assert suspended.status_code == 200, suspended.text
    assert (
        mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"action": "activate", "module_name": "workspace_notes"},
        ).status_code
        == 409
    )


def test_note_contract_csrf_pagination_and_atomic_audit(platform, monkeypatch):
    owner, tenant = installed(platform, activate=True)
    assert (
        owner.post(
            f"/api/v1/organizations/{tenant}/workspace-notes", json={"title": "No CSRF", "body": ""}
        ).status_code
        == 403
    )
    for body in (
        {"title": "", "body": ""},
        {"title": "x" * 121, "body": ""},
        {"title": "Mass assignment", "body": "", "tenant_id": tenant},
        {"title": "Too large", "body": "x" * 2001},
    ):
        assert create(owner, tenant, body).status_code == 422
    for query in ("?limit=0", "?limit=101", "?offset=-1"):
        assert notes(owner, tenant, query).status_code == 422
    original = lifecycle.audit.append

    async def fail(connection, principal, request_id, action, *args, **kwargs):
        if action == "workspace_notes.note.created":
            raise RuntimeError("private audit failure")
        await original(connection, principal, request_id, action, *args, **kwargs)

    key = uuid4().hex
    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", fail)
        assert create(owner, tenant, key=key).status_code == 500
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.notes") == 0
    assert create(owner, tenant, key=key).status_code == 201
    # HTTP pagination is not limited to the legacy compiled list helper's first 100 rows.
    with platform[2].begin() as connection:
        connection.execute(
            text("""INSERT INTO workspace_notes.notes
            (id,tenant_id,workspace_id,title,body,created_by)
            SELECT gen_random_uuid(),tenant_id,id,'Page witness','',created_by
            FROM workspace_notes.workspaces CROSS JOIN generate_series(1,104)""")
        )
    first = notes(owner, tenant, "?limit=100").json()
    tail = notes(owner, tenant, "?limit=100&offset=100").json()
    assert first["total"] == 105 and len(first["items"]) == 100 and len(tail["items"]) == 5
    assert not {r["id"] for r in first["items"]} & {r["id"] for r in tail["items"]}


def test_activation_failure_and_safe_active_recovery(platform, monkeypatch):
    owner, tenant = installed(platform)
    original = access.eligible

    async def ineligible(*args):
        return False

    with monkeypatch.context() as patch:
        patch.setattr(access, "eligible", ineligible)
        failed = command(owner, tenant, "activate")
    assert failed.status_code == 500, failed.text
    assert notes(owner, tenant).status_code == 404
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "INSTALLED"
    assert command(owner, tenant, "activate").status_code == 200
    append = lifecycle.audit.append

    async def audit_failure(connection, principal, request_id, action, *args, **kwargs):
        if action == "module.operation.succeeded":
            raise RuntimeError("injected suspension audit failure")
        await append(connection, principal, request_id, action, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", audit_failure)
        failed = command(owner, tenant, "suspend")
    assert failed.status_code == 500
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "ACTIVE"
    with monkeypatch.context() as patch:
        patch.setattr(lifecycle.audit, "append", audit_failure)
        failed = command(owner, tenant, "suspend")
    platform[3].module_entitlement_policy = "disabled"
    assert recovery(owner, tenant, failed.json()["operation_id"])[0].status_code == 200
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "SUSPENDED"
    assert access.eligible is original


def test_suspension_and_write_are_serialized(platform):
    owner, tenant = installed(platform, activate=True)
    body = planned(owner, tenant, {"action": "suspend", "module_name": "workspace_notes"})
    csrf = owner.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {
        "Origin": "http://localhost:3000",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": uuid4().hex,
    }

    def write():
        return owner.post(
            f"/api/v1/organizations/{tenant}/workspace-notes",
            json={"title": "Concurrent", "body": ""},
            headers=headers,
        )

    def suspend():
        return owner.post(
            f"/api/v1/organizations/{tenant}/module-operations", json=body, headers=headers
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        w, s = pool.submit(write), pool.submit(suspend)
        results = w.result(), s.result()
    assert results[1].status_code == 200, results[1].text
    assert results[0].status_code in {201, 404}, results[0].text
    assert notes(owner, tenant).status_code == create(owner, tenant).status_code == 404
    assert scalar(platform[2], "SELECT count(*) FROM workspace_notes.notes") == (
        results[0].status_code == 201
    )


async def helper_setup(scope, installation, configuration):
    await scope.connection.execute(text("SELECT 1"))


async def helper_health(scope, installation, configuration):
    return True


@pytest.mark.parametrize("kind", ["required", "optional"])
def test_dependency_activation_suspension_and_guards(platform, monkeypatch, kind):
    import json
    from dataclasses import replace

    from busiimu_platform.module_engine.manifest import canonical
    from busiimu_platform.module_engine.registry import CompiledHandler, Registry
    from busiimu_platform.services import Services
    from busiimu_platform.workspace_notes.package import registration

    base = registration()
    root = json.loads(base.manifest)
    root["dependencies" if kind == "required" else "optional_dependencies"] = {
        "helper_notes": "=0.1.0"
    }
    root["navigation"] = {
        "enabled": True,
        "label": "Synthetic test route",
        "route": "/organizations/{organization_id}/modules/workspace_notes",
        "permissions": ["workspace_notes.note.read"],
    }
    helper = json.loads(base.manifest.decode().replace("workspace_notes", "helper_notes"))
    helper["migrations"]["schema_revisions"] = ["0004_workspace_notes"]
    helper_registration = replace(
        base,
        manifest=canonical(helper),
        package_artifact=b"test-helper",
        capabilities=tuple(
            CompiledHandler(c["name"], h.function)
            for c, h in zip(helper["capabilities"], base.capabilities, strict=True)
        ),
        tenant_steps=(CompiledHandler("helper_notes.setup.v1", helper_setup),),
        activation=CompiledHandler("helper_notes.activation.check", helper_health),
    )
    inventory = Registry(
        (
            replace(
                base, manifest=canonical(root), routes=frozenset({root["navigation"]["route"]})
            ),
            helper_registration,
        ),
        platform_version="0.1.0-dev",
        build_identifier="test-dependency-access",
        schema_revisions=frozenset(
            {"0003_module_engine", "0004_workspace_notes", "0005_module_lifecycle"}
        ),
    )

    async def registry(self, connection=None):
        return inventory

    monkeypatch.setattr(Services, "module_registry", registry)
    monkeypatch.setattr(lifecycle, "entitled", lambda svc, names: None)
    monkeypatch.setattr(access, "entitled", lambda svc, names: True)
    owner, _ = registered(platform)
    tenant = organization(owner)

    def helper_command(action):
        return execute(
            owner, tenant, planned(owner, tenant, {"module_name": "helper_notes", "action": action})
        )

    if kind == "optional":
        assert helper_command("install").status_code == 201
    assert command(owner, tenant, "install").status_code == 201
    if kind == "required":
        assert (
            mutate(
                owner,
                f"organizations/{tenant}/module-plans",
                {"action": "activate", "module_name": "workspace_notes"},
            ).status_code
            == 409
        )
    assert helper_command("activate").status_code == 200
    assert command(owner, tenant, "activate").status_code == 200
    assert notes(owner, tenant).status_code == 200
    visible = owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()
    assert visible["navigation"][0]["route"] == f"/organizations/{tenant}/modules/workspace_notes"
    preview = mutate(
        owner,
        f"organizations/{tenant}/module-plans",
        {"action": "suspend", "module_name": "helper_notes"},
    )
    if kind == "required":
        assert preview.status_code == 409
        # Even an unexpected external dependency-state change denies the consumer immediately.
        with platform[2].begin() as connection:
            connection.execute(
                text(
                    "UPDATE module_engine.installations SET state='SUSPENDED' "
                    "WHERE module_name='helper_notes'"
                )
            )
        assert notes(owner, tenant).status_code == 404
        assert (
            owner.get(f"/api/v1/organizations/{tenant}/modules/workspace_notes").json()[
                "effective_capabilities"
            ]
            == []
        )
    else:
        assert preview.status_code == 200
        assert helper_command("suspend").status_code == 200
        assert notes(owner, tenant).status_code == 200


def test_revoked_session_between_activation_intent_and_apply(platform, monkeypatch):
    owner, tenant = installed(platform)
    body = planned(owner, tenant, {"action": "activate", "module_name": "workspace_notes"})
    original = lifecycle.apply

    async def revoke(*args):
        with platform[2].begin() as connection:
            connection.execute(text("UPDATE identity.sessions SET revoked_at=now()"))
        await original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "apply", revoke)
        response = execute(owner, tenant, body)
    assert response.status_code in {401, 503}
    assert (
        scalar(platform[2], "SELECT status FROM module_engine.operations WHERE action='activate'")
        == "PENDING"
    )
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "ACTIVATING"
    assert notes(owner, tenant).status_code == 401


def test_activation_strict_body_and_stale_configuration_preview(platform):
    owner, tenant = installed(platform)
    body = planned(owner, tenant, {"action": "activate", "module_name": "workspace_notes"})
    for extra in ({"configuration": {"maximum_body_length": 1}}, {"target_version": "0.1.0"}):
        result = mutate(
            owner,
            f"organizations/{tenant}/module-plans",
            {"module_name": "workspace_notes", "action": "activate", **extra},
        )
        assert result.status_code == 422
    assert (
        command(owner, tenant, "configure", configuration={"maximum_body_length": 100}).status_code
        == 200
    )
    assert execute(owner, tenant, body).status_code == 409


def test_preview_never_runs_eligibility_or_changes_state(platform, monkeypatch):
    owner, tenant = installed(platform)

    async def forbidden(*args):
        raise AssertionError("Preview must not execute the compiled health adapter")

    monkeypatch.setattr(access, "eligible", forbidden)
    body = planned(owner, tenant, {"action": "activate", "module_name": "workspace_notes"})
    assert len(body["plan_hash"]) == 64
    assert scalar(platform[2], "SELECT state FROM module_engine.installations") == "INSTALLED"
    assert scalar(platform[2], "SELECT count(*) FROM module_engine.operations") == 1


def test_upgrade_preserves_existing_3b_module_data(platform):
    import os
    import subprocess
    import sys
    from pathlib import Path

    owner, tenant = installed(platform)
    admin = platform[2]
    identifier = scalar(admin, "SELECT id FROM module_engine.installations")
    package = scalar(admin, "SELECT package_digest FROM module_engine.installations")
    with admin.begin() as connection:
        connection.execute(
            text("""INSERT INTO workspace_notes.notes
            (id,tenant_id,workspace_id,title,body,created_by)
            SELECT gen_random_uuid(),tenant_id,id,'Upgrade witness','Retained 3B data',created_by
            FROM workspace_notes.workspaces""")
        )
    assert admin.url.database == "busiimu_test"
    for args in (["downgrade", "0004_workspace_notes"], ["upgrade", "head"], ["upgrade", "head"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=Path(__file__).resolve().parents[1],
            env=os.environ.copy(),
            check=True,
            capture_output=True,
        )
    assert scalar(admin, "SELECT id FROM module_engine.installations") == identifier
    assert scalar(admin, "SELECT package_digest FROM module_engine.installations") == package
    assert scalar(admin, "SELECT count(*) FROM module_engine.applied_steps") == 1
    assert command(owner, tenant, "activate").status_code == 200
    assert notes(owner, tenant).json()["items"][0]["body"] == "Retained 3B data"


def test_downgrade_refuses_incompatible_retained_lifecycle_history(platform):
    import os
    import subprocess
    import sys
    from pathlib import Path

    owner, tenant = installed(platform, activate=True)
    admin = platform[2]
    before = scalar(admin, "SELECT count(*) FROM module_engine.operations")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0004_workspace_notes"],
        cwd=Path(__file__).resolve().parents[1],
        env=os.environ.copy(),
        capture_output=True,
    )
    assert result.returncode != 0
    assert scalar(admin, "SELECT count(*) FROM module_engine.operations") == before
    assert (
        scalar(
            admin,
            "SELECT count(*) FROM platform.module_schema_revisions "
            "WHERE revision='0005_module_lifecycle'",
        )
        == 1
    )
    assert notes(owner, tenant).status_code == 200

    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[3] / "scripts/reset-integration-data.py"),
        ],
        env=os.environ.copy(),
        check=True,
        capture_output=True,
    )
    assert scalar(admin, "SELECT count(*) FROM module_engine.operations") == 0
    assert scalar(admin, "SELECT count(*) FROM identity.users") == 0
    assert scalar(admin, "SELECT count(*) FROM platform.foundation") == 1
