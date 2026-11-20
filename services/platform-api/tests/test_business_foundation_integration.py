"""Verify the seven shared business resources through HTTP and runtime SQL roles."""

import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_contacts_integration import create, get, replace
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.tenant_records import audit

pytestmark = pytest.mark.integration


def base(tenant):
    return f"organizations/{tenant}"


def add(client, path, body):
    result = create(client, path, body)
    assert result.status_code == 201, result.text
    return result.json()["id"]


def test_shared_foundation_round_trip_through_domain_apis(platform):
    owner, _ = registered(platform)
    root = base(organization(owner))
    company = {"code": "MAIN", "display_name": "Main Company"}
    company_id = add(owner, f"{root}/companies", company)
    branch = {"code": "WEST", "display_name": "West Branch", "company_id": company_id}
    branch_id = add(owner, f"{root}/branches", branch)

    unit = {"code": "EA", "display_name": "Each", "symbol": "ea"}
    unit_id = add(owner, f"{root}/units", unit)
    currency = {"code": "INR", "display_name": "Indian Rupee", "minor_units": 2}
    currency_id = add(owner, f"{root}/currencies", currency)
    tax_reference = {"code": "STANDARD", "display_name": "Standard reference", "jurisdiction": "IN"}
    tax_id = add(owner, f"{root}/tax-references", tax_reference)
    product = {
        "code": "SHIRT",
        "display_name": "Cotton Shirt",
        "description": "Crew neck",
        "unit_id": unit_id,
        "tax_reference_id": tax_id,
    }
    product_id = add(owner, f"{root}/products", product)
    variant = {
        "sku": "SHIRT-BLUE-S",
        "display_name": "Blue, Small",
        "product_id": product_id,
        "attributes": {"color": "Blue", "size": "Small"},
    }
    variant_id = add(owner, f"{root}/variants", variant)

    resources = {
        "companies": (company_id, company),
        "branches": (branch_id, branch),
        "units": (unit_id, unit),
        "currencies": (currency_id, currency),
        "tax-references": (tax_id, tax_reference),
        "products": (product_id, product),
        "variants": (variant_id, variant),
    }
    for collection, (identifier, body) in resources.items():
        path = f"{root}/{collection}"
        detail = get(owner, f"{path}/{identifier}")
        assert detail.status_code == 200, detail.text
        assert detail.headers["etag"] == '"1"'
        assert detail.json()["active"]
        assert all(detail.json()[key] == value for key, value in body.items())
        assert get(owner, f"{path}?limit=1&offset=1").json() == {
            "items": [],
            "total": 1,
            "limit": 1,
            "offset": 1,
        }
        assert create(owner, path, body).status_code == 409

    assert get(owner, f"{root}/branches?parent_id={company_id}").json()["total"] == 1
    assert get(owner, f"{root}/branches?parent_id={uuid4()}").json()["total"] == 0
    assert get(owner, f"{root}/variants?parent_id={product_id}").json()["total"] == 1
    assert get(owner, f"{root}/products?parent_id={product_id}").status_code == 422

    replaceable = {
        "companies": {},
        "branches": {},
        "units": {"symbol": "pc"},
        "currencies": {},
        "tax-references": {},
        "products": {"unit_id": unit_id, "tax_reference_id": tax_id},
        "variants": {"attributes": {"color": "Ocean Blue"}},
    }
    for collection, (identifier, _) in resources.items():
        path = f"{root}/{collection}/{identifier}"
        edit = {"display_name": "Renamed", **replaceable[collection]}
        edited = replace(owner, path, edit, '"1"')
        assert edited.status_code == 200, edited.text
        assert edited.headers["etag"] == '"2"'
        assert edited.json()["id"] == identifier
        assert replace(owner, path, edit, '"1"').status_code == 409
        assert replace(owner, path, {**edit, "tenant_id": str(uuid4())}, '"2"').status_code == 422
    assert get(owner, f"{root}/variants/{variant_id}").json()["attributes"] == {
        "color": "Ocean Blue"
    }

    audit_items = get(owner, f"{root}/audit-events?limit=100").json()["items"]
    names = {
        "organization.company",
        "organization.branch",
        "reference_data.unit",
        "reference_data.currency",
        "reference_data.tax_reference",
        "catalogue.product",
        "catalogue.variant",
    }
    assert {row["action"] for row in audit_items} >= {
        f"{name}.{action}" for name in names for action in ("created", "updated")
    }
    assert all("display_name" not in row for row in audit_items)


