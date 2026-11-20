"""Verified producer, delivery and projection boundaries using disposable dependencies."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_commercial_workflow_integration import order_from, prepare, receive, transition
from test_contacts_integration import create, get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.events import service, worker
from busiimu_platform.events.contracts import build

pytestmark = pytest.mark.integration


@pytest.fixture
def event_engine():
    engine = create_engine(os.environ["EVENT_DATABASE_URL"], hide_parameters=True)
    yield engine
    engine.dispose()


def reserve_order(owner):
    root, company, warehouse, variants, quote = prepare(owner)
    _, path, order_id = order_from(owner, root, quote)
    for variant in variants:
        assert receive(owner, root, warehouse, variant).status_code == 201
    assert (
        transition(owner, path, "reservations", 1, {"warehouse_id": warehouse}).status_code == 200
    )
    return root, company, path, order_id


def test_events_commit_with_the_business_operation_and_respect_roles(platform, monkeypatch):
    owner, _ = registered(platform)
    member, email = registered(platform)
    root, company, path, order_id = reserve_order(owner)
    _, invite = invited(platform, owner, root.rsplit("/", 1)[-1], email)
    assert mutate(member, "invitation-acceptances", {"token": invite}).status_code == 200

    assert get(member, f"{root}/event-log").status_code == 403
    assert get(member, f"{root}/commercial-activity").status_code == 403
    assert (
        get(owner, f"{root}/event-schemas").json()["discriminator"]["propertyName"] == "event_type"
    )
    assert get(owner, f"{root}/event-log").json()["total"] == 0
    key = uuid4().hex

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic emitter failure")

    with monkeypatch.context() as patch:
        patch.setattr(service, "append", fail)
        result = transition(owner, path, "fulfillment/ship", 2, key=key)
        assert result.status_code == 500
    assert get(owner, path).json()["state"] == "reserved"
    assert get(owner, f"{root}/event-log").json()["total"] == 0

    shipped = transition(owner, path, "fulfillment/ship", 2, key=key)
    assert shipped.status_code == 200
    assert transition(owner, path, "fulfillment/ship", 2, key=key).json() == shipped.json()
    for role in ("receivable", "revenue"):
        account = create(
            owner,
            f"{root}/accounts",
            {
                "company_id": company,
                "code": role.upper(),
                "role": role,
                "display_name": role,
            },
        )
        assert account.status_code == 201, account.text
    issued = create(owner, f"{root}/invoices", {"order_id": order_id})
    assert issued.status_code == 201, issued.text
    rows = get(owner, f"{root}/event-log").json()["items"]
    assert {row["event_type"]: row["resource_id"] for row in rows} == {
        "sales.order.shipped": order_id,
        "accounting.invoice.posted": issued.json()["id"],
    }
    assert all(row["state"] == "pending" for row in rows)


def test_lease_retry_dead_letter_and_authorized_replay(platform, event_engine):
    owner, _ = registered(platform)
    root, _, path, _ = reserve_order(owner)
    assert transition(owner, path, "fulfillment/ship", 2).status_code == 200

    def offline(event):
        raise OSError("synthetic publish failure")

    for attempt in range(1, worker.MAX_ATTEMPTS + 1):
        assert worker.dispatch_one(event_engine, offline)
        entry = get(owner, f"{root}/event-log").json()["items"][0]
        assert entry["attempts"] == attempt
        if attempt < worker.MAX_ATTEMPTS:
            assert entry["state"] == "pending"
            assert not worker.dispatch_one(event_engine, offline)
            with event_engine.begin() as connection:
                connection.execute(text("UPDATE events.outbox SET available_at=now()"))
    assert entry["state"] == "dead"
    other = base_for(owner)
    response = create(owner, f"{other}/event-log/{entry['id']}/redrives", None)
    assert response.status_code == 404
    response = create(owner, f"{root}/event-log/{entry['id']}/redrives", None)
    assert response.status_code == 200, response.text
    captured = []
    assert worker.dispatch_one(event_engine, captured.append)
    delivered = captured[0]
    assert worker.record(event_engine, delivered)
    assert worker.record(event_engine, delivered)
    tampered = build(
        delivered.event_type,
        delivered.event_id,
        uuid4(),
        delivered.occurred_at,
        delivered.correlation_id,
        delivered.data.resource_id,
    )
    assert not worker.record(event_engine, tampered)
    assert get(owner, f"{root}/commercial-activity").json()["total"] == 1
    assert get(owner, f"{other}/commercial-activity").json()["total"] == 0
    assert create(owner, f"{root}/event-log/{entry['id']}/redrives", None).status_code == 409
    with event_engine.begin() as connection:
        for statement in (
            "SELECT id FROM identity.users",
            "SELECT id FROM sales.orders",
            "DELETE FROM events.outbox",
        ):
            with (
                pytest.raises(DBAPIError, match="InsufficientPrivilege"),
                connection.begin_nested(),
            ):
                connection.execute(text(statement))


def base_for(client):
    return f"organizations/{organization(client)}"


def test_real_broker_confirm_durable_consume_and_dead_letter(platform, event_engine):
    if os.getenv("RUN_EVENTS_BROKER") != "1":
        pytest.skip("Set RUN_EVENTS_BROKER=1 with the disposable broker")
    settings = worker.WorkerSettings()
    assert settings.app_env == "test"
    assert settings.event_broker_url.get_secret_value().endswith("/busiimu_test")
    owner, _ = registered(platform)
    root, _, path, _ = reserve_order(owner)
    assert transition(owner, path, "fulfillment/ship", 2).status_code == 200
    with worker.connect(settings) as connection:
        channel = connection.channel()
        worker.topology(channel)
        envelopes = []

        def publish(event):
            envelopes.append(event)
            worker.broker_publish(channel, event)

        assert worker.dispatch_one(event_engine, publish)
        worker.broker_publish(channel, envelopes[0])
    # A different connection sees durable messages from the publisher.
    with worker.connect(settings) as connection:
        channel = connection.channel()
        worker.topology(channel)
        assert worker.consume_one(event_engine, channel)
        assert worker.consume_one(event_engine, channel)
        assert get(owner, f"{root}/commercial-activity").json()["total"] == 1
        channel.basic_publish(
            worker.EXCHANGE,
            "sales.order.shipped",
            b'{"invalid":true}',
            mandatory=True,
            properties=worker.pika.BasicProperties(
                content_type="application/json", delivery_mode=2
            ),
        )
        assert worker.consume_one(event_engine, channel)
        for _ in range(60):
            method, _, body = channel.basic_get(worker.DEAD_QUEUE, auto_ack=False)
            if method is not None:
                assert body == b'{"invalid":true}'
                channel.basic_ack(method.delivery_tag)
                break
            connection.sleep(0.2)
        else:
            pytest.fail("Rejected message did not reach the durable dead-letter queue")
