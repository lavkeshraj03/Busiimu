"""Exercise RFQ approval and partial warehouse receipts through authenticated APIs."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_business_foundation_integration import add
from test_commercial_workflow_integration import prepare, transition
from test_contacts_integration import create, get, replace
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

pytestmark = pytest.mark.integration


def setup_order(owner):
    root, company, warehouse, variants, quote = prepare(owner)
    supplier = add(
        owner,
        f"{root}/parties",
        {"kind": "organization", "display_name": "Test supplier", "is_supplier": True},
    )
    payload = {
        "supplier_id": supplier,
        "branch_id": quote["branch_id"],
        "warehouse_id": warehouse,
        "currency_id": quote["currency_id"],
        "lines": quote["lines"],
    }
    return root, company, variants, quote, payload


def test_purchase_receipts_reconcile_stock_and_keep_lineage(platform):
    owner, _ = registered(platform)
    root, _, variants, quote, payload = setup_order(owner)
    listing = f"{root}/purchase-orders"
    assert (
        create(owner, listing, {**payload, "supplier_id": quote["customer_id"]}).status_code == 409
    )
    order_id = add(owner, listing, payload)
    order = f"{listing}/{order_id}"
    draft = get(owner, order)
    assert draft.headers["etag"] == '"1"'
    assert draft.json()["amount"] == "20.02"
    assert [line["amount"] for line in draft.json()["lines"]] == ["20.01", "0.01"]
    first_line, second_line = [line["id"] for line in draft.json()["lines"]]
    stock = f"{root}/warehouses/{payload['warehouse_id']}/stock"
    partial = {"lines": [{"order_line_id": first_line, "quantity": "1"}]}
    assert transition(owner, order, "receipts", 1, partial).status_code == 409
    assert transition(owner, order, "transitions/confirm", 1).json()["state"] == "confirmed"
    assert get(owner, f"{stock}/{variants[0]}").json()["on_hand"] == "0.000000"
    assert transition(owner, order, "receipts", 1, partial).status_code == 409
    assert (
        transition(
            owner, order, "receipts", 2, {"lines": [{"order_line_id": first_line, "quantity": "3"}]}
        ).status_code
        == 409
    )
    assert (
        transition(owner, order, "receipts", 2, {"lines": partial["lines"] * 2}).status_code == 422
    )

    key = uuid4().hex
    sent = transition(owner, order, "receipts", 2, partial, key)
    assert sent.status_code == 201, sent.text
    assert sent.json()["state"] == "partially_received"
    assert transition(owner, order, "receipts", 2, partial, key).json() == sent.json()
    assert (
        transition(
            owner,
            order,
            "receipts",
            2,
            {"lines": [{"order_line_id": first_line, "quantity": "2"}]},
            key,
        ).status_code
        == 409
    )
    assert get(owner, f"{stock}/{variants[0]}").json()["on_hand"] == "1.000000"
    assert get(owner, order).json()["lines"][0]["remaining"] == "1.000000"
    assert transition(owner, order, "transitions/cancel", 3).status_code == 409

    complete = {
        "lines": [
            {"order_line_id": first_line, "quantity": "1"},
            {"order_line_id": second_line, "quantity": "1"},
        ]
    }
    assert (
        replace(
            owner,
            f"{root}/variants/{variants[1]}",
            {"display_name": "Disabled", "active": False},
            '"1"',
        ).status_code
        == 200
    )
    failed = transition(owner, order, "receipts", 3, complete)
    assert failed.status_code == 409, failed.text
    assert get(owner, f"{stock}/{variants[0]}").json()["on_hand"] == "1.000000"
    assert get(owner, f"{order}/receipts").json()["total"] == 1
    assert (
        replace(
            owner, f"{root}/variants/{variants[1]}", {"display_name": "Changed"}, '"2"'
        ).status_code
        == 200
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(transition, owner, order, "receipts", 3, complete) for _ in range(2)
        ]
        assert sorted(attempt.result().status_code for attempt in attempts) == [201, 409]
    detail = get(owner, order)
    assert detail.headers["etag"] == '"4"'
    assert detail.json()["state"] == "received"
    assert detail.json()["lines"][1]["display_name"] == "RED"
    assert all(line["remaining"] == "0.000000" for line in detail.json()["lines"])
    assert get(owner, f"{stock}/{variants[0]}").json()["available"] == "2.000000"
    assert get(owner, f"{stock}/{variants[1]}").json()["available"] == "1.000000"
    receipt_page = get(owner, f"{order}/receipts?limit=1").json()
    assert receipt_page["total"] == 2 and len(receipt_page["items"]) == 1
    receipt = get(owner, f"{order}/receipts/{sent.json()['id']}").json()
    movements = get(owner, f"{root}/stock-movements").json()["items"]
    assert receipt["lines"][0]["movement_id"] in {row["id"] for row in movements}
    assert len(movements) == 3
    audit = get(owner, f"{root}/audit-events?limit=100").json()["items"]
    assert sum(row["action"] == "purchase.receipt.posted" for row in audit) == 2
    assert sum(row["action"] == "inventory.stock.received" for row in audit) == 3


def test_purchase_permissions_and_company_scope(platform):
    owner, _ = registered(platform)
    root, _, _, _, payload = setup_order(owner)
    listing = f"{root}/purchase-orders"
    other_company = add(owner, f"{root}/companies", {"code": "OTHER", "display_name": "Other"})
    warehouse = add(
        owner,
        f"{root}/warehouses",
        {"code": "OTHER", "display_name": "Another warehouse", "company_id": other_company},
    )
    assert create(owner, listing, {**payload, "warehouse_id": warehouse}).status_code == 409
    order_id = add(owner, listing, payload)
    order = f"{listing}/{order_id}"
    assert get(owner, f"{listing}?limit=1").json()["total"] == 1
    assert transition(owner, order, "transitions/cancel", 1).json()["state"] == "cancelled"
    assert transition(owner, order, "transitions/confirm", 2).status_code == 409

    outsider, email = registered(platform)
    other_org = organization(outsider)
    assert get(outsider, order).status_code == 404
    assert get(outsider, f"organizations/{other_org}/purchase-orders/{order_id}").status_code == 404
    _, token = invited(platform, owner, root.split("/")[-1], email)
    response = mutate(outsider, "invitation-acceptances", {"token": token})
    assert response.status_code == 200, response.text
    assert get(outsider, listing).status_code == 403
    assert create(outsider, listing, payload).status_code == 403
    assert transition(outsider, order, "transitions/confirm", 2).status_code == 403

    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0013_documents"],
        capture_output=True,
        text=True,
    )
    assert migration.returncode != 0
    assert "Retained purchase orders require a forward repair" in migration.stderr
    assert get(owner, order).status_code == 200

    engine = create_engine(platform[3].database_url.get_secret_value(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('app.tenant_id',:t,true)"), {"t": other_org})
            connection.execute(
                text("SELECT set_config('app.actor_id',:a,true)"), {"a": str(uuid4())}
            )
            for table in ("orders", "order_lines", "receipts", "receipt_lines"):
                result = connection.execute(text(f"SELECT count(*) FROM purchase.{table}"))
                assert result.scalar_one() == 0
            for statement in (
                "UPDATE purchase.orders SET amount=1",
                "DELETE FROM purchase.order_lines",
                "DELETE FROM purchase.receipts",
                "UPDATE purchase.receipt_lines SET quantity=1",
            ):
                with (
                    pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                    connection.begin_nested(),
                ):
                    connection.execute(text(statement))
    finally:
        engine.dispose()
