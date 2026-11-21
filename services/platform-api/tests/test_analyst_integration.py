"""Gemini receives only the approved aggregate after current tenant authorization."""

from datetime import UTC
from uuid import UUID

import pytest
from pydantic import SecretStr
from test_business_events_integration import event_engine as event_engine  # noqa: F401
from test_business_events_integration import reserve_order
from test_commercial_workflow_integration import transition
from test_contacts_integration import get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.analytics import gemini
from busiimu_platform.events import worker
from busiimu_platform.identity import service as identity

pytestmark = pytest.mark.integration


def test_analyst_gates_provider_calls_and_returns_authoritative_source(
    platform, event_engine, monkeypatch
):
    owner, _ = registered(platform)
    member, email = registered(platform)
    root, _, order, _ = reserve_order(owner)
    tenant_id = root.rsplit("/", 1)[-1]
    foreign = organization(owner)
    path = f"{root}/analytics/analyst"
    assert get(owner, path).json() == {"available": False}

    # Simulate opt-in for this fixture's freshly created synthetic organization.
    settings = platform[3]
    settings.gemini_demo_tenant_id = UUID(tenant_id)
    settings.gemini_api_key = SecretStr("disposable-test-key")
    _, token = invited(platform, owner, tenant_id, email)
    assert mutate(member, "invitation-acceptances", {"token": token}).status_code == 200

    assert transition(owner, order, "fulfillment/ship", 2).status_code == 200
    captured = []
    assert worker.dispatch_one(event_engine, captured.append)
    assert worker.record(event_engine, captured[0])
    day = captured[0].occurred_at.astimezone(UTC).date().isoformat()
    query = {"from_date": day, "to_date": day, "question": "overview"}
    calls = []

    async def generate(key, instruction, prompt):
        assert key.get_secret_value() == "disposable-test-key"
        assert "synthetic" in instruction
        assert '"orders_shipped":1' in prompt
        assert tenant_id not in prompt
        assert str(captured[0].data.resource_id) not in prompt
        calls.append(prompt)
        if len(calls) == 2:
            raise gemini.GeminiQuotaExceeded
        if len(calls) == 3:

            async def revoked(*args, **kwargs):
                return None

            monkeypatch.setattr(identity, "current", revoked)
        return "One order was shipped."

    monkeypatch.setattr(gemini, "generate", generate)
    assert get(owner, path).json() == {"available": True}
    assert mutate(owner, f"organizations/{foreign}/analytics/analyst", query).status_code == 404
    assert mutate(member, path, query).status_code == 403
    assert mutate(owner, path, {**query, "question": "arbitrary text"}).status_code == 422
    assert owner.post(f"/api/v1/{path}", json=query).status_code == 403
    assert not calls

    response = mutate(owner, path, query)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["answer"] == "One order was shipped."
    assert (
        data["source"]
        == get(owner, f"{root}/analytics/commercial-daily?from_date={day}&to_date={day}").json()
    )
    assert mutate(owner, path, query).status_code == 429
    audit = get(owner, f"{root}/audit-events?limit=100").json()["items"]
    assert {
        (row["action"], row["outcome"]) for row in audit if row["resource_id"] == data["id"]
    } == {
        ("analytics.analyst.requested", "success"),
        ("analytics.analyst.completed", "success"),
    }
    assert any(
        row["action"] == "analytics.analyst.completed" and row["outcome"] == "denied"
        for row in audit
    )
    current_session = identity.current
    assert mutate(owner, path, query).status_code == 401
    monkeypatch.setattr(identity, "current", current_session)
    assert mutate(owner, path, query).status_code == 429
    assert len(calls) == 3
