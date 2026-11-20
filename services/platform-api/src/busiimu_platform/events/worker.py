"""Restricted at-least-once delivery and an idempotent commercial activity consumer."""

import argparse
import logging
import ssl
import time
from collections.abc import Callable
from functools import partial
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pika  # type: ignore[import-untyped]
from pydantic import SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from busiimu_platform.events.contracts import NAMES, Event, build, registry

EXCHANGE = "busiimu.events.v1"
QUEUE = "busiimu.commercial-activity.v1"
DEAD_EXCHANGE = "busiimu.dead.v1"
DEAD_QUEUE = "busiimu.commercial-activity.dead.v1"
MAX_ATTEMPTS = 5
LOG = logging.getLogger("busiimu.events")


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    app_env: Literal["local", "test", "staging", "production"] = "local"
    event_database_url: SecretStr
    event_broker_url: SecretStr

    @model_validator(mode="after")
    def validate_transport(self) -> "WorkerSettings":
        database = urlsplit(self.event_database_url.get_secret_value())
        if database.scheme != "postgresql+psycopg" or database.username != "busiimu_event_runtime":
            raise ValueError("Use the restricted event database role")
        broker = urlsplit(self.event_broker_url.get_secret_value())
        if not broker.hostname or not broker.username or not broker.password:
            raise ValueError("Event broker requires a host and credentials")
        allowed = {"amqp", "amqps"} if self.app_env in {"local", "test"} else {"amqps"}
        if broker.scheme not in allowed:
            raise ValueError("Use AMQP with TLS outside local/test")
        return self


def from_row(row: Any) -> Event:
    return build(
        row["event_type"],
        row["id"],
        row["tenant_id"],
        row["occurred_at"],
        row["correlation_id"],
        row["resource_id"],
        row["schema_version"],
    )


def dispatch_one(engine: Engine, publish: Callable[[Event], None]) -> bool:
    lease = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text("""UPDATE events.outbox SET state='dead',lease_id=NULL,lease_until=NULL,
            last_error='attempt_limit'
            WHERE id IN (
                SELECT id FROM events.outbox WHERE state='leased' AND lease_until<=now()
                AND attempts>=:limit ORDER BY lease_until,id FOR UPDATE SKIP LOCKED LIMIT 32
            )"""),
            {"limit": MAX_ATTEMPTS},
        )
        row = (
            connection.execute(
                text("""UPDATE events.outbox SET state='leased',attempts=attempts+1,
            lease_id=:lease,lease_until=now()+interval '90 seconds'
            WHERE id=(
                SELECT id FROM events.outbox WHERE attempts<:limit AND (
                    (state='pending' AND available_at<=now()) OR
                    (state='leased' AND lease_until<=now())
                )
                ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
            ) RETURNING *"""),
                {"lease": lease, "limit": MAX_ATTEMPTS},
            )
            .mappings()
            .first()
        )
    if row is None:
        return False

    try:
        publish(from_row(row))
    except ValidationError:
        settle(engine, row["id"], lease, "dead", "attempt_limit", 0)
    except (OSError, pika.exceptions.AMQPError):
        failed = row["attempts"] >= MAX_ATTEMPTS
        settle(
            engine,
            row["id"],
            lease,
            "dead" if failed else "pending",
            "attempt_limit" if failed else "broker_unavailable",
            min(300, 2 ** row["attempts"]),
        )
    else:
        settle(engine, row["id"], lease, "published", None, 0)
    return True


def settle(
    engine: Engine,
    event_id: UUID,
    lease: UUID,
    state: str,
    error: str | None,
    delay: int,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            text("""UPDATE events.outbox SET state=:state,lease_id=NULL,lease_until=NULL,
            last_error=:error,available_at=now()+:delay*interval '1 second',
            published_at=CASE WHEN :state='published' THEN clock_timestamp() ELSE published_at END
            WHERE id=:id AND lease_id=:lease"""),
            {"id": event_id, "lease": lease, "state": state, "error": error, "delay": delay},
        )


