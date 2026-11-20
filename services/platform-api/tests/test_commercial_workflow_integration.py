"""A test business runs the whole Phase 5 workflow through the authenticated API."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_business_foundation_integration import add, base
from test_contacts_integration import create, get, replace
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.workflow import audit

pytestmark = pytest.mark.integration


def prepare(owner):
    root = base(organization(owner))
    company = add(owner, f"{root}/companies", {"code": "CO", "display_name": "Company"})
    branch = add(
        owner,
        f"{root}/branches",
        {
            "code": "MAIN",
            "display_name": "Main",
            "company_id": company,
        },
    )
    customer = add(
        owner,
        f"{root}/parties",
        {
            "kind": "organization",
            "display_name": "Test customer",
            "is_customer": True,
        },
    )
    lead = add(owner, f"{root}/leads", {"display_name": "New lead", "party_id": customer})
    prospect = {"display_name": "Opportunity", "lead_id": lead}
    assert create(owner, f"{root}/opportunities", prospect).status_code == 409
    assert (
        replace(
            owner,
            f"{root}/leads/{lead}",
            {"display_name": "Qualified", "qualified": True},
            '"1"',
        ).status_code
        == 200
    )
    opportunity = add(owner, f"{root}/opportunities", prospect)
    assert create(owner, f"{root}/opportunities", prospect).status_code == 409
    unit = add(owner, f"{root}/units", {"code": "EA", "display_name": "Each"})
    currency = add(
        owner,
        f"{root}/currencies",
        {
            "code": "INR",
            "display_name": "Indian Rupee",
            "minor_units": 2,
        },
    )
    product = add(
        owner,
        f"{root}/products",
        {
            "code": "TEST",
            "display_name": "Product",
            "unit_id": unit,
        },
    )
    variants = [
        add(
            owner,
            f"{root}/variants",
            {
                "product_id": product,
                "sku": sku,
                "display_name": sku,
            },
        )
        for sku in ("BLUE", "RED")
    ]
    warehouse = add(
        owner,
        f"{root}/warehouses",
        {
            "code": "MAIN",
            "display_name": "Warehouse",
            "company_id": company,
        },
    )
    quote = {
        "opportunity_id": opportunity,
        "customer_id": customer,
        "branch_id": branch,
        "currency_id": currency,
        "lines": [
            {"variant_id": variants[0], "quantity": "2", "unit_price": "10.005"},
            {"variant_id": variants[1], "quantity": "1", "unit_price": "0.005"},
        ],
    }
    return root, company, warehouse, variants, quote


def order_from(owner, root, quote):
    quote_id = add(owner, f"{root}/quotations", quote)
    sale = add(owner, f"{root}/quotations/{quote_id}/orders", None)
    return quote_id, f"{root}/sales-orders/{sale}", sale


def receive(owner, root, warehouse, variant, quantity="5", key=None):
    return create(
        owner,
        f"{root}/stock-receipts",
        {
            "warehouse_id": warehouse,
            "variant_id": variant,
            "quantity": quantity,
        },
        key,
    )


def transition(owner, order, action, version, payload=None, key=None):
    return mutate(
        owner,
        f"{order}/{action}",
        payload,
        **{"Idempotency-Key": key or uuid4().hex, "If-Match": f'"{version}"'},
    )


def test_business_journey_posting_balances_and_inventory_reconciliation(platform):
    owner, _ = registered(platform)
    root, company, warehouse, variants, quote = prepare(owner)
    quote_id, order, order_id = order_from(owner, root, quote)
    detail = get(owner, f"{root}/quotations/{quote_id}").json()
    assert detail["amount"] == "20.02"
    assert [line["amount"] for line in detail["lines"]] == ["20.01", "0.01"]
    opportunity = get(owner, f"{root}/opportunities/{quote['opportunity_id']}").json()
    assert opportunity["won"] and opportunity["version"] == 2
    assert create(owner, f"{root}/quotations/{quote_id}/orders", None).status_code == 409
    assert create(owner, f"{root}/invoices", {"order_id": order_id}).status_code == 409
    assert (
        replace(
            owner,
            f"{root}/variants/{variants[0]}",
            {"display_name": "Renamed"},
            '"1"',
        ).status_code
        == 200
    )
    assert get(owner, order).json()["quotation"]["lines"][0]["display_name"] == "BLUE"

    key = uuid4().hex
    first = receive(owner, root, warehouse, variants[0], key=key)
    assert first.status_code == 201, first.text
    assert receive(owner, root, warehouse, variants[0], key=key).json() == first.json()
    assert receive(owner, root, warehouse, variants[0], "6", key=key).status_code == 409
    reserve = {"warehouse_id": warehouse}
    stock = f"{root}/warehouses/{warehouse}/stock/{variants[0]}"
    assert transition(owner, order, "reservations", 1, reserve).status_code == 409
    assert get(owner, stock).json()["reserved"] == "0.000000"
    assert receive(owner, root, warehouse, variants[1]).status_code == 201
    assert transition(owner, order, "reservations", 1, reserve).json()["state"] == "reserved"
    assert get(owner, stock).json()["available"] == "3.000000"
    assert transition(owner, order, "fulfillment/release", 2).json()["state"] == "confirmed"
    assert get(owner, stock).json()["on_hand"] == "5.000000"
    assert get(owner, stock).json()["reserved"] == "0.000000"
    assert transition(owner, order, "reservations", 3, reserve).json()["version"] == 4
    assert transition(owner, order, "fulfillment/ship", 2).status_code == 409
    ship_key = uuid4().hex
    shipped = transition(owner, order, "fulfillment/ship", 4, key=ship_key)
    assert shipped.json()["state"] == "shipped"
    assert transition(owner, order, "fulfillment/ship", 4, key=ship_key).json() == shipped.json()
    assert get(owner, order).headers["etag"] == '"5"'
    assert get(owner, stock).json()["on_hand"] == "3.000000"
    assert get(owner, stock).json()["reserved"] == "0.000000"
    ledger = get(owner, f"{root}/stock-movements").json()["items"]
    assert sorted(row["quantity"] for row in ledger) == [
        "-1.000000",
        "-2.000000",
        "5.000000",
        "5.000000",
    ]

    assert create(owner, f"{root}/invoices", {"order_id": order_id}).status_code == 409
    accounts = {
        role: add(
            owner,
            f"{root}/accounts",
            {
                "company_id": company,
                "code": code,
                "display_name": role,
                "role": role,
            },
        )
        for role, code in (("receivable", "AR"), ("revenue", "REV"), ("cash", "CASH"))
    }
    invoice_id = add(owner, f"{root}/invoices", {"order_id": order_id})
    invoice = f"{root}/invoices/{invoice_id}"
    assert create(owner, f"{root}/invoices", {"order_id": order_id}).status_code == 409
    assert get(owner, invoice).json()["outstanding"] == "20.02"
    assert create(owner, f"{invoice}/payments", {"amount": "1.001"}).status_code == 422
    assert create(owner, f"{invoice}/payments", {"amount": "21"}).status_code == 409

    key = uuid4().hex
    first = create(owner, f"{invoice}/payments", {"amount": "12.01"}, key)
    assert first.status_code == 201, first.text
    assert create(owner, f"{invoice}/payments", {"amount": "12.01"}, key).json() == first.json()
    assert get(owner, invoice).json()["outstanding"] == "8.01"
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(create, owner, f"{invoice}/payments", {"amount": "8.01"}) for _ in range(2)
        ]
        assert sorted(job.result().status_code for job in jobs) == [201, 409]
    assert get(owner, invoice).json()["outstanding"] == "0.00"
    entries = get(owner, f"{invoice}/journals").json()["items"]
    assert [(e["debit_account_id"], e["credit_account_id"], e["amount"]) for e in entries] == [
        (accounts["receivable"], accounts["revenue"], "20.02"),
        (accounts["cash"], accounts["receivable"], "12.01"),
        (accounts["cash"], accounts["receivable"], "8.01"),
    ]
    for role, net in (("cash", "20.02"), ("revenue", "-20.02"), ("receivable", "0.00")):
        response = get(owner, f"{root}/accounts/{accounts[role]}/balances")
        assert response.json()["items"][0]["net_debit"] == net
    events = get(owner, f"{root}/audit-events?limit=100").json()["items"]
    assert {row["action"] for row in events} >= {
        "crm.opportunity.won",
        "sales.order.confirmed",
        "sales.order.reserved",
        "sales.order.shipped",
        "inventory.stock.received",
        "accounting.invoice.posted",
        "accounting.payment.recorded",
    }


def test_permissions_and_cross_tenant_references(platform):
    owner, _ = registered(platform)
    other, email = registered(platform)
    root, _, warehouse, variants, quote = prepare(owner)
    tenant = root.rsplit("/", 1)[-1]
    other_root = base(organization(other))
    quote_id, order, _ = order_from(owner, root, quote)
    assert get(other, f"{root}/quotations/{quote_id}").status_code == 404
    assert create(other, f"{other_root}/quotations", quote).status_code == 404
    assert receive(other, other_root, warehouse, variants[0]).status_code == 404
    _, token = invited(platform, owner, tenant, email)
    assert mutate(other, "invitation-acceptances", {"token": token}).status_code == 200
    assert get(other, order).status_code == 200
    assert get(other, f"{root}/warehouses/{warehouse}/stock/{variants[0]}").status_code == 200
    assert create(other, f"{root}/quotations", quote).status_code == 403
    assert (
        transition(other, order, "reservations", 1, {"warehouse_id": warehouse}).status_code == 403
    )
    assert get(other, f"{root}/accounts").status_code == 403
    assert get(other, f"{root}/invoices").status_code == 403
    assert owner.post(f"/api/v1/{root}/quotations", json=quote).status_code == 403


def test_concurrent_reservation_cannot_oversell_and_failed_audit_rolls_back(platform, monkeypatch):
    owner, _ = registered(platform)
    root, _, warehouse, variants, quote = prepare(owner)
    _, first, _ = order_from(owner, root, quote)
    lead = add(
        owner,
        f"{root}/leads",
        {
            "display_name": "Another lead",
            "party_id": quote["customer_id"],
            "qualified": True,
        },
    )
    opportunity = add(
        owner, f"{root}/opportunities", {"display_name": "Another order", "lead_id": lead}
    )
    _, second, _ = order_from(owner, root, {**quote, "opportunity_id": opportunity})
    for variant, quantity in zip(variants, ("2", "1"), strict=True):
        assert receive(owner, root, warehouse, variant, quantity).status_code == 201
    stock = f"{root}/warehouses/{warehouse}/stock/{variants[0]}"
    request = {"warehouse_id": warehouse}
    key = uuid4().hex

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(audit, "append", fail)
        response = transition(owner, first, "reservations", 1, request, key)
        assert response.status_code == 500
    assert get(owner, first).json()["state"] == "confirmed"
    assert get(owner, stock).json()["reserved"] == "0.000000"
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(transition, owner, path, "reservations", 1, request, token)
            for path, token in ((first, key), (second, uuid4().hex))
        ]
        assert sorted(job.result().status_code for job in jobs) == [200, 409]
    assert get(owner, stock).json()["reserved"] == "2.000000"
    assert get(owner, stock).json()["available"] == "0.000000"


def test_closed_decimal_and_tax_contract(platform):
    owner, _ = registered(platform)
    root, _, _, _, quote = prepare(owner)
    line = quote["lines"][0]
    for change in (
        {"quantity": 2},
        {"quantity": "0"},
        {"unit_price": "-1"},
        {"unit_price": "1e2"},
        {"unit_price": "123456789.01"},
        {"unit_price": "NaN"},
        {"amount": "1"},
    ):
        assert (
            create(
                owner, f"{root}/quotations", {**quote, "lines": [{**line, **change}]}
            ).status_code
            == 422
        )
    assert create(owner, f"{root}/quotations", {**quote, "lines": [line, line]}).status_code == 422
    assert (
        create(
            owner, f"{root}/quotations", {**quote, "lines": [{**line, "unit_price": "0"}]}
        ).status_code
        == 422
    )
    variant = get(owner, f"{root}/variants/{line['variant_id']}").json()
    product = get(owner, f"{root}/products/{variant['product_id']}").json()
    tax = add(
        owner,
        f"{root}/tax-references",
        {
            "code": "STANDARD",
            "jurisdiction": "IN",
            "display_name": "Tax classification",
        },
    )
    assert (
        replace(
            owner,
            f"{root}/products/{product['id']}",
            {
                "display_name": product["display_name"],
                "unit_id": product["unit_id"],
                "tax_reference_id": tax,
            },
            '"1"',
        ).status_code
        == 200
    )
    assert create(owner, f"{root}/quotations", quote).status_code == 409


def test_runtime_roles_and_data_bearing_downgrade(platform):
    owner, _ = registered(platform)
    root, _, _, _, quote = prepare(owner)
    other = organization(owner)
    _, order, _ = order_from(owner, root, quote)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0009_business_foundation"],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Retained commercial workflow data requires a forward repair" in result.stderr
    assert get(owner, order).status_code == 200
    engine = create_engine(platform[3].database_url.get_secret_value(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            assert connection.execute(text("SELECT count(*) FROM sales.orders")).scalar_one() == 0
            connection.execute(text("SELECT set_config('app.tenant_id',:t,true)"), {"t": other})
            connection.execute(
                text("SELECT set_config('app.actor_id',:a,true)"), {"a": str(uuid4())}
            )
            for table in (
                "crm.leads",
                "sales.orders",
                "inventory.warehouses",
                "accounting.accounts",
            ):
                assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
            with pytest.raises(DBAPIError, match="ForeignKeyViolation"), connection.begin_nested():
                connection.execute(
                    text("""INSERT INTO crm.leads
                    (id,tenant_id,party_id,display_name,active,qualified)
                    VALUES(:id,:tenant,:party,'Wrong scope',true,true)"""),
                    {"id": uuid4(), "tenant": other, "party": quote["customer_id"]},
                )
            for command in (
                "UPDATE sales.quotations SET amount=0",
                "DELETE FROM inventory.movements",
                "UPDATE accounting.journals SET amount=0",
                "DELETE FROM accounting.payments",
            ):
                with (
                    pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                    connection.begin_nested(),
                ):
                    connection.execute(text(command))
    finally:
        engine.dispose()
