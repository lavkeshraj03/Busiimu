"""Verify bounded partner imports with a protocol fixture and a disposable Odoo 19 instance."""

import os
from uuid import uuid4

import pytest
from test_contacts_integration import create, get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.integrations import odoo

pytestmark = pytest.mark.integration


def configure(monkeypatch, tenant, *, origin="http://127.0.0.1:8069", key="LocalTestKeyOnly012345"):
    for name, value in {
        "ODOO_TENANT_ID": tenant,
        "ODOO_ORIGIN": origin,
        "ODOO_DATABASE": "odoo_connector_test",
        "ODOO_API_KEY": key,
    }.items():
        monkeypatch.setenv(name, value)


def import_path(tenant):
    return f"organizations/{tenant}/integrations/odoo/partner-imports"


def test_repeat_import_duplicate_conflict_and_tenant_authorization(platform, monkeypatch):
    owner, _ = registered(platform)
    other, email = registered(platform)
    tenant = organization(owner)
    foreign = organization(other)
    configure(monkeypatch, tenant)
    cursors = []

    async def fetch(settings, cursor):
        cursors.append(cursor)
        assert settings.odoo_tenant_id.hex == tenant.replace("-", "")
        return (
            [
                odoo.Partner(
                    id=10, name="New partner", is_company=True, email="new@example.com", phone=False
                ),
                odoo.Partner(
                    id=11,
                    name="Duplicate email",
                    is_company=False,
                    email="NEW@example.com",
                    phone=False,
                ),
                odoo.Partner(id=12, name="Malformed", is_company=False, email="bad", phone=False),
            ]
            if cursor == 0
            else []
        )

    monkeypatch.setattr(odoo, "fetch", fetch)
    key = uuid4().hex
    assert create(other, import_path(foreign), None).status_code == 404
    _, token = invited(platform, owner, tenant, email, "admin")
    assert mutate(other, "invitation-acceptances", {"token": token}).status_code == 200
    assert create(other, import_path(tenant), None).status_code == 403
    assert get(other, import_path(tenant)).status_code == 403
    first = create(owner, import_path(tenant), None, key)
    assert first.status_code == 201, first.text
    assert first.json() == {"id": first.json()["id"], "imported": 1, "skipped": 2, "more": False}
    assert create(owner, import_path(tenant), None, key).json() == first.json()
    assert create(owner, import_path(tenant), None).json()["imported"] == 0
    assert cursors == [0, 12]
    parties = get(owner, f"organizations/{tenant}/parties").json()["items"]
    assert len(parties) == 1 and not parties[0]["is_customer"] and not parties[0]["is_supplier"]
    assert parties[0]["kind"] == "organization"
    assert get(owner, import_path(tenant)).json()["total"] == 2
    assert get(other, f"organizations/{foreign}/parties").json()["total"] == 0


def test_live_disposable_odoo_read_and_import(platform, monkeypatch):
    if os.environ.get("RUN_ODOO_INTEGRATION") != "1":
        pytest.skip("Disposable Odoo 19 service is required")
    assert os.environ.get("TEST_ODOO_DATABASE") == "odoo_connector_test"
    owner, _ = registered(platform)
    tenant = organization(owner)
    configure(
        monkeypatch,
        tenant,
        origin=os.environ["TEST_ODOO_ORIGIN"],
        key=os.environ["TEST_ODOO_TOKEN"],
    )
    for _ in range(5):
        result = create(owner, import_path(tenant), None)
        assert result.status_code == 201, result.text
        if not result.json()["more"]:
            break
    else:
        pytest.fail("Disposable Odoo fixture exceeded the number of expected batches")
    parties = get(owner, f"organizations/{tenant}/parties?limit=100").json()["items"]
    assert any(row["display_name"] == "Busiimu disposable Odoo partner" for row in parties)
    assert create(owner, import_path(tenant), None).json()["imported"] == 0
