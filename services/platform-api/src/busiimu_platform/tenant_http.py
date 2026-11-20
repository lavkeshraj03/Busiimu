"""Shared HTTP input and output conventions for tenant records."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Query
from pydantic import StringConstraints, field_validator

from busiimu_platform.identity.routes import Body, protected, services, verified
from busiimu_platform.security import Principal
from busiimu_platform.services import Services

Svc = Annotated[Services, Depends(services)]
Reader = Annotated[Principal, Depends(verified)]
Writer = Annotated[Principal, Depends(protected)]
Key = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]
Version = Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]{0,18}"$')]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2**63 - 1)]
Text160 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class TenantBody(Body):
    @field_validator("*")
    @classmethod
    def valid_text(cls, value: object) -> object:
        if isinstance(value, str):
            # PostgreSQL UTF-8 text rejects NUL and unpaired UTF-16 surrogates.
            if "\x00" in value:
                raise ValueError("Text contains a NUL character")
            value.encode("utf-8")
        return value


class Created(Body):
    id: UUID


class RecordStamp(Created):
    version: int
    created_at: datetime


class Page[Item](Body):
    items: list[Item]
    total: int
    limit: int
    offset: int
