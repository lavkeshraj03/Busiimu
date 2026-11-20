"""Exercise Contacts through real tenant roles, migrations and the HTTP contract."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.contacts import service

pytestmark = pytest.mark.integration

PARTY = {
    "kind": "organization",
    "display_name": "  Shared trading partner  ",
    "email": "office@example.com",
    "is_customer": True,
    "is_supplier": True,
}
ADDRESS = {"label": "Office", "line1": "1 Test Street", "country_code": "IN"}


def parties(tenant):
    return f"organizations/{tenant}/parties"


def create(client, path, payload, key=None):
    return mutate(client, path, payload, **{"Idempotency-Key": key or uuid4().hex})


def get(client, path):
    return client.get(f"/api/v1/{path}")


def replace(client, path, payload, version):
    return mutate(client, path, payload, "PUT", **{"If-Match": version})


def new_party(client, root):
    result = create(client, root, PARTY)
    assert result.status_code == 201, result.text
    return f"{root}/{result.json()['id']}"


def test_party_roles_addresses_and_optimistic_replacement(platform):
    owner, _ = registered(platform)
    root = parties(organization(owner))
    path = new_party(owner, root)
    party = get(owner, path)
    assert party.headers["etag"] == '"1"'
    assert party.json()["version"] == 1
    assert party.json()["display_name"] == PARTY["display_name"].strip()
    assert party.json()["is_customer"] and party.json()["is_supplier"]
    assert get(owner, f"{root}?limit=1&offset=1").json() == {
        "items": [],
        "total": 1,
        "limit": 1,
        "offset": 1,
    }

    addresses = f"{path}/addresses"
    created = create(owner, addresses, ADDRESS)
    assert created.status_code == 201, created.text
    address = f"{addresses}/{created.json()['id']}"
    assert get(owner, address).headers["etag"] == '"1"'
    assert get(owner, addresses).json()["items"][0]["party_id"] == party.json()["id"]
    foreign_parent = new_party(owner, root)
    assert get(owner, f"{foreign_parent}/addresses/{created.json()['id']}").status_code == 404

    update = replace(owner, address, {**ADDRESS, "active": False}, '"1"')
    assert update.status_code == 200, update.text
    assert update.headers["etag"] == '"2"'
    assert replace(owner, address, ADDRESS, '"1"').status_code == 409
    fields = {"display_name": "Archived partner", "active": False, "is_supplier": True}
    result = replace(owner, path, fields, '"1"')
    assert result.status_code == 200, result.text
    assert result.json()["kind"] == "organization"
    assert result.headers["etag"] == '"2"'
    assert not result.json()["is_customer"]
    assert replace(owner, path, fields, '"1"').status_code == 409
    assert create(owner, addresses, ADDRESS).status_code == 409
    assert get(owner, f"{root}?active=true").json()["total"] == 1
    assert get(owner, f"{root}?active=false").json()["items"][0]["id"] == party.json()["id"]
    assert len(get(owner, addresses).json()["items"]) == 1


def test_permissions_tenant_scope_and_current_membership(platform):
    owner, _ = registered(platform)
    member, email = registered(platform)
    admin, admin_email = registered(platform)
    tenant = organization(owner)
    elsewhere = organization(member)
    root = parties(tenant)
    path = new_party(owner, root)
    assert get(member, root).status_code == 404
    assert get(member, f"{parties(elsewhere)}/{path.rsplit('/', 1)[1]}").status_code == 404
    for client, recipient, role in ((member, email, "member"), (admin, admin_email, "admin")):
        _, proof = invited(platform, owner, tenant, recipient, role)
        assert mutate(client, "invitation-acceptances", {"token": proof}).status_code == 200
    assert get(member, path).status_code == 200
    assert create(member, root, PARTY).status_code == 403
    assert replace(member, path, {"display_name": "Denied"}, '"1"').status_code == 403
    assert create(member, f"{path}/addresses", ADDRESS).status_code == 403
    assert create(admin, f"{path}/addresses", ADDRESS).status_code == 201
    assert admin.post(f"/api/v1/{root}", json=PARTY).status_code == 403

    people = get(owner, f"organizations/{tenant}/memberships").json()["items"]
    membership = next(row["id"] for row in people if row["email"] == email)
    assert (
        mutate(
            owner, f"organizations/{tenant}/memberships/{membership}", method="DELETE"
        ).status_code
        == 204
    )
    assert get(member, path).status_code == 404


def test_create_receipts_and_audit_are_atomic(platform, monkeypatch):
    owner, _ = registered(platform)
    tenant = organization(owner)
    root = parties(tenant)
    key = uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [
            job.result() for job in [pool.submit(create, owner, root, PARTY, key) for _ in range(2)]
        ]
    assert [result.status_code for result in results] == [201, 201]
    assert results[0].json() == results[1].json()
    assert create(owner, root, {**PARTY, "display_name": "Changed"}, key).status_code == 409
    path = f"{root}/{results[0].json()['id']}"
    address_key = uuid4().hex
    original = service.audit.append

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(service.audit, "append", fail)
        failure = create(owner, f"{path}/addresses", ADDRESS, address_key)
        assert failure.status_code == 500
        assert "synthetic audit failure" not in failure.text
    assert service.audit.append is original
    assert get(owner, f"{path}/addresses").json()["total"] == 0
    result = create(owner, f"{path}/addresses", ADDRESS, address_key)
    assert result.status_code == 201, result.text
    assert create(owner, f"{path}/addresses", ADDRESS, address_key).json() == result.json()
    events = get(owner, f"organizations/{tenant}/audit-events").json()["items"]
    contact_events = [row for row in events if row["action"].startswith("contacts.")]
    assert {row["action"]: row["resource_id"] for row in contact_events} == {
        "contacts.party.created": results[0].json()["id"],
        "contacts.address.created": result.json()["id"],
    }
    assert len(contact_events) == 2


def test_runtime_rls_and_retained_data_migration_guard(platform):
    owner, _ = registered(platform)
    tenant = organization(owner)
    other = organization(owner)
    path = new_party(owner, parties(tenant))
    party = path.rsplit("/", 1)[1]
    created = create(owner, f"{path}/addresses", ADDRESS)
    assert created.status_code == 201
    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0007_workspace_notes_category"],
        capture_output=True,
        text=True,
    )
    assert migration.returncode != 0
    assert "Retained Contacts data requires a forward repair" in migration.stderr
    assert get(owner, path).status_code == 200

    engine = create_engine(platform[3].database_url.get_secret_value(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            assert (
                connection.execute(text("SELECT count(*) FROM contacts.parties")).scalar_one() == 0
            )
            connection.execute(text("SELECT set_config('app.tenant_id',:t,true)"), {"t": other})
            connection.execute(
                text("SELECT set_config('app.actor_id',:a,true)"), {"a": str(uuid4())}
            )
            for table in ("parties", "addresses", "command_receipts"):
                assert (
                    connection.execute(text(f"SELECT count(*) FROM contacts.{table}")).scalar_one()
                    == 0
                )
            with pytest.raises(DBAPIError, match="ForeignKeyViolation"), connection.begin_nested():
                connection.execute(
                    text("""INSERT INTO contacts.addresses
                    (id,tenant_id,party_id,label,line1,country_code,active)
                    VALUES(:id,:tenant,:party,'office','Test Street','IN',true)"""),
                    {"id": uuid4(), "tenant": other, "party": party},
                )
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(text("DELETE FROM contacts.parties"))
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(text("UPDATE contacts.parties SET kind='person'"))
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(
                    text("UPDATE contacts.command_receipts SET request_hash='changed'")
                )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "  "},
        {"email": "bad"},
        {"is_customer": "true"},
        {"tenant_id": str(uuid4())},
        {"display_name": "bad\x00name"},
        {"kind": "unknown"},
    ],
)
def test_party_rejects_invalid_or_server_owned_values(platform, payload):
    owner, _ = registered(platform)
    root = parties(organization(owner))
    assert create(owner, root, {**PARTY, **payload}).status_code == 422
    assert get(owner, root).json()["total"] == 0
