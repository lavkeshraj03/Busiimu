"""Reject unsupported versions, identifiers and fields before consumption."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from busiimu_platform.events.contracts import NAMES, build, registry


@pytest.mark.parametrize("name", NAMES)
def test_schema_round_trip_and_producer_binding(name):
    event = build(name, uuid4(), uuid4(), datetime.now(UTC), "request_1", uuid4())
    assert registry.validate_json(event.model_dump_json()) == event
    payload = event.model_dump()
    for change in (
        {"schema_version": 2},
        {"producer": "wrong"},
        {"tenant_id": "invalid"},
        {"data": {"resource_id": uuid4(), "unexpected": "private"}},
    ):
        with pytest.raises(ValidationError):
            registry.validate_python({**payload, **change})
