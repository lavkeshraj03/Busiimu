"""Reporting must stay scoped to the authorized event projection."""

from datetime import UTC, datetime, timedelta

import pytest
from test_business_events_integration import event_engine as event_engine  # noqa: F401
from test_business_events_integration import reserve_order
from test_commercial_workflow_integration import transition
from test_contacts_integration import get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.events import worker

pytestmark = pytest.mark.integration


def test_commercial_report_waits_for_projection_and_is_tenant_scoped(platform, event_engine):
    owner, _ = registered(platform)
    member, email = registered(platform)
    root, _, path, _ = reserve_order(owner)
    tenant = root.rsplit("/", 1)[-1]
    foreign = organization(owner)
    _, token = invited(platform, owner, tenant, email)
    assert mutate(member, "invitation-acceptances", {"token": token}).status_code == 200

    assert transition(owner, path, "fulfillment/ship", 2).status_code == 200
    event = get(owner, f"{root}/event-log").json()["items"][0]
    day = datetime.fromisoformat(event["occurred_at"]).astimezone(UTC).date()
    start = day - timedelta(days=1)
    query = f"from_date={start}&to_date={day}"
    url = f"{root}/analytics/commercial-daily?{query}"
    assert get(member, url).status_code == 403
    assert get(owner, url).json()["last_projected_at"] is None
    captured = []
    assert worker.dispatch_one(event_engine, captured.append)
    assert worker.record(event_engine, captured[0])
    assert worker.record(event_engine, captured[0])
    result = get(owner, url).json()
    assert result["last_projected_at"]
    assert result["items"] == [
        {"day": str(start), "orders_shipped": 0, "invoices_posted": 0},
        {"day": str(day), "orders_shipped": 1, "invoices_posted": 0},
    ]
    other = get(owner, f"organizations/{foreign}/analytics/commercial-daily?{query}").json()
    assert all(row["orders_shipped"] == 0 for row in other["items"])
    oversized = f"from_date={day - timedelta(days=90)}&to_date={day}"
    assert get(owner, f"{root}/analytics/commercial-daily?{oversized}").status_code == 422
