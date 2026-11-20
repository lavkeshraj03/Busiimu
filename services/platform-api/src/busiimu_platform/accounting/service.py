"""Accounting owns posted invoices, payments and balanced journal postings."""

from decimal import Decimal, localcontext
from typing import Literal
from uuid import UUID, uuid4

from busiimu_platform.business_records import Code, RecordDetails
from busiimu_platform.identity.routes import Body
from busiimu_platform.organization import structure
from busiimu_platform.sales import service as sales
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import RecordStamp
from busiimu_platform.tenant_records import Resource, validate_reference
from busiimu_platform.workflow import PaymentAmount, Row, execute, fetch, first, money, one

INVOICES = (
    "id,order_id,company_id,customer_id,customer_name,currency_id,currency_code,"
    "minor_units,amount,receivable_account_id,created_at"
)


class NewAccount(RecordDetails):
    code: Code
    company_id: UUID
    role: Literal["receivable", "revenue", "cash"]


class Account(NewAccount, RecordStamp):
    pass


class NewInvoice(Body):
    order_id: UUID


class NewPayment(Body):
    amount: PaymentAmount


async def validate_company(current: Scope, values: Row) -> None:
    await validate_reference(structure.companies, current, values["company_id"], values["active"])


accounts = Resource(
    "accounting.accounts",
    "accounts",
    "accounting.account",
    NewAccount,
    RecordDetails,
    Account,
    parent_field="company_id",
    validate=validate_company,
)


async def active_account(current: Scope, company_id: UUID, role: str) -> UUID:
    row = await first(
        current,
        """SELECT id FROM accounting.accounts
        WHERE tenant_id=:tenant AND company_id=:company AND role=:role AND active""",
        company=company_id,
        role=role,
    )
    require(row is not None, 409, f"Configure an active {role} account for the company")
    assert row is not None
    identifier: UUID = row["id"]
    return identifier


async def invoice(current: Scope, invoice_id: UUID) -> Row:
    return await one(
        current,
        f"SELECT {INVOICES} FROM accounting.invoices WHERE tenant_id=:tenant AND id=:id",
        id=invoice_id,
    )


async def paid(current: Scope, invoice_id: UUID) -> Decimal:
    row = await one(
        current,
        """SELECT COALESCE(sum(amount),0) AS amount
        FROM accounting.payments WHERE tenant_id=:tenant AND invoice_id=:id""",
        id=invoice_id,
    )
    amount: Decimal = row["amount"]
    return amount


def remaining(total: Decimal, received: Decimal) -> Decimal:
    with localcontext(prec=50):
        return total - received


async def public_invoice(current: Scope, invoice_id: UUID) -> Row:
    record = await invoice(current, invoice_id)
    received = await paid(current, invoice_id)
    precision = record["minor_units"]
    return {
        **record,
        "amount": sales.amount_string(record["amount"], precision),
        "paid": sales.amount_string(received, precision),
        "outstanding": sales.amount_string(remaining(record["amount"], received), precision),
    }


async def post(
    current: Scope,
    invoice_id: UUID,
    company_id: UUID,
    debit: UUID,
    credit: UUID,
    amount: Decimal,
    payment_id: UUID | None = None,
) -> None:
    await execute(
        current,
        """INSERT INTO accounting.journals
        (id,tenant_id,invoice_id,company_id,payment_id,debit_account_id,credit_account_id,amount)
        VALUES(:id,:tenant,:invoice,:company,:payment,:debit,:credit,:amount)""",
        id=uuid4(),
        invoice=invoice_id,
        company=company_id,
        payment=payment_id,
        debit=debit,
        credit=credit,
        amount=amount,
    )


async def issue(current: Scope, order_id: UUID) -> Row:
    source = await sales.invoice_source(current, order_id)
    receivable = await active_account(current, source["company_id"], "receivable")
    revenue = await active_account(current, source["company_id"], "revenue")
    identifier = uuid4()
    await execute(
        current,
        """INSERT INTO accounting.invoices
        (id,tenant_id,order_id,company_id,customer_id,customer_name,currency_id,currency_code,
         minor_units,amount,receivable_account_id)
        VALUES(:id,:tenant,:order,:company,:customer,:customer_name,:currency,:currency_code,
         :minor_units,:amount,:receivable)""",
        id=identifier,
        order=order_id,
        company=source["company_id"],
        customer=source["customer_id"],
        customer_name=source["customer_name"],
        currency=source["currency_id"],
        currency_code=source["currency_code"],
        minor_units=source["minor_units"],
        amount=source["amount"],
        receivable=receivable,
    )
    await post(current, identifier, source["company_id"], receivable, revenue, source["amount"])
    return {"id": identifier}


async def pay(current: Scope, invoice_id: UUID, amount: Decimal) -> Row:
    record = await invoice(current, invoice_id)
    precision = record["minor_units"]
    require(amount == money(amount, precision), 422, "Amount exceeds invoice currency precision")
    received = await paid(current, invoice_id)
    require(
        amount <= remaining(record["amount"], received), 409, "Payment exceeds outstanding amount"
    )
    cash = await active_account(current, record["company_id"], "cash")
    identifier = uuid4()
    await execute(
        current,
        """INSERT INTO accounting.payments(id,tenant_id,invoice_id,amount)
        VALUES(:id,:tenant,:invoice,:amount)""",
        id=identifier,
        invoice=invoice_id,
        amount=amount,
    )
    await post(
        current,
        invoice_id,
        record["company_id"],
        cash,
        record["receivable_account_id"],
        amount,
        identifier,
    )
    return {"id": identifier}


async def journal_page(current: Scope, invoice_id: UUID, limit: int, offset: int) -> Row:
    record = await invoice(current, invoice_id)
    count = await one(
        current,
        """SELECT count(*) AS total FROM accounting.journals
        WHERE tenant_id=:tenant AND invoice_id=:id""",
        id=invoice_id,
    )
    entries = await fetch(
        current,
        """SELECT id,payment_id,debit_account_id,credit_account_id,amount,created_at
        FROM accounting.journals WHERE tenant_id=:tenant AND invoice_id=:id
        ORDER BY created_at,id LIMIT :limit OFFSET :offset""",
        id=invoice_id,
        limit=limit,
        offset=offset,
    )
    for entry in entries:
        entry["amount"] = sales.amount_string(entry["amount"], record["minor_units"])
        entry["currency_code"] = record["currency_code"]
    return {"items": entries, "total": count["total"], "limit": limit, "offset": offset}


async def balances(current: Scope, identifier: UUID) -> list[Row]:
    await accounts.get(current, identifier)
    rows = await fetch(
        current,
        """SELECT i.currency_id,i.currency_code,i.minor_units,
            sum(CASE WHEN j.debit_account_id=:id THEN j.amount ELSE 0 END) AS debit,
            sum(CASE WHEN j.credit_account_id=:id THEN j.amount ELSE 0 END) AS credit
        FROM accounting.journals j JOIN accounting.invoices i
          ON i.tenant_id=j.tenant_id AND i.id=j.invoice_id
        WHERE j.tenant_id=:tenant AND (j.debit_account_id=:id OR j.credit_account_id=:id)
        GROUP BY i.currency_id,i.currency_code,i.minor_units
        ORDER BY i.currency_code,i.currency_id""",
        id=identifier,
    )
    for row in rows:
        precision = row.pop("minor_units")
        net = remaining(row["debit"], row["credit"])
        row["debit"] = sales.amount_string(row["debit"], precision)
        row["credit"] = sales.amount_string(row["credit"], precision)
        row["net_debit"] = sales.amount_string(net, precision)
    return rows
