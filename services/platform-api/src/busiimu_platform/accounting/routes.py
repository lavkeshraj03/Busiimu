"""Accounting HTTP routes for invoice posting, payments and reconciliation."""

from uuid import UUID

from fastapi import APIRouter, Request

from busiimu_platform.accounting import service
from busiimu_platform.authorization.service import check
from busiimu_platform.events import service as events
from busiimu_platform.sales.service import amount_string
from busiimu_platform.tenant_http import Key, Limit, Offset, Reader, Svc, Writer
from busiimu_platform.workflow import Row, authorized, command, list_records

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["accounting"])


@router.get("/invoices")
async def invoices(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "accounting.read") as current:
        page = await list_records(current, "accounting.invoices", service.INVOICES, limit, offset)
        for item in page["items"]:
            item["amount"] = amount_string(item["amount"], item["minor_units"])
        return page


@router.get("/invoices/{invoice_id}")
async def invoice(organization_id: UUID, invoice_id: UUID, svc: Svc, user: Reader) -> Row:
    async with authorized(svc, user, organization_id, "accounting.read") as current:
        return await service.public_invoice(current, invoice_id)


@router.post("/invoices", status_code=201)
async def issue(
    organization_id: UUID,
    body: service.NewInvoice,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "accounting.write", write=True) as current:
        check(current.role, "sales.read")

        async def apply() -> Row:
            result = await service.issue(current, body.order_id)
            await events.append(
                current,
                "accounting.invoice.posted",
                result["id"],
                request.state.request_id,
            )
            return result

        return await command(
            current,
            "accounting.invoice.posted",
            key,
            body.model_dump(mode="json"),
            request.state.request_id,
            apply,
        )


@router.post("/invoices/{invoice_id}/payments", status_code=201)
async def pay(
    organization_id: UUID,
    invoice_id: UUID,
    body: service.NewPayment,
    request: Request,
    svc: Svc,
    user: Writer,
    key: Key,
) -> Row:
    async with authorized(svc, user, organization_id, "accounting.write", write=True) as current:
        return await command(
            current,
            "accounting.payment.recorded",
            key,
            {"invoice_id": str(invoice_id), **body.model_dump(mode="json")},
            request.state.request_id,
            lambda: service.pay(current, invoice_id, body.amount),
        )


@router.get("/invoices/{invoice_id}/journals")
async def journals(
    organization_id: UUID,
    invoice_id: UUID,
    svc: Svc,
    user: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Row:
    async with authorized(svc, user, organization_id, "accounting.read") as current:
        return await service.journal_page(current, invoice_id, limit, offset)


@router.get("/accounts/{account_id}/balances")
async def balances(
    organization_id: UUID,
    account_id: UUID,
    svc: Svc,
    user: Reader,
) -> Row:
    async with authorized(svc, user, organization_id, "accounting.read") as current:
        return {"items": await service.balances(current, account_id)}