def record(engine: Engine, event: Event) -> bool:
    # Broker deliveries must match the durable producer envelope, including tenant and version.
    with engine.begin() as connection:
        canonical = (
            connection.execute(
                text("SELECT * FROM events.outbox WHERE id=:id AND tenant_id=:tenant"),
                {"id": event.event_id, "tenant": event.tenant_id},
            )
            .mappings()
            .first()
        )
        if canonical is None or from_row(canonical) != event:
            return False
        connection.execute(
            text("""INSERT INTO events.commercial_activity
            (id,tenant_id,event_type,resource_id,occurred_at)
            VALUES(:id,:tenant,:type,:resource,:occurred) ON CONFLICT (id) DO NOTHING"""),
            {
                "id": event.event_id,
                "tenant": event.tenant_id,
                "type": event.event_type,
                "resource": event.data.resource_id,
                "occurred": event.occurred_at,
            },
        )
    return True


def connect(settings: WorkerSettings) -> Any:
    url = settings.event_broker_url.get_secret_value()
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = 5
    parameters.stack_timeout = 9
    parameters.blocked_connection_timeout = 10
    parameters.heartbeat = 30
    if url.startswith("amqps://"):
        parameters.ssl_options = pika.SSLOptions(ssl.create_default_context(), parameters.host)
    return pika.BlockingConnection(parameters)


def topology(channel: Any) -> None:
    channel.exchange_declare(EXCHANGE, exchange_type="direct", durable=True)
    channel.exchange_declare(DEAD_EXCHANGE, exchange_type="fanout", durable=True)
    channel.queue_declare(DEAD_QUEUE, durable=True, arguments={"x-queue-type": "quorum"})
    channel.queue_bind(DEAD_QUEUE, DEAD_EXCHANGE)
    channel.queue_declare(
        QUEUE,
        durable=True,
        arguments={
            "x-queue-type": "quorum",
            "x-dead-letter-exchange": DEAD_EXCHANGE,
            "x-dead-letter-strategy": "at-least-once",
            "x-overflow": "reject-publish",
            "x-delivery-limit": MAX_ATTEMPTS,
        },
    )
    for event_type in NAMES:
        channel.queue_bind(QUEUE, EXCHANGE, routing_key=event_type)
    channel.confirm_delivery()


def broker_publish(channel: Any, event: Event) -> None:
    channel.basic_publish(
        EXCHANGE,
        event.event_type,
        event.model_dump_json().encode(),
        mandatory=True,
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=str(event.event_id),
        ),
    )


def consume_one(engine: Engine, channel: Any) -> bool:
    method, properties, body = channel.basic_get(QUEUE, auto_ack=False)
    if method is None:
        return False
    try:
        if len(body) > 4096 or properties.content_type != "application/json":
            channel.basic_reject(method.delivery_tag, requeue=False)
            return True
        event = registry.validate_json(body)
        matches = (
            method.routing_key == event.event_type
            and properties.message_id == str(event.event_id)
            and record(engine, event)
        )
    except ValidationError:
        matches = False
    except SQLAlchemyError:
        # Reject with requeue so the quorum delivery limit advances on failed processing.
        channel.basic_reject(method.delivery_tag, requeue=True)
        raise
    if matches:
        channel.basic_ack(method.delivery_tag)
    else:
        channel.basic_reject(method.delivery_tag, requeue=False)
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    settings = WorkerSettings()
    once = parser.parse_args().once
    engine = create_engine(
        settings.event_database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=5000"},
    )
    logging.getLogger("pika").setLevel(logging.CRITICAL)
    try:
        while True:
            try:
                with connect(settings) as connection:
                    channel = connection.channel()
                    topology(channel)
                    publish = partial(broker_publish, channel)
                    while True:
                        sent = dispatch_one(engine, publish)
                        received = consume_one(engine, channel)
                        if once:
                            return
                        if not (sent or received):
                            connection.sleep(1)
            except (OSError, pika.exceptions.AMQPError, SQLAlchemyError):
                if once:
                    raise SystemExit("Event processing dependencies unavailable") from None
                LOG.warning("Event processing dependencies unavailable; retrying")
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
