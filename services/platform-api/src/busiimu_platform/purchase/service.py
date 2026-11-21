"""Purchase owns the supplier order and its fulfillment history."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field

from busiimu_platform.audit import service as audit
from busiimu_platform.catalogue import records as catalogue
from busiimu_platform.contacts.service import select_party
from busiimu_platform.identity.routes import Body
from busiimu_platform.inventory import service as inventory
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

ORDER_COLUMNS = (
    "id,supplier_id,supplier_name,branch_id,company_id,warehouse_id,currency_id,"
    "currency_code,minor_units,amount,state,version,created_at"
)


class OrderLine(Body):
    variant_id: UUID
    quantity: Quantity
    unit_price: UnitPrice


class NewOrder(Body):
    supplier_id: UUID
    branch_id: UUID
    warehouse_id: UUID
    currency_id: UUID
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=50)]


class ReceiptLine(Body):
    order_line_id: UUID
    quantity: Quantity


class NewReceipt(Body):
    lines: Annotated[list[ReceiptLine], Field(min_length=1, max_length=50)]


async def supplier(current: Scope, supplier_id: UUID) -> Row:
    party = await select_party(current, supplier_id)
    require(party["active"] and party["is_supplier"], 409, "Select an active supplier")
    return party


async def commercial_references(
    current: Scope, branch_id: UUID, warehouse_id: UUID, currency_id: UUID
) -> tuple[Row, Row]:
    branch = await structure.branches.get(current, branch_id)
    company = await structure.companies.get(current, branch["company_id"])
    warehouse = await inventory.warehouses.get(current, warehouse_id)
    currency = await reference.currencies.get(current, currency_id)
    require(
        branch["active"] and company["active"] and warehouse["active"] and currency["active"],
        409,
        "Select an active branch, company, warehouse and currency",
    )
    require(
        warehouse["company_id"] == company["id"], 409, "Warehouse must belong to the branch company"
    )
    return company, currency


async def create(current: Scope, body: NewOrder) -> Row:
    party = await supplier(current, body.supplier_id)
    company, currency = await commercial_references(
        current, body.branch_id, body.warehouse_id, body.currency_id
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
    require(amount > 0, 422, "Purchase order total must be positive")
    identifier = uuid4()
    await execute(
        current,
        """INSERT INTO purchase.orders
        (id,tenant_id,supplier_id,supplier_name,branch_id,company_id,warehouse_id,
         currency_id,currency_code,minor_units,amount)
        VALUES(:id,:tenant,:supplier,:supplier_name,:branch,:company,:warehouse,
         :currency,:currency_code,:minor_units,:amount)""",
        id=identifier,
        supplier=body.supplier_id,
        supplier_name=party["display_name"],
        branch=body.branch_id,
        company=company["id"],
        warehouse=body.warehouse_id,
        currency=body.currency_id,
        currency_code=currency["code"],
        minor_units=currency["minor_units"],
        amount=amount,
    )
    for position, values in enumerate(lines, 1):
        await execute(
            current,
            """INSERT INTO purchase.order_lines
            (id,tenant_id,order_id,position,variant_id,sku,display_name,unit_code,
             quantity,unit_price,amount)
            VALUES(:id,:tenant,:order_id,:position,:variant_id,:sku,:display_name,:unit_code,
             :quantity,:unit_price,:amount)""",
            id=uuid4(),
            order_id=identifier,
            position=position,
            **values,
        )
    return {"id": identifier, "state": "draft", "version": 1}


async def order(current: Scope, order_id: UUID) -> Row:
    return await one(
        current,
        f"SELECT {ORDER_COLUMNS} FROM purchase.orders WHERE tenant_id=:tenant AND id=:id",
        id=order_id,
    )


async def order_lines(current: Scope, order_id: UUID) -> list[Row]:
    return await fetch(
        current,
        """SELECT l.id,l.position,l.variant_id,l.sku,l.display_name,l.unit_code,l.quantity,
                  l.unit_price,l.amount,COALESCE(SUM(r.quantity),0) AS received
        FROM purchase.order_lines l LEFT JOIN purchase.receipt_lines r
          ON r.tenant_id=l.tenant_id AND r.order_id=l.order_id AND r.order_line_id=l.id
        WHERE l.tenant_id=:tenant AND l.order_id=:id
        GROUP BY l.tenant_id,l.order_id,l.id ORDER BY l.position""",
        id=order_id,
    )


def public_order(record: Row) -> Row:
    return {**record, "amount": format(money(record["amount"], record["minor_units"]), "f")}


async def detail(current: Scope, record: Row) -> Row:
    lines = await order_lines(current, record["id"])
    for line in lines:
        line["remaining"] = format(line["quantity"] - line["received"], ".6f")
        line["received"] = format(line["received"], ".6f")
        line["quantity"] = format(line["quantity"], ".6f")
        line["unit_price"] = format(line["unit_price"], ".6f")
        line["amount"] = format(money(line["amount"], record["minor_units"]), "f")
    return {**public_order(record), "lines": lines}


async def checked_order(current: Scope, order_id: UUID, expected: int) -> Row:
    record = await order(current, order_id)
    require(record["version"] == expected, 409, "Purchase order changed; reload and retry")
    return record


async def set_state(current: Scope, record: Row, state: str) -> Row:
    await execute(
        current,
        """UPDATE purchase.orders SET state=:state,version=version+1
        WHERE tenant_id=:tenant AND id=:id""",
        id=record["id"],
        state=state,
    )
    return {"id": record["id"], "state": state, "version": record["version"] + 1}


async def confirm(current: Scope, order_id: UUID, expected: int) -> Row:
    record = await checked_order(current, order_id, expected)
    require(record["state"] == "draft", 409, "Only a draft request can be confirmed")
    await supplier(current, record["supplier_id"])
    await commercial_references(
        current, record["branch_id"], record["warehouse_id"], record["currency_id"]
    )
    return await set_state(current, record, "confirmed")


async def cancel(current: Scope, order_id: UUID, expected: int) -> Row:
    record = await checked_order(current, order_id, expected)
    require(record["state"] in ("draft", "confirmed"), 409, "Order can no longer be cancelled")
    return await set_state(current, record, "cancelled")


async def receive(
    current: Scope, order_id: UUID, expected: int, body: NewReceipt, request_id: str
) -> Row:
    record = await checked_order(current, order_id, expected)
    require(
        record["state"] in ("confirmed", "partially_received"),
        409,
        "Confirm the order and check that it has open quantities",
    )
    lines = await order_lines(current, order_id)
    delivered = {line.order_line_id: line.quantity for line in body.lines}
    require(len(delivered) == len(body.lines), 422, "Use each order line once")
    require(delivered.keys() <= {line["id"] for line in lines}, 422, "Select this order's lines")
    remaining = {line["id"]: line["quantity"] - line["received"] for line in lines}
    require(
        all(quantity <= remaining[line_id] for line_id, quantity in delivered.items()),
        409,
        "Receipt exceeds the remaining order quantity",
    )
    complete = all(
        remaining[line_id] == delivered.get(line_id, Decimal(0)) for line_id in remaining
    )
    receipt_id = uuid4()
    await execute(
        current,
        "INSERT INTO purchase.receipts (tenant_id,order_id,id) VALUES (:tenant,:order_id,:id)",
        order_id=order_id,
        id=receipt_id,
    )
    for line in lines:
        quantity = delivered.get(line["id"])
        if quantity is None:
            continue
        movement = await inventory.receive(
            current,
            inventory.StockReceipt.model_validate(
                {
                    "warehouse_id": record["warehouse_id"],
                    "variant_id": line["variant_id"],
                    "quantity": format(quantity, "f"),
                }
            ),
        )
        await execute(
            current,
            """INSERT INTO purchase.receipt_lines
            (tenant_id,order_id,receipt_id,order_line_id,movement_id,quantity)
            VALUES (:tenant,:order_id,:receipt_id,:line_id,:movement_id,:quantity)""",
            order_id=order_id,
            receipt_id=receipt_id,
            line_id=line["id"],
            movement_id=movement["id"],
            quantity=quantity,
        )
        await audit.append(
            current.connection,
            current.principal,
            request_id,
            "inventory.stock.received",
            movement["id"],
            current.tenant_id,
        )
    result = await set_state(current, record, "received" if complete else "partially_received")
    return {**result, "id": receipt_id, "order_id": order_id}


async def receipts(current: Scope, order_id: UUID, limit: int, offset: int) -> Row:
    await order(current, order_id)
    count = await one(
        current,
        "SELECT count(*) AS total FROM purchase.receipts WHERE tenant_id=:tenant AND order_id=:id",
        id=order_id,
    )
    items = await fetch(
        current,
        """SELECT id,order_id,created_at FROM purchase.receipts
        WHERE tenant_id=:tenant AND order_id=:id
        ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
        id=order_id,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": count["total"], "limit": limit, "offset": offset}


async def receipt_detail(current: Scope, order_id: UUID, receipt_id: UUID) -> Row:
    record = await one(
        current,
        """SELECT id,order_id,created_at FROM purchase.receipts
        WHERE tenant_id=:tenant AND order_id=:order_id AND id=:id""",
        order_id=order_id,
        id=receipt_id,
    )
    lines = await fetch(
        current,
        """SELECT r.order_line_id,r.movement_id,r.quantity,l.variant_id
        FROM purchase.receipt_lines r JOIN purchase.order_lines l
          ON l.tenant_id=r.tenant_id AND l.order_id=r.order_id AND l.id=r.order_line_id
        WHERE r.tenant_id=:tenant AND r.order_id=:order_id AND r.receipt_id=:id
        ORDER BY l.position""",
        order_id=order_id,
        id=receipt_id,
    )
    for line in lines:
        line["quantity"] = format(line["quantity"], ".6f")
    return {**record, "lines": lines}
