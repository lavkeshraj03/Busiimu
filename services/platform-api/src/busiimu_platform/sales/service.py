"""Sales owns immutable quotations and the order state machine."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field

from busiimu_platform.audit import service as audit
from busiimu_platform.catalogue import records as catalogue
from busiimu_platform.crm import records as crm
from busiimu_platform.identity.routes import Body
from busiimu_platform.organization import structure
from busiimu_platform.reference_data import records as reference
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.workflow import (
    Quantity,
    Row,
    UnitPrice,
    execute,
    fetch,
    line_amount,
    money,
    one,
    sum_amounts,
)

QUOTES = (
    "id,opportunity_id,customer_id,customer_name,branch_id,company_id,currency_id,"
    "currency_code,minor_units,amount,created_at"
)
LINES = "position,variant_id,sku,display_name,unit_code,quantity,unit_price,amount"
ORDERS = "id,quotation_id,state,version,created_at"


class QuoteLine(Body):
    variant_id: UUID
    quantity: Quantity
    unit_price: UnitPrice


class NewQuote(Body):
    opportunity_id: UUID
    customer_id: UUID
    branch_id: UUID
    currency_id: UUID
    lines: Annotated[list[QuoteLine], Field(min_length=1, max_length=50)]


def amount_string(value: Decimal, minor_units: int) -> str:
    return format(money(value, minor_units), "f")


async def quotation(current: Scope, quote_id: UUID) -> Row:
    quote = await one(
        current,
        f"SELECT {QUOTES} FROM sales.quotations WHERE tenant_id=:tenant AND id=:id",
        id=quote_id,
    )
    lines = await fetch(
        current,
        f"""SELECT {LINES} FROM sales.quotation_lines
        WHERE tenant_id=:tenant AND quotation_id=:id ORDER BY position""",
        id=quote_id,
    )
    return {**quote, "lines": lines}


def public_quote(quote: Row) -> Row:
    precision = int(quote["minor_units"])
    return {
        **quote,
        "amount": amount_string(quote["amount"], precision),
        "lines": [
            {
                **line,
                "amount": amount_string(line["amount"], precision),
                "quantity": format(line["quantity"], "f"),
                "unit_price": format(line["unit_price"], "f"),
            }
            for line in quote["lines"]
        ],
    }


async def order(current: Scope, order_id: UUID) -> Row:
    return await one(
        current,
        f"SELECT {ORDERS} FROM sales.orders WHERE tenant_id=:tenant AND id=:id",
        id=order_id,
    )


async def create_quote(current: Scope, body: NewQuote) -> Row:
    customer = await crm.open_customer(current, body.opportunity_id, body.customer_id)
    branch = await structure.branches.get(current, body.branch_id)
    company = await structure.companies.get(current, branch["company_id"])
    currency = await reference.currencies.get(current, body.currency_id)
    require(
        branch["active"] and company["active"] and currency["active"],
        409,
        "Select active references",
    )
    require(
        len({line.variant_id for line in body.lines}) == len(body.lines),
        422,
        "Use one line per variant",
    )
    lines: list[Row] = []
    for line in body.lines:
        variant = await catalogue.variants.get(current, line.variant_id)
        product = await catalogue.products.get(current, variant["product_id"])
        unit = await reference.units.get(current, product["unit_id"])
        require(
            variant["active"] and product["active"] and unit["active"],
            409,
            "Select active products, variants and units",
        )
        require(
            product["tax_reference_id"] is None,
            409,
            "This workflow requires products without a tax classification",
        )
        lines.append(
            {
                **line.model_dump(),
                "sku": variant["sku"],
                "display_name": variant["display_name"],
                "unit_code": unit["code"],
                "amount": line_amount(line.quantity, line.unit_price, currency["minor_units"]),
            }
        )
    amount = sum_amounts([line["amount"] for line in lines])
    require(amount > 0, 422, "Quotation total must be positive")
    identifier = uuid4()
    await execute(
        current,
        """INSERT INTO sales.quotations
        (id,tenant_id,opportunity_id,customer_id,customer_name,branch_id,company_id,
         currency_id,currency_code,minor_units,amount)
        VALUES(:id,:tenant,:opportunity,:customer,:customer_name,:branch,:company,
         :currency,:currency_code,:minor_units,:amount)""",
        id=identifier,
        opportunity=body.opportunity_id,
        customer=body.customer_id,
        customer_name=customer["display_name"],
        branch=body.branch_id,
        company=company["id"],
        currency=body.currency_id,
        currency_code=currency["code"],
        minor_units=currency["minor_units"],
        amount=amount,
    )
    for index, line_values in enumerate(lines, 1):
        await execute(
            current,
            """INSERT INTO sales.quotation_lines
            (id,tenant_id,quotation_id,position,variant_id,sku,display_name,unit_code,
             quantity,unit_price,amount)
            VALUES(:id,:tenant,:quote,:position,:variant_id,:sku,:display_name,:unit_code,
             :quantity,:unit_price,:amount)""",
            id=uuid4(),
            quote=identifier,
            position=index,
            **line_values,
        )
    return {"id": identifier}


async def confirm_quote(current: Scope, quote_id: UUID, request_id: str) -> Row:
    quote = await quotation(current, quote_id)
    await crm.open_customer(current, quote["opportunity_id"], quote["customer_id"])
    identifier = uuid4()
    await execute(
        current,
        "INSERT INTO sales.orders(id,tenant_id,quotation_id) VALUES(:id,:tenant,:quote)",
        id=identifier,
        quote=quote_id,
    )
    await crm.mark_won(current, quote["opportunity_id"])
    await audit.append(
        current.connection,
        current.principal,
        request_id,
        "crm.opportunity.won",
        quote["opportunity_id"],
        current.tenant_id,
    )
    return {"id": identifier, "state": "confirmed", "version": 1}


async def set_state(current: Scope, record: Row, state: str) -> Row:
    version = record["version"]
    await execute(
        current,
        """UPDATE sales.orders SET state=:state,version=version+1
        WHERE tenant_id=:tenant AND id=:id AND version=:version""",
        state=state,
        id=record["id"],
        version=version,
    )
    return {"id": record["id"], "state": state, "version": version + 1}


async def invoice_source(current: Scope, order_id: UUID) -> Row:
    sale = await order(current, order_id)
    require(sale["state"] == "shipped", 409, "Ship the order before invoicing")
    return await quotation(current, sale["quotation_id"])