def test_permission_changes_isolation_and_reference_eligibility(platform):
    owner, _ = registered(platform)
    member, member_email = registered(platform)
    admin, admin_email = registered(platform)
    tenant = organization(owner)
    other = organization(member)
    root, unrelated = base(tenant), base(other)
    company = {"code": "SAME", "display_name": "Company"}
    unit = {"code": "EA", "display_name": "Each"}
    company_id = add(owner, f"{root}/companies", company)
    unit_id = add(owner, f"{root}/units", unit)
    product = {"code": "PRODUCT", "display_name": "Product", "unit_id": unit_id}
    product_id = add(owner, f"{root}/products", product)
    assert get(member, f"{root}/companies").status_code == 404
    assert get(member, f"{unrelated}/companies/{company_id}").status_code == 404
    assert add(member, f"{unrelated}/companies", company) != company_id
    assert (
        create(
            member,
            f"{unrelated}/branches",
            {"code": "B", "display_name": "Foreign branch", "company_id": company_id},
        ).status_code
        == 404
    )
    assert create(member, f"{unrelated}/products", product).status_code == 404
    assert (
        create(
            member,
            f"{unrelated}/variants",
            {"sku": "S", "display_name": "Foreign variant", "product_id": product_id},
        ).status_code
        == 404
    )

    for client, email, role in ((member, member_email, "member"), (admin, admin_email, "admin")):
        _, token = invited(platform, owner, tenant, email, role)
        assert mutate(client, "invitation-acceptances", {"token": token}).status_code == 200
    for collection, identifier, body in (
        ("companies", company_id, company),
        ("units", unit_id, unit),
        ("products", product_id, product),
    ):
        assert get(member, f"{root}/{collection}/{identifier}").status_code == 200
        assert create(member, f"{root}/{collection}", body).status_code == 403
        assert admin.post(f"/api/v1/{root}/{collection}", json=body).status_code == 403
    archived = replace(
        admin,
        f"{root}/units/{unit_id}",
        {"display_name": "Each", "active": False},
        '"1"',
    )
    assert archived.status_code == 200, archived.text
    assert get(admin, f"{root}/units?active=true").json()["total"] == 0
    assert get(admin, f"{root}/units?active=false").json()["total"] == 1
    assert get(admin, f"{root}/products/{product_id}").json()["unit_id"] == unit_id
    assert create(admin, f"{root}/products", {**product, "code": "ANOTHER"}).status_code == 409

    members = get(owner, f"{root}/memberships").json()["items"]
    membership = next(row["id"] for row in members if row["email"] == admin_email)
    assert (
        mutate(owner, f"{root}/memberships/{membership}", {"role": "member"}, "PATCH").status_code
        == 204
    )
    assert (
        replace(
            admin,
            f"{root}/companies/{company_id}",
            {"display_name": "Denied"},
            '"1"',
        ).status_code
        == 403
    )


def test_closed_contracts_and_atomic_create_retry(platform, monkeypatch):
    owner, _ = registered(platform)
    root = base(organization(owner))
    schema = owner.get("/api/v1/openapi.json").json()
    path = "/api/v1/organizations/{organization_id}/currencies"
    body_schema = schema["paths"][path]["post"]["requestBody"]["content"]["application/json"][
        "schema"
    ]
    assert body_schema["$ref"].endswith("/NewCurrency")
    currency = {"code": "INR", "display_name": "Indian Rupee", "minor_units": 2}
    for change in (
        {"code": "inr"},
        {"minor_units": True},
        {"minor_units": 10},
        {"id": str(uuid4())},
    ):
        assert create(owner, f"{root}/currencies", {**currency, **change}).status_code == 422
    key = uuid4().hex

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(audit, "append", fail)
        error = create(owner, f"{root}/currencies", currency, key)
        assert error.status_code == 500
        assert "synthetic audit failure" not in error.text
    assert get(owner, f"{root}/currencies").json()["total"] == 0
    once = create(owner, f"{root}/currencies", currency, key)
    assert once.status_code == 201, once.text
    assert create(owner, f"{root}/currencies", currency, key).json() == once.json()
    assert (
        create(owner, f"{root}/currencies", {**currency, "minor_units": 0}, key).status_code == 409
    )
    assert (
        replace(
            owner,
            f"{root}/currencies/{once.json()['id']}",
            currency,
            '"1"',
        ).status_code
        == 422
    )

    unit_id = add(owner, f"{root}/units", {"code": "EA", "display_name": "Each"})
    product_id = add(
        owner, f"{root}/products", {"code": "P", "display_name": "Product", "unit_id": unit_id}
    )
    assert (
        create(
            owner,
            f"{root}/variants",
            {
                "sku": "SKU",
                "display_name": "Variant",
                "product_id": product_id,
                "attributes": {"color": "value\x00"},
            },
        ).status_code
        == 422
    )


def test_runtime_policies_and_data_bearing_downgrade_guard(platform):
    owner, _ = registered(platform)
    tenant, other = organization(owner), organization(owner)
    root = base(tenant)
    company = add(owner, f"{root}/companies", {"code": "CO", "display_name": "Company"})
    unit = add(owner, f"{root}/units", {"code": "EA", "display_name": "Each"})
    add(owner, f"{root}/products", {"code": "P", "display_name": "Product", "unit_id": unit})
    revision = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0008_contacts"],
        capture_output=True,
        text=True,
    )
    assert revision.returncode != 0
    assert "Retained business foundation data requires a forward repair" in revision.stderr
    assert get(owner, f"{root}/companies/{company}").status_code == 200

    engine = create_engine(platform[3].database_url.get_secret_value(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            assert (
                connection.execute(text("SELECT count(*) FROM catalogue.products")).scalar_one()
                == 0
            )
            connection.execute(text("SELECT set_config('app.tenant_id',:t,true)"), {"t": other})
            connection.execute(
                text("SELECT set_config('app.actor_id',:a,true)"), {"a": str(uuid4())}
            )
            for table in ("organization.companies", "reference_data.units", "catalogue.products"):
                assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
            with pytest.raises(DBAPIError, match="ForeignKeyViolation"), connection.begin_nested():
                connection.execute(
                    text("""INSERT INTO organization.branches
                    (id,tenant_id,company_id,code,display_name,active)
                    VALUES (:id,:tenant,:company,'OUT','Out of scope',true)"""),
                    {"id": uuid4(), "tenant": other, "company": company},
                )
            with pytest.raises(DBAPIError, match="ForeignKeyViolation"), connection.begin_nested():
                connection.execute(
                    text("""INSERT INTO catalogue.products
                    (id,tenant_id,unit_id,code,display_name,active)
                    VALUES (:id,:tenant,:unit,'OUT','Out of scope',true)"""),
                    {"id": uuid4(), "tenant": other, "unit": unit},
                )
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(text("UPDATE reference_data.currencies SET minor_units=3"))
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(text("DELETE FROM catalogue.products"))
    finally:
        engine.dispose()
