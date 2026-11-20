"""Inventory owns warehouses, positions, reservations and immutable stock movements."""

from decimal import Decimal
from uuid import UUID, uuid4

from busiimu_platform.business_records import Code, RecordDetails
from busiimu_platform.catalogue import records as catalogue
from busiimu_platform.identity.routes import Body
from busiimu_platform.organization import structure
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import RecordStamp
from busiimu_platform.tenant_records import Resource, validate_reference
from busiimu_platform.workflow import Quantity, Row, execute, fetch, first, one


class NewWarehouse(RecordDetails):
    code: Code
    company_id: UUID


class Warehouse(NewWarehouse, RecordStamp):
    pass


class StockReceipt(Body):
    warehouse_id: UUID
    variant_id: UUID
    quantity: Quantity


async def validate_company(current: Scope, values: Row) -> None:
    await validate_reference(structure.companies, current, values["company_id"], values["active"])


warehouses = Resource(
    "inventory.warehouses",
    "warehouses",
    "inventory.warehouse",
    NewWarehouse,
    RecordDetails,
    Warehouse,
    parent_field="company_id",
    validate=validate_company,
)


async def position(current: Scope, warehouse: UUID, variant: UUID) -> Row | None:
    return await first(
        current,
        """SELECT id,on_hand,reserved FROM inventory.positions
        WHERE tenant_id=:tenant AND warehouse_id=:warehouse AND variant_id=:variant""",
        warehouse=warehouse,
        variant=variant,
    )


async def stock(current: Scope, warehouse: UUID, variant: UUID) -> Row:
    await warehouses.get(current, warehouse)
    await catalogue.variants.get(current, variant)
    record = await position(current, warehouse, variant)
    on_hand = record["on_hand"] if record is not None else Decimal(0)
    reserved = record["reserved"] if record is not None else Decimal(0)
    return {
        "warehouse_id": warehouse,
        "variant_id": variant,
        "on_hand": format(on_hand, ".6f"),
        "reserved": format(reserved, ".6f"),
        "available": format(on_hand - reserved, ".6f"),
    }


async def movement(
    current: Scope,
    position_id: UUID,
    delta: Decimal,
    order_id: UUID | None = None,
) -> UUID:
    identifier = uuid4()
    await execute(
        current,
        """INSERT INTO inventory.movements(id,tenant_id,position_id,order_id,kind,quantity)
        VALUES(:id,:tenant,:position,:order_id,:kind,:quantity)""",
        id=identifier,
        position=position_id,
        order_id=order_id,
        kind="receipt" if order_id is None else "shipment",
        quantity=delta,
    )
    return identifier


async def receive(current: Scope, body: StockReceipt) -> Row:
    warehouse = await warehouses.get(current, body.warehouse_id)
    company = await structure.companies.get(current, warehouse["company_id"])
    variant = await catalogue.variants.get(current, body.variant_id)
    product = await catalogue.products.get(current, variant["product_id"])
    require(
        warehouse["active"] and company["active"] and variant["active"] and product["active"],
        409,
        "Select an active warehouse and variant",
    )
    row = await one(
        current,
        """INSERT INTO inventory.positions(id,tenant_id,warehouse_id,variant_id,on_hand,reserved)
        VALUES(:id,:tenant,:warehouse,:variant,:quantity,0)
        ON CONFLICT (tenant_id,warehouse_id,variant_id)
        DO UPDATE SET on_hand=inventory.positions.on_hand+EXCLUDED.on_hand RETURNING id""",
        id=uuid4(),
        warehouse=body.warehouse_id,
        variant=body.variant_id,
        quantity=body.quantity,
    )
    return {"id": await movement(current, row["id"], body.quantity)}


async def reserve(current: Scope, order_id: UUID, warehouse_id: UUID, quote: Row) -> UUID:
    warehouse = await warehouses.get(current, warehouse_id)
    require(
        warehouse["company_id"] == quote["company_id"],
        409,
        "Warehouse must belong to the order company",
    )
    company = await structure.companies.get(current, warehouse["company_id"])
    require(warehouse["active"] and company["active"], 409, "Select an active warehouse")
    reservation = uuid4()
    await execute(
        current,
        """INSERT INTO inventory.reservations(id,tenant_id,order_id,warehouse_id,state)
        VALUES(:id,:tenant,:order_id,:warehouse,'reserved')""",
        id=reservation,
        order_id=order_id,
        warehouse=warehouse_id,
    )
    for line in quote["lines"]:
        row = await position(current, warehouse_id, line["variant_id"])
        require(row is not None, 409, "Insufficient available stock")
        assert row is not None
        require(
            row["on_hand"] - row["reserved"] >= line["quantity"],
            409,
            "Insufficient available stock",
        )
        await execute(
            current,
            """UPDATE inventory.positions SET reserved=reserved+:quantity
            WHERE tenant_id=:tenant AND id=:id""",
            quantity=line["quantity"],
            id=row["id"],
        )
        await execute(
            current,
            """INSERT INTO inventory.reservation_lines
            (id,tenant_id,reservation_id,position_id,quantity)
            VALUES(:id,:tenant,:reservation,:position,:quantity)""",
            id=uuid4(),
            reservation=reservation,
            position=row["id"],
            quantity=line["quantity"],
        )
    return reservation


async def finish(current: Scope, order_id: UUID, *, ship: bool) -> UUID:
    reservation = await one(
        current,
        """SELECT id FROM inventory.reservations
        WHERE tenant_id=:tenant AND order_id=:order_id AND state='reserved'""",
        order_id=order_id,
    )
    lines = await fetch(
        current,
        """SELECT position_id,quantity FROM inventory.reservation_lines
        WHERE tenant_id=:tenant AND reservation_id=:reservation ORDER BY position_id""",
        reservation=reservation["id"],
    )
    for line in lines:
        delta = line["quantity"] if ship else Decimal(0)
        await execute(
            current,
            """UPDATE inventory.positions SET reserved=reserved-:quantity,on_hand=on_hand-:delta
            WHERE tenant_id=:tenant AND id=:id""",
            quantity=line["quantity"],
            delta=delta,
            id=line["position_id"],
        )
        if ship:
            await movement(current, line["position_id"], -delta, order_id)
    await execute(
        current,
        "UPDATE inventory.reservations SET state=:state WHERE tenant_id=:tenant AND id=:id",
        state="shipped" if ship else "released",
        id=reservation["id"],
    )
    identifier: UUID = reservation["id"]
    return identifier


async def movement_page(current: Scope, limit: int, offset: int) -> Row:
    count = await one(
        current,
        "SELECT count(*) AS total FROM inventory.movements WHERE tenant_id=:tenant",
    )
    items = await fetch(
        current,
        """SELECT m.id,m.position_id,m.order_id,m.kind,m.quantity,m.created_at,
                  p.warehouse_id,p.variant_id
        FROM inventory.movements m JOIN inventory.positions p
           ON p.tenant_id=m.tenant_id AND p.id=m.position_id
        WHERE m.tenant_id=:tenant
        ORDER BY m.created_at DESC,m.id LIMIT :limit OFFSET :offset""",
        limit=limit,
        offset=offset,
    )
    for item in items:
        item["quantity"] = format(item["quantity"], ".6f")
    return {"items": items, "total": count["total"], "limit": limit, "offset": offset}
