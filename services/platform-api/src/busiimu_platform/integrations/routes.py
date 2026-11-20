"""Owner-controlled imports without tenant-supplied destinations or upstream writes."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from busiimu_platform.contacts import service as contacts
from busiimu_platform.contacts.routes import NewParty
from busiimu_platform.identity import service as identity
from busiimu_platform.integrations import odoo
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope, receipt
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Writer
from busiimu_platform.workflow import Row, authorized, command, execute, list_records, one

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/integrations/odoo", tags=["integrations"]
)
OPERATION = "integration.odoo.partners.imported"


def configuration() -> odoo.OdooSettings:
    try:
        return odoo.OdooSettings()
    except ValidationError:
        raise HTTPException(503, "Odoo integration configuration is unavailable") from None


Config = Annotated[odoo.OdooSettings, Depends(configuration)]


async def cursor(current: Scope, source: str) -> int:
    row = await one(
        current,
        """SELECT COALESCE(max(end_cursor),0) AS cursor FROM integrations.odoo_partner_imports
        WHERE tenant_id=:tenant AND source=:source""",
        source=source,
    )
    return int(row["cursor"])


async def import_page(
    current: Scope,
    source: str,
    start: int,
    partners: list[odoo.Partner],
    request_id: str,
) -> Row:
    require(await cursor(current, source) == start, 409, "Odoo cursor changed; retry the import")
    imported = 0
    for partner in partners:
        try:
            body = NewParty(
                kind="organization" if partner.is_company else "person",
                display_name=partner.name,
                email=partner.email or None,
                phone=partner.phone or None,
            )
        except (HTTPException, ValidationError):
            continue
        if body.email and await contacts.existing_email(current, body.email):
            continue
        party = uuid4()
        await contacts.insert_party(current, party, body.model_dump())
        await contacts.record(current, request_id, "party.created", party)
        await execute(
            current,
            """INSERT INTO integrations.odoo_partner_map(tenant_id,source,external_id,party_id)
            VALUES(:tenant,:source,:external,:party)""",
            source=source,
            external=partner.id,
            party=party,
        )
        imported += 1
    end = partners[-1].id if partners else start
    identifier = uuid4()
    more = len(partners) == odoo.PAGE_SIZE
    skipped = len(partners) - imported
    await execute(
        current,
        """INSERT INTO integrations.odoo_partner_imports
        (id,tenant_id,source,start_cursor,end_cursor,imported,skipped,more)
        VALUES(:id,:tenant,:source,:start,:end,:imported,:skipped,:more)""",
        id=identifier,
        source=source,
        start=start,
        end=end,
        imported=imported,
        skipped=skipped,
        more=more,
    )
    return {"id": identifier, "imported": imported, "skipped": skipped, "more": more}


@router.post("/partner-imports", status_code=201)
async def import_partners(
    organization_id: UUID,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
    config: Config,
) -> Row:
    async with authorized(svc, user, organization_id, "integrations.odoo.write") as current:
        require(config.odoo_tenant_id == organization_id, 404, "Resource not found")
        arguments = {"source": config.source}
        replay = await receipt(current, OPERATION, key, arguments)
        if replay is not None:
            return replay
        start = await cursor(current, config.source)
    partners = await odoo.fetch(config, start)
    latest = await identity.current(svc, request)
    require(latest is not None and latest.session_id == user.session_id, 401, "Session revoked")
    assert latest is not None
    async with authorized(
        svc, latest, organization_id, "integrations.odoo.write", write=True
    ) as current:
        return await command(
            current,
            OPERATION,
            key,
            arguments,
            request.state.request_id,
            lambda: import_page(current, config.source, start, partners, request.state.request_id),
        )


@router.get("/partner-imports")
async def history(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "integrations.odoo.write") as current:
        return await list_records(
            current,
            "integrations.odoo_partner_imports",
            "id,start_cursor,end_cursor,imported,skipped,more,created_at",
            limit,
            offset,
        )
