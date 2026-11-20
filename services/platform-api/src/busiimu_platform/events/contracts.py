"""Allowlisted, versioned envelopes. Payloads carry stable references only."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, field_validator

Correlation = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource_id: UUID


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    event_id: UUID
    schema_version: Literal[1]
    occurred_at: AwareDatetime
    tenant_id: UUID
    correlation_id: Correlation
    causation_id: None = None
    data: Payload

    @field_validator("schema_version", mode="before")
    @classmethod
    def integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Expected an integer schema version")
        return value


class OrderShipped(Envelope):
    event_type: Literal["sales.order.shipped"]
    producer: Literal["sales"]


class InvoicePosted(Envelope):
    event_type: Literal["accounting.invoice.posted"]
    producer: Literal["accounting"]


Event = Annotated[OrderShipped | InvoicePosted, Field(discriminator="event_type")]
# TypeAdapter accepts a discriminated union at runtime.
registry: TypeAdapter[Event] = TypeAdapter(Event)  # type: ignore[arg-type]
NAMES = ("sales.order.shipped", "accounting.invoice.posted")


def build(
    event_type: str,
    event_id: UUID,
    tenant_id: UUID,
    occurred_at: datetime,
    correlation_id: str,
    resource_id: UUID,
    schema_version: int = 1,
) -> Event:
    return registry.validate_python(
        {
            "event_type": event_type,
            "producer": event_type.split(".", 1)[0],
            "event_id": event_id,
            "tenant_id": tenant_id,
            "occurred_at": occurred_at,
            "correlation_id": correlation_id,
            "schema_version": schema_version,
            "data": {"resource_id": resource_id},
        }
    )
