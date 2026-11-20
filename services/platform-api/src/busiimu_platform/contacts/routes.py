"""Versioned Contacts HTTP contract using the existing tenant and session boundary."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import StrictBool, StringConstraints, field_validator

from busiimu_platform.authorization.service import check
from busiimu_platform.contacts import service
from busiimu_platform.security import Principal, email
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope, scope
from busiimu_platform.tenant_http import (
    Created,
    Key,
    Limit,
    Offset,
    Page,
    Reader,
    RecordStamp,
    Svc,
    TenantBody,
    Text160,
    Version,
    Writer,
)

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/parties", tags=["contacts"])
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
PartyKind = Literal["person", "organization"]


class PartyDetails(TenantBody):
    display_name: Text160
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=320)] | None = None
    phone: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None
    ) = None
    is_customer: StrictBool = False
    is_supplier: StrictBool = False
    active: StrictBool = True

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        return email(value)[0] if value is not None else None


class NewParty(PartyDetails):
    kind: PartyKind


class Party(NewParty, RecordStamp):
    pass


class AddressDetails(TenantBody):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    line1: Text160
    line2: Text160 | None = None
    locality: Text120 | None = None
    region: Text120 | None = None
    postal_code: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)] | None
    ) = None
    country_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    active: StrictBool = True


class Address(AddressDetails, RecordStamp):
    party_id: UUID


@asynccontextmanager
async def contact_scope(
    svc: Services, user: Principal, tenant_id: UUID, *, write: bool = False
) -> AsyncIterator[Scope]:
    async with scope(
        svc, user, tenant_id, write=write, read_lock=not write, bounded=True
    ) as current:
        check(current.role, "contacts.write" if write else "contacts.read")
        yield current


@router.get("", response_model=Page[Party])
async def list_parties(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
    active: bool | None = None,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id) as current:
        return await service.list_parties(current, active, limit, offset)


@router.post("", status_code=201, response_model=Created)
async def create_party(
    organization_id: UUID,
    body: NewParty,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> dict[str, UUID]:
    values = body.model_dump()
    async with contact_scope(svc, user, organization_id, write=True) as current:
        return await service.create(
            current,
            "party.created",
            key,
            values,
            request.state.request_id,
            lambda identifier: service.insert_party(current, identifier, values),
        )


@router.get("/{party_id}", response_model=Party)
async def get_party(
    organization_id: UUID,
    party_id: UUID,
    svc: Svc,
    user: Reader,
    response: Response,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id) as current:
        party = await service.select_party(current, party_id)
    response.headers["ETag"] = f'"{party["version"]}"'
    return party


@router.put("/{party_id}", response_model=Party)
async def update_party(
    organization_id: UUID,
    party_id: UUID,
    body: PartyDetails,
    request: Request,
    response: Response,
    svc: Svc,
    user: Writer,
    version: Version,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id, write=True) as current:
        party = await service.update_party(current, party_id, int(version[1:-1]), body.model_dump())
        await service.record(current, request.state.request_id, "party.updated", party_id)
    response.headers["ETag"] = f'"{party["version"]}"'
    return party


@router.get("/{party_id}/addresses", response_model=Page[Address])
async def list_addresses(
    organization_id: UUID,
    party_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id) as current:
        return await service.list_addresses(current, party_id, limit, offset)


@router.post("/{party_id}/addresses", status_code=201, response_model=Created)
async def create_address(
    organization_id: UUID,
    party_id: UUID,
    body: AddressDetails,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> dict[str, UUID]:
    values = body.model_dump()
    async with contact_scope(svc, user, organization_id, write=True) as current:
        return await service.create(
            current,
            "address.created",
            key,
            {"party_id": str(party_id), **values},
            request.state.request_id,
            lambda identifier: service.insert_address(current, party_id, identifier, values),
        )


@router.get("/{party_id}/addresses/{address_id}", response_model=Address)
async def get_address(
    organization_id: UUID,
    party_id: UUID,
    address_id: UUID,
    svc: Svc,
    user: Reader,
    response: Response,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id) as current:
        address = await service.select_address(current, party_id, address_id)
    response.headers["ETag"] = f'"{address["version"]}"'
    return address


@router.put("/{party_id}/addresses/{address_id}", response_model=Address)
async def update_address(
    organization_id: UUID,
    party_id: UUID,
    address_id: UUID,
    body: AddressDetails,
    request: Request,
    response: Response,
    svc: Svc,
    user: Writer,
    version: Version,
) -> dict[str, object]:
    async with contact_scope(svc, user, organization_id, write=True) as current:
        address = await service.update_address(
            current,
            party_id,
            address_id,
            int(version[1:-1]),
            body.model_dump(),
        )
        await service.record(current, request.state.request_id, "address.updated", address_id)
    response.headers["ETag"] = f'"{address["version"]}"'
    return address
