"""Reporting must stay scoped to the authorized event projection."""

from datetime import UTC, datetime, timedelta

import pytest
from test_business_events_integration import event_engine as event_engine  # noqa: F401
from test_business_events_integration import reserve_order
from test_commercial_workflow_integration import transition
from test_contacts_integration import create, get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.events import worker

pytestmark = pytest.mark.integration


def test_commercial_report_waits_for_projection_and_is_tenant_scoped(platform, event_engine):
    owner, _ = registered(platform)
    member, email = registered(platform)
    admin, admin_email = registered(platform)
    root, company, path, order_id = reserve_order(owner)
    tenant = root.rsplit("/", 1)[-1]
    foreign = organization(owner)

    assert transition(owner, path, "fulfillment/ship", 2).status_code == 200
    for role in ("receivable", "revenue"):
        account = create(
            owner,
            f"{root}/accounts",
            {"company_id": company, "code": role.upper(), "display_name": role, "role": role},
        )
        assert account.status_code == 201, account.text
    invoice = create(owner, f"{root}/invoices", {"order_id": order_id})
    assert invoice.status_code == 201, invoice.text
    log = get(owner, f"{root}/event-log").json()["items"]
    dates = {
        event["event_type"]: datetime.fromisoformat(event["occurred_at"]).astimezone(UTC).date()
        for event in log
    }
    start = min(dates.values()) - timedelta(days=1)
    end = max(dates.values())
    query = f"from_date={start}&to_date={end}"
    url = f"{root}/analytics/commercial-daily?{query}"
    assert get(member, url).status_code == 404
    _, token = invited(platform, owner, tenant, email)
    assert mutate(member, "invitation-acceptances", {"token": token}).status_code == 200
    assert get(member, url).status_code == 403
    _, token = invited(platform, owner, tenant, admin_email, role="admin")
    assert mutate(admin, "invitation-acceptances", {"token": token}).status_code == 200

    empty = get(owner, url).json()
    assert empty["last_projected_at"] is None
    assert all(row["orders_shipped"] == row["invoices_posted"] == 0 for row in empty["items"])
    captured = []
    assert worker.dispatch_one(event_engine, captured.append)
    assert worker.dispatch_one(event_engine, captured.append)
    for envelope in captured:
        assert worker.record(event_engine, envelope)
        assert worker.record(event_engine, envelope)
    result = get(owner, url).json()
    assert result == get(admin, url).json()
    assert (result["from_date"], result["to_date"], result["timezone"]) == (
        str(start),
        str(end),
        "UTC",
    )
    assert result["last_projected_at"]
    assert result["items"][0] == {"day": str(start), "orders_shipped": 0, "invoices_posted": 0}
    by_day = {row["day"]: row for row in result["items"]}
    assert by_day[str(dates["sales.order.shipped"])]["orders_shipped"] == 1
    assert by_day[str(dates["accounting.invoice.posted"])]["invoices_posted"] == 1
    other = get(owner, f"organizations/{foreign}/analytics/commercial-daily?{query}").json()
    assert other == empty
    oversized = f"from_date={end - timedelta(days=90)}&to_date={end}"
    assert get(owner, f"{root}/analytics/commercial-daily?{oversized}").status_code == 422
    reversed_range = f"from_date={end}&to_date={start}"
    assert get(owner, f"{root}/analytics/commercial-daily?{reversed_range}").status_code == 422
